function T = twinRender(thisR, outDir, opts)
% s2r.twinRender - render a recipe with PBRT and pass it through the B0332/OV9281 twin.
%
%   T = s2r.twinRender(thisR, outDir, opts)
%
% The chain (shared by renderPayload and renderField):
%   1. overscan render at the calibrated focal length (piWrite -> s2r.renderLocal -> s2r.readRadianceEXR)
%   2. radiance scaling: opts.meanLuminance (cd/m^2, ISET3d's default style) or opts.radianceScale
%      (absolute, from a white-reference calibration; meanLuminance must then be -1)
%   3. calibrated lens distortion warp onto the real pixel grid (distortion/map_WxH.mat)
%   4. Gaussian blur from the measured defocus fit at opts.distance_m
%   5. OV9281 sensor + measured tone curve; exposure from the camera's measured AE (power mean of
%      output DN at 126); toneCurve=false or aeTarget=0 restore the old linear / 60%-of-well model
% Writes outDir/1_scene_radiance.png and 2_sensor_dn.png; returns scene, oi, sensor, dn.
%
% opts: W, H (default 1280x800), spp (32), distance_m (required), meanLuminance (6000),
%       radianceScale (1), exposure_s ([] = auto as above)

arguments
    thisR
    outDir char
    opts.W (1,1) double = 1280
    opts.H (1,1) double = 800
    opts.spp (1,1) double = 32
    opts.distance_m (1,1) double
    opts.meanLuminance (1,1) double = 6000
    opts.radianceScale (1,1) double = 1
    opts.exposure_s double = []
    opts.exr char = ''              % existing render (same recipe/pose): skip pbrt
    opts.maxWave (1,1) double = Inf % drop bands above this (NIR ablation: 700 = a visible-only render)
    opts.toneCurve (1,1) logical = true  % measured B0332 output curve (false = linear, pre-2026-12-07)
    opts.aeTarget (1,1) double = 126     % measured camera AE: power mean of output DN (0 = old 60%-of-well AE)
    opts.aePower (1,1) double = 2.5
    opts.sGain (1,1) double = 1          % x electrons->s: analog gain (~x10.5 at gain 100) or conversion-gain error
    opts.gamma (1,1) double = 100        % UVC GAMMA, approx. z' = 255 (z/255)^(100/GAMMA) (tone_probe.json)
    opts.mono (1,1) logical = false      % collapse the bands into the sensor's QE-weighted signal first
    opts.extraPad (1,1) double {mustBeInteger, mustBeNonnegative} = 0  % keyframes: more overscan, px per side
    opts.saveKey char = ''               % mono: save the overscan signal + depth + camera (s2r.reprojectMono)
    opts.monoIn struct = struct([])      % mono: skip the render; S (overscan grid), bandW, wave
    opts.keySS (1,1) double {mustBeInteger, mustBePositive} = 1   % saveKey: render at keySS x, spp / keySS^2
    opts.writeOnly (1,1) logical = false % sequences: only write the scene exactly as a render would (piWrite)
    opts.exrData = []                    % mono: opts.exr's bands, already read (s2r.readMonoEXR 'read')
    opts.previewAsync (1,1) logical = false  % mono: write 1_scene_radiance.png and 2_sensor_dn.png on
                                             % background threads; T.preview holds their futures and the
                                             % caller must wait for them (s2r.frameAsync 'mjpeg' does)
    opts.aeAsync (1,1) logical = false   % stop before the exposure: the search (s2r.aeExposure 'start') runs on
                                         % a background thread, and T is only T.finish, a function that
                                         % does the rest of the frame (exposure taken, sensor with its noise
                                         % draws, DN image) and returns the usual T, and T.aeJob
