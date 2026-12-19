% twin_case.m - regression case G2: the camera model only (s2r.twinRender with a saved radiance.exr, no pbrt,
% no GPU) on a frozen 10 m grass render, fixed RNG. Called by tests/regression/run.py with the output folder
% in env S2R_REG_OUT; run.py compares 2_sensor_dn.png and 3_mjpeg.png byte for byte with the golden copy.
% The end of this file is case G7 (every MATLAB file parses; the short optics path against oiCompute; a
% frame in two halves against the one call).

ieInit;                                                    % clears the workspace: call it first
here = fileparts(mfilename('fullpath'));
root = fullfile(here, '..', '..');
addpath(fullfile(root, 'matlab'));
outDir = getenv('S2R_REG_OUT');
P = jsondecode(fileread(fullfile(here, 'data', 'twin', 'pose.json')));
thisR = piRead(fullfile(root, 'work', 'scenes', 'payload_grass', 'payload_grass.pbrt'), 'exporter', 'Copy');
thisR.set('outputfile', fullfile(piRootPath, 'local', 'payload_grass', 'payload_grass.pbrt'));
cam = P.camera_m(:)';
thisR.set('from', cam); thisR.set('to', [cam(1:2) 0]); thisR.set('up', [0 1 0]);
rng(1);
T = s2r.twinRender(thisR, outDir, 'W', 1280, 'H', 800, 'distance_m', P.height_m - 0.435, 'meanLuminance', -1, ...
    'radianceScale', P.radiance_scale, 'exr', fullfile(here, 'data', 'twin', 'radiance.exr'));
fid = fopen(fullfile(outDir, 'twin.json'), 'w');
fprintf(fid, '%s', jsonencode(struct('exposure_s', T.exposure_s, 'sigma_px', T.sigma_px))); fclose(fid);
python = s2r.config().python;
system(sprintf('"%s" -m s2r.camera.mjpeg "%s"', python, fullfile(outDir, '2_sensor_dn.png')));

% Regression case G7 (2026-12-19), in the same MATLAB session: two guards that need no golden image.
% (a) Every MATLAB file under matlab/ parses. The cases load only some of the package; a syntax slip in
%     s2r.renderPayloadPoses once passed this regression and was found by a GPU job.
% (b) s2r.twinOptics' short path gives the optical image that ISETCam's own oiCompute gives
%     (S2R_OPTICS=iset): the whole oi struct and the DN image, for the multi-band call above and for the
%     mono path. The goldens could not show a drift after an ISETCam update, because they would be
%     recorded again from the short path itself.
% (c) A frame in two halves (s2r.twinRender 'aeAsync': the exposure search on a background thread, the
%     rest in T.finish) gives what the one call gives: exposure, optical image, sensor struct and DN image.
%     And the first half draws nothing from the random stream (the halves of two frames interleave in
%     s2r.renderPayloadPoses, so a draw there would move the noise).
chk = struct('load_errors', {{}});
files = dir(fullfile(root, 'matlab', '**', '*.m'));
tmp = tempname; mkdir(tmp); was = cd(tmp);
for k = 1:numel(files)
    try
        pcode(fullfile(files(k).folder, files(k).name));
    catch e
        chk.load_errors{end + 1} = sprintf('%s: %s', files(k).name, e.message);
    end
end
cd(was); rmdir(tmp, 's');
chk.files_found = numel(files) >= 15;                   % (the count itself changes with the code; 20 today)
args = {'W', 1280, 'H', 800, 'distance_m', P.height_m - 0.435, 'meanLuminance', -1, ...
    'radianceScale', P.radiance_scale, 'exr', fullfile(here, 'data', 'twin', 'radiance.exr')};
wasOptics = getenv('S2R_OPTICS');
restoreOptics = onCleanup(@() setenv('S2R_OPTICS', wasOptics));
runs = {'bands_iset', 'iset', {}; 'mono_short', '', {'mono', true}; 'mono_iset', 'iset', {'mono', true}};
oiOf = struct('bands_short', getByteStreamFromArray(T.oi));
dnOf = struct('bands_short', T.dn);                     % (not the PNG's bytes: imwrite stamps the time into it)
for k = 1:size(runs, 1)
    d = fullfile(outDir, ['optics_' runs{k, 1}]); mkdir(d);
    setenv('S2R_OPTICS', runs{k, 2});
    rng(1);
    Tk = s2r.twinRender(thisR, d, args{:}, runs{k, 3}{:});
    oiOf.(runs{k, 1}) = getByteStreamFromArray(Tk.oi);
    dnOf.(runs{k, 1}) = Tk.dn;
    if strcmp(runs{k, 1}, 'mono_short'), Tmono = Tk; end
end
clear restoreOptics
chk.optics_short_equals_iset_bands = isequal(oiOf.bands_short, oiOf.bands_iset) && isequal(dnOf.bands_short, dnOf.bands_iset);
chk.optics_short_equals_iset_mono = isequal(oiOf.mono_short, oiOf.mono_iset) && isequal(dnOf.mono_short, dnOf.mono_iset);
chk.mono_differs_from_bands = ~isequal(dnOf.mono_short, dnOf.bands_short);   % the two paths were both run
d = fullfile(outDir, 'two_halves'); mkdir(d);
rng(1); s0 = rng;
T2 = s2r.twinRender(thisR, d, args{:}, 'mono', true, 'aeAsync', true);
chk.first_half_draws_nothing = isequal(rng, s0);
T2 = T2.finish();
chk.two_halves_equal_one_call = isequal(T2.exposure_s, Tmono.exposure_s) && isequal(T2.dn, Tmono.dn) && ...
    isequal(getByteStreamFromArray(T2.oi), getByteStreamFromArray(Tmono.oi)) && ...
    isequal(getByteStreamFromArray(T2.sensor), getByteStreamFromArray(Tmono.sensor));
fid = fopen(fullfile(outDir, 'checks.json'), 'w'); fprintf(fid, '%s', jsonencode(chk)); fclose(fid);
