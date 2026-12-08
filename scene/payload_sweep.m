% payload_sweep.m - camera-tuning tolerance of the ringed payload: re-run ONLY the camera model on the
% saved payload render (renders/payload_scene/radiance.exr; no pbrt, no GPU) across the extremes of
% the B0332's settings, then the MJPEG stage. Score with s2r.eval.payload.
%
%   matlab -batch "run('%USERPROFILE%\projects\dbvf_studies\sim2real\scene\payload_sweep.m')"
%
% Variants (sensor/VALIDATION.md §4-5):
%   ae_*     the camera's AE target (power mean of output DN, measured 126 indoors but haphazardly):
%            50 = ~1.5 stops under, 240 = blown out
%   gain_*   electrons -> output scale x k: analog gain (gain 100 ~ x10.5) or a conversion-gain error;
%            AE then shortens the exposure, so shot noise rises
%   gamma_*  UVC GAMMA 72 / 500 (approximate power law on the default curve)
%   linear   the pre-2026-12-07 linear model with the 60%-of-well AE

ieInit;
here = fileparts(mfilename('fullpath'));
work = fullfile(here, '..', 'work');                 % generated scenes + renders (not versioned)
addpath(fullfile(here, '..', 'sensor'), fullfile(here, '..', 'matlab'));
sceneName = getenv('PAYLOAD_SCENE'); if isempty(sceneName), sceneName = 'payload_scene'; end   % e.g. payload_scene_norings
thisR = piRead(fullfile(work, 'scenes', sceneName, [sceneName '.pbrt']), 'exporter', 'Copy');
thisR.set('outputfile', fullfile(piRootPath, 'local', sceneName, [sceneName '.pbrt']));
meta = jsondecode(fileread(fullfile(work, 'scenes', sceneName, 'scene_meta.json')));
exr = fullfile(work, 'renders', sceneName, 'radiance.exr');
python = s2r.config().python;                         % venv with the s2r package (pip install -e .)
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
rng(1);                                                     % same noise draw per run
for i = 1:size(V, 1)
    outDir = fullfile(work, 'renders', ['payload_sweep' strrep(sceneName, 'payload_scene', '')], V{i, 1});
    rng(i);
    T = twinRender(thisR, outDir, 'W', 1280, 'H', 800, 'distance_m', meta.height_m - 0.431, ...
        'meanLuminance', 6000, 'exr', exr, V{i, 2}{:});
    fid = fopen(fullfile(outDir, 'variant.json'), 'w');
    fprintf(fid, '%s', jsonencode(struct('name', V{i, 1}, 'exposure_s', T.exposure_s, ...
        'opts', {V{i, 2}}))); fclose(fid);
    [st, msg] = system(sprintf('"%s" -m s2r.camera.mjpeg "%s"', python, ...
        fullfile(outDir, '2_sensor_dn.png')));
    if st ~= 0, warning('mjpeg stage failed: %s', msg); end
end
fprintf('[sweep] wrote %s\n', fullfile(work, 'renders', 'payload_sweep'));