end
% writeOnly (s2r.renderPayloadPoses sequence mode): sets the render's spp, overscan resolution and fov,
% writes the scene, restores the recipe and returns; the frames are then rendered by one pbrt process
% (s2r.renderLocal 'sequence') and each comes back here with 'exr'.
% keySS (step 5c): the scene's pixel filter is a 0.5 px box, so a pixel is the exact area integral and
% a keySS x render averaged keySS x keySS IS the 1x render (same rays per output pixel). The key keeps
% the keySS x signal and depth (f x keySS), so frames warped from it are averaged down too
% (s2r.reprojectMono 'ss') instead of interpolating sub-pixel detail from a 1x grid.
% Keyframe reprojection (docs/speedup-plan.md, step 5): a keyframe renders with extraPad more overscan
% and saveKey writes its mono signal (radiance scale and QE x band width applied), P.Z depth and
% LookAt; the frame itself is then cropped back to the normal overscan. Frames between keyframes
% come from s2r.reprojectMono and enter here as monoIn (no pbrt), already radiance-scaled.
% opts.mono (docs/speedup-plan.md, step 3): the OV9281 is monochrome, so everything after the EXR is
% linear in the QE-weighted band sum except the per-band diffraction blur. With mono, the bands are
% summed once (photons x QE x band width) into a single-wavelength scene, whose sensor QE is 1 (ISETCam
% integrates a single wavelength with bin width 1), and the blur uses one Gaussian with the
% signal-weighted mean variance of the per-band sigmas. Warp, optics and sensor then run on one plane.
% 1_scene_radiance.png becomes a grey preview of that signal.
% opts.aeAsync (2026-12-19): the frame in two halves. Everything up to the optical image and the exposure
% search's start runs in this call; T.finish() runs the rest. A caller can so start the next frame's first
% half while this frame's exposure is searched on a background thread (s2r.renderPayloadPoses). The first
% half draws no random numbers; the second halves must be called in frame order. Same numbers either way:
% without aeAsync the same second half is called here at once.
P = s2r.paths();
if ~isfolder(outDir), mkdir(outDir); end
W = opts.W; H = opts.H;

ss = opts.keySS;
if ss > 1
    assert(opts.mono && ~isempty(opts.saveKey) && opts.meanLuminance <= 0 && ~isfinite(opts.maxWave), ...
        's2r.twinRender: keySS needs mono, saveKey, meanLuminance -1 and no maxWave');
    assert(mod(opts.spp, ss^2) == 0, 's2r.twinRender: spp %d is not a multiple of keySS^2', opts.spp);
end
thisR.set('rays per pixel', opts.spp / ss^2);
% Overscan: the real optical centre is off-centre (+15, +9 px) and the lens distorts, so ~2% of
% the real image lies outside a WxH pinhole render. Render a margin at the same focal length;
% the warp below resamples it onto the real pixel grid (python -m s2r.camera.distortion).
fov0 = thisR.get('fov');                                  % short axis, as the scene was written
fRender = (H / 2) / tand(fov0 / 2);
pad = round([W H] / 40);
padK = pad + opts.extraPad;
thisR.set('film resolution', ([W H] + 2 * padK) * ss);
thisR.set('fov', 2 * atand((H / 2 + padK(2)) / fRender));
if ~isempty(opts.monoIn) || ~isempty(opts.saveKey)
    assert(opts.mono, 's2r.twinRender: monoIn and saveKey need ''mono'', true');
end
if opts.writeOnly
    piWrite(thisR);
    if strcmpi(thisR.get('exporter'), 'copy') && ~isempty(thisR.lights)
        piLightWrite(thisR);
    end
    thisR.set('rays per pixel', opts.spp);
    thisR.set('fov', fov0);
    thisR.set('film resolution', [W H]);
    T = struct();
    return
end

if ~isempty(opts.monoIn)
    exr = '';
    thisR.set('fov', fov0);
    thisR.set('film resolution', [W H]);
    if ~isequal(size(opts.monoIn.S), [H W] + 2 * pad([2 1]))
        error('s2r.twinRender: monoIn.S is %s, expected %dx%d', mat2str(size(opts.monoIn.S)), H + 2 * pad(2), W + 2 * pad(1));
    end
    wv0 = opts.monoIn.wave; bandW = opts.monoIn.bandW;
    scene = template('empty scene', @() sceneCreate('empty'));
    scene = sceneSet(scene, 'wavelength', 550);
    scene = sceneSet(scene, 'photons', double(opts.monoIn.S));
    scene = sceneSet(scene, 'depth map', ones(size(opts.monoIn.S)));
else    % render (or read) path, up to the crop below; left unindented to keep the diff readable
if isempty(opts.exr)
    piWrite(thisR);
    if strcmpi(thisR.get('exporter'), 'copy') && ~isempty(thisR.lights)
        piLightWrite(thisR);                              % 'Copy' recipes: lights file (renderField)
    end
    exr = s2r.renderLocal(thisR);
else
    exr = opts.exr;
