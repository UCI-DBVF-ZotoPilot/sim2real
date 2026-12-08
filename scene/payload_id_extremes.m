% payload_id_extremes.m - camera-tuning extremes on the ID-coded payload over grass: re-run ONLY the camera
% model (no pbrt, no GPU) on each saved render in renders/payload_idx_A*/h*/radiance.exr (written by
% payload_grass_sweep.m), with the same variants as payload_sweep.m. Output:
% renders/payload_idx_extremes/<design>_<pose>_<variant>/ ; score with s2r.eval.payload + s2r.eval.decode_id.
%
%   matlab -batch "run('%USERPROFILE%\projects\dbvf_studies\sim2real\scene\payload_id_extremes.m')"

ieInit;
here = fileparts(mfilename('fullpath'));
work = fullfile(here, '..', 'work');                 % generated scenes + renders (not versioned)
addpath(fullfile(here, '..', 'sensor'), fullfile(here, '..', 'matlab'));
python = s2r.config().python;                         % venv with the s2r package (pip install -e .)
sceneName = 'payload_grass';
zTop = 0.405 + 0.03;
V = { ...
    'base',            {};
    'ae_050',          {'aeTarget', 50};
    'ae_080',          {'aeTarget', 80};
    'ae_180',          {'aeTarget', 180};
    'ae_220',          {'aeTarget', 220};
    'ae_240',          {'aeTarget', 240};
    'gain_x4',         {'sGain', 4};
    'gain_x10',        {'sGain', 10.5};
    'gain_x30',        {'sGain', 30};
    'gamma_072',       {'gamma', 72};
    'gamma_500',       {'gamma', 500};
    'gain_x10_ae_050', {'sGain', 10.5, 'aeTarget', 50};
    'gain_x10_g500',   {'sGain', 10.5, 'gamma', 500};
    'linear',          {'toneCurve', false}};
D = dir(fullfile(work, 'renders', 'payload_idx_A*', 'h*', 'radiance.exr'));
thisR = piRead(fullfile(work, 'scenes', sceneName, [sceneName '.pbrt']), 'exporter', 'Copy');
thisR.set('outputfile', fullfile(piRootPath, 'local', sceneName, [sceneName '.pbrt']));
for j = 1:numel(D)
    [~, design] = fileparts(fileparts(D(j).folder)); [~, pose] = fileparts(D(j).folder);
    P = jsondecode(fileread(fullfile(D(j).folder, 'pose.json')));
    cam = P.camera_m(:)';
    thisR.set('from', cam); thisR.set('to', [cam(1:2) 0]); thisR.set('up', [0 1 0]);
    for i = 1:size(V, 1)
        if isfile(fullfile(here, 'STOP_SWEEP')), fprintf('[extremes] STOP_SWEEP found\n'); return; end
        outDir = fullfile(work, 'renders', 'payload_idx_extremes', ...
            sprintf('%s_%s_%s', strrep(design, 'payload_idx_', ''), pose, V{i, 1}));
        if isfile(fullfile(outDir, '3_mjpeg.png')), continue; end
        rng(i);
        T = twinRender(thisR, outDir, 'W', 1280, 'H', 800, 'distance_m', P.height_m - zTop, ...
            'meanLuminance', -1, 'radianceScale', P.radiance_scale, 'exr', fullfile(D(j).folder, 'radiance.exr'), ...
            V{i, 2}{:});
        P2 = P; P2.variant = V{i, 1}; P2.exposure_s = T.exposure_s;
        fid = fopen(fullfile(outDir, 'pose.json'), 'w'); fprintf(fid, '%s', jsonencode(P2)); fclose(fid);
        [st, msg] = system(sprintf('"%s" -m s2r.camera.mjpeg "%s"', python, ...
            fullfile(outDir, '2_sensor_dn.png')));
        if st ~= 0, warning('mjpeg stage failed: %s', msg); end
    end
end
fprintf('[extremes] wrote %s\n', fullfile(work, 'renders', 'payload_idx_extremes'));
