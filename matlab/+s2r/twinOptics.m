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
oi = oiCreate('psf');
oi = oiSet(oi, 'wave', sceneGet(scene, 'wave'));
nW = numel(oiGet(oi, 'wave'));
optics = siSynthetic('gaussian', oi, sigmaW * 3, ones(1, nW));
optics = opticsSet(optics, 'focal length', F * dC / (dC + F));   % image distance f dC/(dC - f) = F
optics = opticsSet(optics, 'fnumber', 2.8);
oi = oiSet(oi, 'optics', optics);
oi = oiSet(oi, 'optics model', 'shiftInvariant');
oi = oiSet(oi, 'compute method', 'opticsotf');
oi = oiSet(oi, 'optics offaxis method', 'skip');          % until flat frames measure falloff
oi = oiCompute(oi, scene, 'crop', true);
imageScale = oiGet(oi, 'width') / (sceneGet(scene, 'cols') * pixel_m);
assert(abs(imageScale - 1) < 1e-6, 's2r.twinOptics: optical image is %.6f x the sensor width', imageScale);
end
