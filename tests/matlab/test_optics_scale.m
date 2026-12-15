% test_optics_scale.m - the twin's optics + sensor stage must not change image geometry (no rendering,
% no GPU). s2r.twinRender's distortion warp already puts the image on the real pixel grid (calibrated K),
% so two points 999 px apart must stay 999 px apart on the sensor, at any scene depth.
% Before 2026-12-14 ISETCam sized the optical image at the image distance f d/(d - f) for the depth map's
% central depth d (1 m on the mono path): every render was magnified 1.00296 about the image centre.
% Run: matlab -batch "run('<sim2real>\tests\matlab\test_optics_scale.m')"
ieInit;
here = fileparts(mfilename('fullpath'));
addpath(fullfile(here, '..', '..', 'matlab'));
W = 1280; H = 800; p = 3e-6; fRender = 914.5130167122192;   % the 1280x800 distortion map's Krender
ok = true;
for depth = [1 4 100]
    S = zeros(H, W) + 1e14;
    S(401, 641 + 499) = 1e18; S(401, 641 - 500) = 1e18;      % 0-based columns 1139 and 140, row 400
    scene = sceneCreate('empty'); scene = sceneSet(scene, 'wavelength', 550);
    scene = sceneSet(scene, 'photons', S); scene = sceneSet(scene, 'depth map', depth * ones(H, W));
    scene = sceneSet(scene, 'fov', 2 * atand((W / 2) / fRender));
    [oi, imageScale] = s2r.twinOptics(scene, 1.0, fRender, p);
    sensor = sensorCreate('monochrome'); sensor = sensorSet(sensor, 'wave', 550);
    px = sensorGet(sensor, 'pixel'); px.spectrum.wave = 550; px.spectralQE = 1;
    sensor = sensorSet(sensor, 'pixel', px);
    sensor = sensorSet(sensor, 'filter spectra', 1); sensor = sensorSet(sensor, 'ir filter', 1);
    sensor = sensorSet(sensor, 'pixel size constant fill factor', [p p]); sensor = sensorSet(sensor, 'size', [H W]);
    sensor = sensorSet(sensor, 'noise flag', 0); sensor = sensorSet(sensor, 'auto exposure', false);
    sensor = sensorSet(sensor, 'exp time', 1e-6);
    v = sensorGet(sensorCompute(sensor, oi), 'volts'); v = v - median(v(:));
    c = zeros(1, 2);
    cols0 = [1139 140];
    for k = 1:2
        cc = cols0(k) - 10:cols0(k) + 10;                      % 0-based
        win = v(396:406, cc + 1);
        c(k) = sum(win, 1) * cc(:) / sum(win(:));
    end
    mag = (c(1) - c(2)) / 999;
    fprintf('depth %5.1f m: oi/sensor width %.6f; dots at %.3f %.3f (0-based), magnification %.6f\n', ...
        depth, imageScale, c, mag);
    ok = ok & abs(mag - 1) < 1e-4 & abs(imageScale - 1) < 1e-6 & abs(mean(c) - 639.5) < 0.02;
end
if ok, fprintf('test_optics_scale: PASS\n'); else, error('test_optics_scale: FAIL'); end
