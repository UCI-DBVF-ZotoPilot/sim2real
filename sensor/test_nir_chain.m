% test_nir_chain.m - unit checks for the 400-1000 nm camera chain (no rendering, no GPU).
% Run: matlab -batch "run('%USERPROFILE%\projects\dbvf_studies\sim2real\sensor\test_nir_chain.m')"
ieInit;
here = fileparts(mfilename('fullpath'));
addpath(here, fullfile(here, '..', 'scene'));
ok = true;

% 1. The sensor sees NIR: QE x filters at 850/940 nm equals the OV9281 curve (no hidden IR cut).
s = ov9281Sensor('wave', 400:10:1000);
w = sensorGet(s, 'wave'); q = sensorGet(s, 'spectral qe');
fprintf('spectral QE at 550/850/940/1000 nm: %.2f %.2f %.2f %.2f\n', interp1(w, q, [550 850 940 1000]));
ok = ok & q(w == 850) > 0.3 & q(w == 940) > 0.15;

% 2. Electrons from a monochromatic 850 nm scene are nonzero; a 31-band and a 61-band scene with
%    the same 400-700 nm content give the same electrons.
mk = @(wave, ph) sceneSet(sceneSet(sceneSet(sceneCreate('empty'), 'wavelength', wave), 'photons', ph), 'fov', 10);
w61 = 400:10:1000; w31 = 400:10:700;
spec = 1e17 * ones(1, 1, 61);                 % photons/s/sr/m^2/nm, flat
ph61 = repmat(spec, 32, 32); ph31 = ph61(:, :, 1:31);
nir = zeros(32, 32, 61); nir(:, :, w61 == 850) = 1e18;
e = @(sc) mean(sensorGet(sensorCompute(sensorSet(sensorSet(sensorSet(ov9281Sensor('wave', sceneGet(sc, 'wave')), ...
    'size', [32 32]), 'exp time', 1e-4), 'noise flag', 0), oiCompute(oiCreate('diffraction limited'), sc)), 'electrons'), 'all');
e61 = e(mk(w61, ph61)); e31 = e(mk(w31, ph31)); e850 = e(mk(w61, nir));
ph61vis = ph61; ph61vis(:, :, w61 > 700) = 0; e61vis = e(mk(w61, ph61vis));
fprintf('electrons: flat 61-band %.0f, flat 31-band %.0f, 61-band with >700 nm zeroed %.0f, 850 nm only %.0f\n', ...
    e61, e31, e61vis, e850);
ok = ok & e850 > 10 & abs(e61vis - e31) / e31 < 0.03 & e61 > 1.5 * e31;

% 3. Sun and sky spectra: sky much bluer than the sun; both reach 1005 nm.
[sun, sky] = sunSkySpectra();
sw = sun(1:2:end); sv = sun(2:2:end); kv = sky(2:2:end);
r = @(v) interp1(sw, v, 950) / interp1(sw, v, 550);
fprintf('950/550 nm ratio: sun %.2f, sky %.3f; range %d-%d nm\n', r(sv), r(kv), sw(1), sw(end));
ok = ok & sw(end) >= 1005 & r(kv) < 0.4 * r(sv);   % 9000 K blackbody (old sky): 0.26

% 4. ISET3d keeps the payload's spectral materials and the tabulated lights through piRead/piWrite.
R = piRead(fullfile(here, '..', 'scene', 'payload_scene', 'payload_scene.pbrt'));
R.set('outputfile', fullfile(piRootPath, 'local', 'payload_scene_test', 'payload_scene_test.pbrt'));
R.set('light', piLightCreate('sun', 'type', 'distant', 'spd', sun, 'specscale', 1), 'add');
piWrite(R);
txt = fileread(fullfile(piRootPath, 'local', 'payload_scene_test', 'payload_scene_test_materials.pbrt'));
lt = fileread(fullfile(piRootPath, 'local', 'payload_scene_test', 'payload_scene_test.pbrt'));
lf = dir(fullfile(piRootPath, 'local', 'payload_scene_test', '*.pbrt'));   % lights go in _geometry
for k = 1:numel(lf), lt = [lt fileread(fullfile(lf(k).folder, lf(k).name))]; end %#ok<AGROW>
hasSpec = contains(txt, '1005') && ~contains(txt, 'rgb reflectance');
hasSun = contains(lt, '1005');
fprintf('written materials spectral to 1005 nm: %d; sun spectrum to 1005 nm: %d\n', hasSpec, hasSun);
ok = ok & hasSpec & hasSun;