end
thisR.set('rays per pixel', opts.spp);
if opts.mono && opts.meanLuminance <= 0 && ~isfinite(opts.maxWave)
    % mono, absolute radiance: band by band straight into the signal (s2r.readMonoEXR), no band cube
    [Sm, bandW, wv0] = s2r.readMonoEXR(exr, opts.radianceScale, opts.exrData);
    opts.exrData = [];                                    % (275 MB: free it before the camera stage)
    if ~isempty(opts.saveKey)
        key = struct('S', single(Sm), 'Z', single(exrread(exr, Channels = "P.Z")), ...
            'from', thisR.get('from'), 'to', thisR.get('to'), 'up', thisR.get('up'), 'f', fRender * ss, ...
            'bandW', bandW, 'wave', wv0, 'radianceScale', opts.radianceScale, 'ss', ss);
        save(opts.saveKey, '-struct', 'key', '-v7');
    end
    if ss > 1, Sm = boxDown(Sm, ss); end
    thisR.set('fov', fov0);
    thisR.set('film resolution', [W H]);
    scene = template('empty scene', @() sceneCreate('empty'));
    scene = sceneSet(scene, 'wavelength', 550);           % nominal; sensor QE is 1 there (below)
    scene = sceneSet(scene, 'photons', Sm);
    scene = sceneSet(scene, 'depth map', ones(size(Sm)));
    scene = sceneSet(scene, 'fov', 2 * atand((W / 2 + padK(1)) / fRender));
    clear Sm
else
% piEXR2ISET's steps, but any band count (31 visible, or 61 = 400-1000 nm from the NIR build)
scene = s2r.readRadianceEXR(exr, thisR);
thisR.set('fov', fov0);                                   % leave the recipe as we found it
thisR.set('film resolution', [W H]);
if isfinite(opts.maxWave)
    keep = sceneGet(scene, 'wave') <= opts.maxWave;
    ph = sceneGet(scene, 'photons'); w0 = sceneGet(scene, 'wave'); fov = sceneGet(scene, 'fov');
    scene = sceneCreate('empty');                          % sceneSet('wave') would interpolate
    scene = sceneSet(scene, 'wavelength', w0(keep));
    scene = sceneSet(scene, 'photons', ph(:, :, keep));
    scene = sceneSet(scene, 'depth map', ones(size(ph, 1), size(ph, 2)));
    scene = sceneSet(scene, 'fov', fov);
end
if opts.meanLuminance > 0
    scene = sceneAdjustLuminance(scene, opts.meanLuminance);    % luminance uses 400-700 nm only
end
if opts.radianceScale ~= 1
    scene = sceneSet(scene, 'photons', sceneGet(scene, 'photons') * opts.radianceScale);
end
if opts.mono
    wv0 = sceneGet(scene, 'wave');
    S0 = s2r.ov9281Sensor('gain', 0, 'wave', wv0);
    wq = reshape(sensorGet(S0, 'spectral qe'), 1, 1, []) * (wv0(2) - wv0(1));   % QE x band width
    phB = sceneGet(scene, 'photons') .* wq;
    bandW = squeeze(sum(phB, [1 2]));                     % signal per band, weights the blur below
    fov = sceneGet(scene, 'fov');
    scene = sceneCreate('empty');
    scene = sceneSet(scene, 'wavelength', 550);           % nominal; sensor QE is 1 there (below)
    scene = sceneSet(scene, 'photons', sum(phB, 3));
    scene = sceneSet(scene, 'depth map', ones(size(phB, 1), size(phB, 2)));
    scene = sceneSet(scene, 'fov', fov);
    clear phB S0
end
if ~isempty(opts.saveKey)
    key = struct('S', single(sceneGet(scene, 'photons')), 'Z', single(exrread(exr, Channels = "P.Z")), ...
        'from', thisR.get('from'), 'to', thisR.get('to'), 'up', thisR.get('up'), 'f', fRender, ...
        'bandW', bandW, 'wave', wv0, 'radianceScale', opts.radianceScale);
    save(opts.saveKey, '-struct', 'key', '-v7');
end
end
if opts.extraPad > 0                                      % back to the normal overscan grid
    e = opts.extraPad;
    ph = sceneGet(scene, 'photons'); ph = ph(e + 1:end - e, e + 1:end - e, :);
    wv = sceneGet(scene, 'wave'); fov = sceneGet(scene, 'fov');
    scene = sceneCreate('empty');
    scene = sceneSet(scene, 'wavelength', wv);
    scene = sceneSet(scene, 'photons', ph);
    scene = sceneSet(scene, 'depth map', ones(size(ph, 1), size(ph, 2)));
    scene = sceneSet(scene, 'fov', fov);
    clear ph
