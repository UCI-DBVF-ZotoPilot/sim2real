% twin_case.m - regression case G2: the camera model only (twinRender with a saved radiance.exr, no pbrt,
% no GPU) on a frozen 10 m grass render, fixed RNG. Called by tests/regression/run.py with the output folder
% in env S2R_REG_OUT; run.py compares 2_sensor_dn.png and 3_mjpeg.png byte for byte with the golden copy.

ieInit;                                                    % clears the workspace: call it first
here = fileparts(mfilename('fullpath'));
root = fullfile(here, '..', '..');
addpath(fullfile(root, 'scene'), fullfile(root, 'sensor'), fullfile(root, 'matlab'));
outDir = getenv('S2R_REG_OUT');
P = jsondecode(fileread(fullfile(here, 'data', 'twin', 'pose.json')));
thisR = piRead(fullfile(root, 'work', 'scenes', 'payload_grass', 'payload_grass.pbrt'), 'exporter', 'Copy');
thisR.set('outputfile', fullfile(piRootPath, 'local', 'payload_grass', 'payload_grass.pbrt'));
cam = P.camera_m(:)';
thisR.set('from', cam); thisR.set('to', [cam(1:2) 0]); thisR.set('up', [0 1 0]);
rng(1);
T = twinRender(thisR, outDir, 'W', 1280, 'H', 800, 'distance_m', P.height_m - 0.435, 'meanLuminance', -1, ...
    'radianceScale', P.radiance_scale, 'exr', fullfile(here, 'data', 'twin', 'radiance.exr'));
fid = fopen(fullfile(outDir, 'twin.json'), 'w');
fprintf(fid, '%s', jsonencode(struct('exposure_s', T.exposure_s, 'sigma_px', T.sigma_px))); fclose(fid);
python = fullfile(root, '.venv', 'Scripts', 'python.exe');
system(sprintf('"%s" "%s" "%s"', python, fullfile(root, 'scene', 'mjpeg_stage.py'), fullfile(outDir, '2_sensor_dn.png')));