% ---- known-answer tests (prompt 02 audit, 2026-12-07) -------------------------------------------
tol = @(a, b, r) abs(a - b) <= r * abs(b);
% 5. Pixel geometry: fill factor 1 (QE is effective pixel QE), 3 um pixel, 10 000 e well (MOCK).
s = ov9281Sensor('wave', w61);
ff = sensorGet(s, 'pixel fill factor');
fprintf('5. fill factor %.3f, pixel %.2f um\n', ff, 1e6 * sensorGet(s, 'pixel width'));
ok = ok & ff == 1;

% 6. Uniform scene of known radiance through the twin's optics -> irradiance and electrons by hand.
%    ISETCam: E = pi L / (m^2 + 4 N^2 (1+|m|)^2) (oiCalculateIrradiance.m; paraxial, +3.2% vs the
%    exact pi L/(1+4N^2) at f/2.8). Electrons = sum(E QE) dlambda A t.
L = 1e16; N = 2.8; f = 914.7 * 3e-6; t = 1e-3;
sc = mk(w61, L * ones(64, 64, 61)); sc = sceneSet(sc, 'distance', 10); sc = sceneSet(sc, 'fov', 5);
oi = oiCreate('psf'); oi = oiSet(oi, 'wave', w61);
op = siSynthetic('gaussian', oi, 1.5 * ones(1, 61), ones(1, 61));
op = opticsSet(opticsSet(op, 'focal length', f), 'fnumber', N);
oi = oiSet(oiSet(oiSet(oiSet(oi, 'optics', op), 'optics model', 'shiftInvariant'), ...
    'compute method', 'opticsotf'), 'optics offaxis method', 'skip');
oi = oiCompute(oi, sc, 'crop', true);
m = f / (10 - f);
Ehand = pi * L / (m^2 + 4 * N^2 * (1 + m)^2);
E = oiGet(oi, 'photons'); c = round(size(E, 1) / 2);
rE = mean(E(c, c, :)) / Ehand;
s = sensorSet(sensorSet(sensorSet(sensorSet(ov9281Sensor('wave', w61), 'size', [32 32]), ...
    'auto exposure', false), 'exp time', t), 'noise flag', 0);
s = sensorCompute(s, oi);
q = sensorGet(s, 'spectral qe');
ehand = sum(Ehand * q(:)') * 10 * (3e-6)^2 * t;
el = mean(sensorGet(s, 'electrons'), 'all');
fprintf('6. OI irradiance / hand %.4f; electrons %.1f vs hand %.1f\n', rE, el, ehand);
ok = ok & tol(rE, 1, 0.005) & tol(el, ehand, 0.005);

% 7. Electrons -> DN, gain 0, no noise: DN = 22 + e / 10000 * 256 (black level measured, scale MOCK).
dv = mean(sensorGet(s, 'dv'), 'all');
dvHand = round(22 + el / 10000 * 256);
fprintf('7. DN %.2f vs hand %d\n', dv, dvHand);
ok = ok & abs(dv - dvHand) <= 1;

% 8. Gain 100: black 22 + 84.5 = 106.5 DN (measured), signal x2.8 (MOCK gain law).
%    (a quarter of test 6's exposure, so black + signal stays below the 255 clip)
sg = sensorSet(sensorSet(sensorSet(sensorSet(ov9281Sensor('wave', w61, 'gain', 100), 'size', [32 32]), ...
    'auto exposure', false), 'exp time', t / 4), 'noise flag', 0);
dark = sensorCompute(sg, oiCompute(oi, sceneSet(sc, 'photons', zeros(64, 64, 61)), 'crop', true));
sg = sensorCompute(sg, oi);
dvDark = mean(sensorGet(dark, 'dv'), 'all'); dvG = mean(sensorGet(sg, 'dv'), 'all');
sigHand = el / 4 / 10000 * 256 * 2.8;
fprintf('8. gain 100: black %.1f DN (expect 106-107), signal %.1f DN (expect %.1f)\n', dvDark, ...
    dvG - dvDark, sigHand);
ok = ok & abs(dvDark - 106.5) <= 1 & abs((dvG - dvDark) - sigHand) <= 1.5;

% 9. Monochromatic 850 nm and 31-vs-61 band agreement: tests 2 above. Out-of-band light (a
%    line at 1005 nm, beyond the last band centre) cannot enter: the scene grid stops at 1000 nm.

if ok, disp('NIR chain checks: PASS'); else, error('NIR chain checks: FAIL'); end