end
end

M = cached(fullfile(P.camera, 'distortion', sprintf('map_%dx%d.mat', W, H)), @load);
if abs(M.Krender(1, 1) - fRender) > 0.01
    error('distortion map was made for f = %.2f px, render uses %.2f: rerun python -m s2r.camera.distortion', ...
        M.Krender(1, 1), fRender);
end
ph = sceneGet(scene, 'photons');
warped = zeros(H, W, size(ph, 3));
for k = 1:size(ph, 3)
    warped(:, :, k) = interp2(ph(:, :, k), double(M.mapx) + 1 + pad(1), double(M.mapy) + 1 + pad(2), ...
        'linear', 0);
end
scene = sceneSet(scene, 'photons', warped);
scene = sceneSet(scene, 'fov', 2 * atand((W / 2) / fRender));   % ISETCam: horizontal fov
preview = [];
if opts.mono && opts.previewAsync
    % the preview feeds nothing downstream: sort, scale and PNG write go to a background thread (same
    % pixels: element-wise operations and a sort, nothing whose bits depend on the thread)
    preview = parfeval(backgroundPool, @previewPng, 0, warped, fullfile(outDir, '1_scene_radiance.png'));
elseif opts.mono
    previewPng(warped, fullfile(outDir, '1_scene_radiance.png'));
else
    imwrite(sceneGet(scene, 'rgb'), fullfile(outDir, '1_scene_radiance.png'));
end

