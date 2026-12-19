function [oi, imageScale] = twinOptics(scene, sigmaW, fRender, pixel_m)
% s2r.twinOptics - the twin's optics stage (shift-invariant Gaussian blur) on a scene that is already
% on the real pixel grid (s2r.twinRender's distortion warp), returning the cropped optical image.
%
%   [oi, imageScale] = s2r.twinOptics(scene, sigmaW, fRender, pixel_m)
%
% sigmaW: blur sigma per scene band (px); fRender: the render's focal length (px), so the scene's
% horizontal fov is 2 atan(W/2 / fRender); pixel_m: sensor pixel pitch (m). f/2.8 (Arducam datasheet).
% imageScale = oi width / sensor width: how much this stage magnifies the image about its centre.
%
% Geometry: ISETCam sizes the optical image at the image distance f d/(d - f) for the central scene depth
% d (oiGet 'focal plane distance': mean of the depth map's middle 10x10, 1.2 m if none), not at f.
% Until 2026-12-14 this stage used f = 914.7 px x 3 um with the mono path's 1 m depth map, which
% magnified every render by 1.00296 about the image centre (ring edges then read ~6.5 mm "high";
% tracking_tests accuracy_pass_2, scripts/fit_scale.py). Here the lens focal length is chosen so that
% the image distance equals the render's own focal length F = fRender * pixel_m: the stage only blurs.
F = fRender * pixel_m;
dC = 1.2;
dm = sceneGet(scene, 'depth map');
if ~isempty(dm)
    mid = getMiddleMatrix(dm, 10);                          % the same rule as oiGet 'focal plane distance'
    mid = mid(mid > 0);
    if ~isempty(mid), dC = mean(mid(:)); end
end
oi = baseOI(sceneGet(scene, 'wave'));
nW = numel(oiGet(oi, 'wave'));
optics = siSynthetic('gaussian', oi, sigmaW * 3, ones(1, nW));
optics = opticsSet(optics, 'focal length', F * dC / (dC + F));   % image distance f dC/(dC - f) = F
optics = opticsSet(optics, 'fnumber', 2.8);
oi = oiSet(oi, 'optics', optics);
oi = oiSet(oi, 'optics model', 'shiftInvariant');
oi = oiSet(oi, 'compute method', 'opticsotf');
oi = oiSet(oi, 'optics offaxis method', 'skip');          % until flat frames measure falloff
if strcmpi(getenv('S2R_OPTICS'), 'iset')
    oi = oiCompute(oi, scene, 'crop', true);              % ISETCam's own entry point (for comparisons)
else
    oi = computeCropped(oi, scene);                       % the same steps without the discarded work
end
imageScale = oiGet(oi, 'width') / (sceneGet(scene, 'cols') * pixel_m);
assert(abs(imageScale - 1) < 1e-6, 's2r.twinOptics: optical image is %.6f x the sensor width', imageScale);
end

function oi = computeCropped(oi, scene)
% oiCompute(oi, scene, 'crop', true) for this stage's optics (shift invariant, 'opticsotf', no off-axis
% falloff, no diffuser): ISETCam's own functions in ISETCam's order (opticsSICompute, then oiCompute's
% name, crop and metadata), with the same arithmetic. Two pieces of work are left out because their
% results are replaced before anything reads them:
%   - the illuminance of the padded image (the crop computes it again for the cropped image);
%   - oiCrop's row and column list of every pixel (vcGetROIData): the cropped block is taken by index,
%     which copies the same elements.
% Anything this does not cover (another optics model or compute method, a diffuser, off-axis falloff, a
% padding that is not a whole number of pixels) goes to oiCompute or oiCrop themselves.
optics = oiGet(oi, 'optics');
plain = strcmp(oi.type, 'opticalimage') && strcmpi(ieParamFormat(oiGet(oi, 'optics model')), 'shiftinvariant') && ...
    strcmpi(oiGet(oi, 'compute method'), 'opticsotf') && strcmpi(oiGet(oi, 'diffuser method'), 'skip') && ...
    any(strcmpi(opticsGet(optics, 'offaxismethod'), {'skip', 'none', ''})) && ~ieSessionGet('waitbar');
if ~plain
    oi = oiCompute(oi, scene, 'crop', true);
    return
end
% opticsSICompute
oi = oiSet(oi, 'wangular', sceneGet(scene, 'wangular'));
oi = oiSet(oi, 'wave', sceneGet(scene, 'wave'));
oi = oiSet(oi, 'depth map', sceneGet(scene, 'depth map'));
oi = oiSet(oi, 'photons', oiCalculateIrradiance(scene, oi));
oi = opticsOTF(oi, scene, 'crop', true);                  % pad, OTF, FFT: ISETCam's
sceneSize = sceneGet(scene, 'size');
padding = (oiGet(oi, 'size') - sceneSize) / 2;
if ~any(padding > 0)
    oi = oiSet(oi, 'illuminance', oiCalculateIlluminance(oi));
    oi = oiSet(oi, 'name', sceneGet(scene, 'name'));
else
    % oiCompute, then oiCrop(oi, rect)
    oi = oiSet(oi, 'name', sceneGet(scene, 'name'));
    rect = [padding(2) + 1, padding(1) + 1, sceneSize(2) - 1, sceneSize(1) - 1];
    if any(padding ~= round(padding)) || any(padding < 0)
        oi = oiSet(oi, 'illuminance', oiCalculateIlluminance(oi));
        oi = oiCrop(oi, rect);
    else
        samplePitch = oiGet(oi, 'sample size');
        sourceSize = oiGet(oi, 'size');
        c = rect(3) + 1; r = rect(4) + 1;
        rows = rect(2):rect(2) + rect(4); cols = rect(1):rect(1) + rect(3);
        photons = oiGet(oi, 'photons');
        oi = oiSet(oi, 'photons', photons(rows, cols, :));
        depthMap = oiGet(oi, 'depth map');
        if isequal(size(depthMap), sourceSize)
            oi = oiSet(oi, 'depth map', depthMap(rows, cols));
        end
        oi = oiSet(oi, 'illuminance', oiCalculateIlluminance(oi));
        imageDistance = oiGet(oi, 'focal plane distance');
        oi = oiSet(oi, 'wangular', 2 * atand(c * samplePitch / (2 * imageDistance)));
    end
end
% oiCompute's last step
if ~isfield(oi, 'metadata'), oi.metadata = struct; end
if ~isfield(scene, 'metadata'), scene.metadata = struct; end
oi.metadata = appendStruct(oi.metadata, scene.metadata);
end

function oi = baseOI(wave)
% oiCreate('psf') on the scene's bands: the same struct on every call (it builds a default 31-band PSF,
% which the caller replaces), so it is built once per band list and MATLAB session.
persistent store
if isempty(store), store = containers.Map(); end
key = mat2str(wave(:)');
if ~isKey(store, key)
    oi = oiCreate('psf');
    store(key) = oiSet(oi, 'wave', wave);
end
oi = store(key);
end