% Optics (s2r.twinOptics): blur only, no magnification (the warp above already set the geometry);
% f/2.8 (Arducam datasheet), measured Gaussian blur at this distance:
% sigma^2 = s0^2 + (G |1/z - 1/z_focus|)^2 (s2r.measure.edge_sharpness; extrapolated past 0.8 m).
ES = cached(fullfile(P.camera, 'optics', 'edge_sharpness', 'summary.json'), @(f) jsondecode(fileread(f)));
z = max(opts.distance_m, 0.2);
sigma_px = hypot(ES.s0_px, ES.G_px_m * abs(1 / z - 1 / ES.focus_m));
% That blur was measured on an iPad (an LCD emits no NIR), i.e. at ~550 nm. Diffraction grows with
% wavelength (Gaussian fit to the Airy core: sigma = 0.42 lambda N), so swap the 550 nm diffraction
% term for each band's in quadrature. NIR focus shift of the lens is NOT modelled (prompt 02
% measures it). docs/sensor/SPEC_AUDIT.md.
wv = sceneGet(scene, 'wave');                             % (the bands s2r.twinOptics gives its optical image)
kDiff = 0.42 * 2.8 / 3.0;                                 % px per um of wavelength (f/2.8, 3 um pixels)
sigmaW = sqrt(max(sigma_px^2 + kDiff^2 * ((wv(:)' / 1000).^2 - 0.55^2), 0.01));
if opts.mono                                              % one Gaussian: signal-weighted mean variance
    sigB = sqrt(max(sigma_px^2 + kDiff^2 * ((wv0(:)' / 1000).^2 - 0.55^2), 0.01));
    sigmaW = sqrt(sum(bandW(:)' .* sigB.^2) / sum(bandW));
end
p = 3e-6 * 1280 / W;                                      % same die; preview bins pixels
[oi, imageScale] = s2r.twinOptics(scene, sigmaW, fRender, p);

wvS = sceneGet(scene, 'wave');
if opts.mono
    sensor = template(['sensor ' mat2str(wvS(:)')], @() s2r.ov9281Sensor('gain', 0, 'wave', wvS));
else
    sensor = s2r.ov9281Sensor('gain', 0, 'wave', wvS);
end
if opts.mono                                              % QE is already in the signal: QE = 1 at 550 nm.
    % Set the fields directly: pixelSet treats a scalar QE as a multiplier on the existing curve and
    % leaves ISETCam's default 31-sample QE in place (sizes then mismatch in SignalCurrentDensity).
    px = sensorGet(sensor, 'pixel');
    px.spectrum.wave = 550; px.spectralQE = 1;
    sensor = sensorSet(sensor, 'pixel', px);
end
sensor = sensorSet(sensor, 'pixel size constant fill factor', [p p]);
sensor = sensorSet(sensor, 'size', [H W]);
sensor = sensorSet(sensor, 'auto exposure', false);
if opts.toneCurve
    % The B0332 outputs YUY2 only, through an internal tone curve (no raw mode): z = f(s), s = linear
    % signal above the pedestal (s2r.measure.fit_tone_curve, gain 0, GAMMA 100 / CONTRAST 32, VALIDATION
    % §4). f is measured up to s = 40; it is extended linearly to the gain-0 plateau, 243 DN, which the
    % flats reach by s = 62 (7.8 ms). PLACEHOLDER scale until the outdoor grey card: the model's
    % signal at the swing (full well) maps to s = 62. With the camera's AE (below) the frame's DN
    % does not depend on that scale; only exposure time and noise do.
    TC = cached(fullfile(P.camera, 'sensor', 'tone_curve.json'), @(f) jsondecode(fileread(f)));
    sClip = 62;
    sN = [TC.s_nodes(:); sClip]; zN = [TC.z_nodes(:); 243];
    blackDN = TC.black;
    fwell = sensorGet(sensor, 'pixel well capacity');
    sPerE = 256 / fwell / (256 - blackDN) * sClip * opts.sGain;   % electrons -> s (x analog gain)
end
tc = struct();
if opts.toneCurve, tc = struct('sN', sN, 'zN', zN, 'sClip', sClip, 'blackDN', blackDN); end
aeJob = [];
if isempty(opts.exposure_s)
    qe = sensorGet(sensor, 'spectral qe');               % pixel QE x colour filter x IR filter
    rate = sum(oiGet(oi, 'photons') .* reshape(qe(:), 1, 1, []), 3) * oiGet(oi, 'binwidth') * ...
        prod(sensorGet(sensor, 'pixel size')) * sensorGet(sensor, 'pixel fill factor');
    if opts.toneCurve && opts.aeTarget > 0
        % The camera's own AE, MEASURED (s2r.measure.ae_probe, 4 indoor scenes, VALIDATION §5): it holds
        % the power mean (mean z^2.5)^(1/2.5) of the output frame at ~126 DN (scene-to-scene CV 4%,
        % hysteresis ~5%). Solve for t on the noise-free frame by bisection in log t.
        % AE meters the default-GAMMA output (measured at GAMMA 100 only; at GAMMA 500 the black level
        % alone is ~156 DN, above the target, so metering after GAMMA would drive t to 0)
        % s2r.aeExposure: that bisection (50 steps on [1e-7, 1] s), or the same result bit for bit from
        % fewer full-frame evaluations
        if opts.aeAsync
            aeJob = s2r.aeExposure('start', rate, sN, zN, sPerE, sClip, opts.aePower, opts.aeTarget);
        else
            opts.exposure_s = s2r.aeExposure(rate, sN, zN, sPerE, sClip, opts.aePower, opts.aeTarget);
        end
    else
        opts.exposure_s = 0.6 * sensorGet(sensor, 'pixel well capacity') / median(rate(:));
    end
    clear rate
end
B = struct();                                             % what the second half needs
B.scene = scene; B.oi = oi; B.sensor = sensor; B.opts = opts; B.tc = tc; B.H = H; B.W = W; B.outDir = outDir;
B.preview = preview; B.z = z; B.sigma_px = sigma_px; B.exr = exr; B.imageScale = imageScale; B.aeJob = aeJob;
if opts.aeAsync
    T = struct('finish', @() secondHalf(B));
    T.aeJob = aeJob;
    return
end
T = secondHalf(B);
end

function T = secondHalf(B)
% From the exposure on: the sensor (its noise draws are here), the dark fixed pattern, the tone curve, the
% DN image. The statements are s2r.twinRender's own, moved here unchanged.
P = s2r.paths();
scene = B.scene; oi = B.oi; sensor = B.sensor; opts = B.opts; H = B.H; W = B.W; outDir = B.outDir;
preview = B.preview; z = B.z; sigma_px = B.sigma_px; exr = B.exr; imageScale = B.imageScale;
if opts.toneCurve
    sN = B.tc.sN; zN = B.tc.zN; sClip = B.tc.sClip; blackDN = B.tc.blackDN;
    gam = @(z) 255 * (z / 255) .^ (100 / opts.gamma);    % GAMMA control on top of the default curve
end
if ~isempty(B.aeJob), opts.exposure_s = s2r.aeExposure('take', B.aeJob); end
clear B
sensor = sensorSet(sensor, 'exp time', opts.exposure_s);
sensor = sensorCompute(sensor, oi);
% Dark fixed pattern MEASURED on this B0332 (s2r.measure.analyze_dark, 80 dark frames at gain 0):
% 2.1 DN rms, mostly column stripes (1.87 DN) and rows (0.80 DN). ISETCam's DSNU is i.i.d. per
% pixel and has no row FPN, so the measured map is added here, in volts before quantization, and
% not to pixels already at the swing (an ADC clips after the offset).
F = cached(fullfile(P.camera, 'sensor', 'dark_fpn.mat'), @(f) load(f, 'fpn_g000'));
fpn = double(F.fpn_g000);
if ~isequal(size(fpn), [H W]), fpn = imresize(fpn, [H W], 'box'); end
vs = sensorGet(sensor, 'pixel voltage swing');
v = sensorGet(sensor, 'volts');
sat = v >= vs;
if opts.toneCurve
    % tone curve (set up above); the dark FPN map was measured in output DN, so it goes after f
    sig = max(v / vs * 256 - blackDN, 0);                 % model linear signal, DN above black
    s = sig / (256 - blackDN) * sClip * opts.sGain;       % (read noise scales with sGain too: pessimistic)
    zc = gam(interp1(sN, zN, min(s, sClip), 'linear'));
    zc(sat | s >= sClip) = 243;
    dn = min(max(round(zc + fpn .* ~(sat | s >= sClip)), 0), 243);   % gain-0 output plateau
    sensor = sensorSet(sensor, 'dv', dn);
else
    v = min(max(v + fpn * vs / 256, 0), vs);
    v(sat) = vs;
    sensor = sensorSet(sensor, 'volts', v);
    sensor = sensorSet(sensor, 'dv', round(v / vs * 256));   % ISETCam's quantizer (analog2digital.m)
    dn = min(sensorGet(sensor, 'dv'), 255);                % ISETCam can return 256 (step = swing/2^8)
end
if opts.mono && opts.previewAsync
    % (the PNG's compression is 0.08 s; the pixels are final here, nothing below reads the file)
    preview(end + 1) = parfeval(backgroundPool, @imwrite, 0, uint8(dn), fullfile(outDir, '2_sensor_dn.png'));
else
    imwrite(uint8(dn), fullfile(outDir, '2_sensor_dn.png'));
end

fprintf('[twin] distance %.2f m: blur sigma %.2f px; scene mean %.0f cd/m2; exposure %.3f ms; DN mean %.1f [%d %d]\n', ...
    z, sigma_px, sceneGet(scene, 'mean luminance'), 1000 * opts.exposure_s, mean(dn(:)), min(dn(:)), max(dn(:)));
T = struct('scene', scene, 'oi', oi, 'sensor', sensor, 'dn', dn, 'sigma_px', sigma_px, ...
    'exposure_s', opts.exposure_s, 'exr', exr, 'optics_image_scale', imageScale);
if ~isempty(preview), T.preview = preview; end            % previewAsync: the two PNG writes' futures
end

function previewPng(warped, file)
% mono preview: the warped signal, its 99.5th percentile as white
v = sort(warped(:)); v = max(v(ceil(0.995 * numel(v))), eps);
imwrite(min(warped / v, 1), file);
end

function x = cached(file, loader)
% A calibration file's contents, loaded once per MATLAB session and again whenever the file changes
% (size or date), instead of once per frame.
persistent cache
if isempty(cache), cache = containers.Map(); end
d = dir(file);
if isempty(d), error('s2r.twinRender: no %s', file); end
stamp = [d.bytes d.datenum];
if isKey(cache, file)
    c = cache(file);
    if isequal(c.stamp, stamp), x = c.x; return; end
end
x = loader(file);
cache(file) = struct('stamp', stamp, 'x', x);
end

function x = template(key, maker)
% An object that ISETCam builds the same way on every call (the empty scene: a Macbeth chart built and
% emptied; the sensor model before the frame's own settings), built once per MATLAB session. A struct is
% a value, so the caller's changes never reach the stored copy. No arithmetic is skipped or changed.
persistent store
if isempty(store), store = containers.Map(); end
if ~isKey(store, key), store(key) = maker(); end
x = store(key);
end

function S = boxDown(S, k)
% k x k block means (a 0.5 px box pixel filter: exact for a k x supersampled render)
[h, w] = size(S);
S = reshape(mean(reshape(S, k, h / k, k, w / k), [1 3]), h / k, w / k);
end
