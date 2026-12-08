% nir_ablation.m - does rendering 700-1000 nm change the B0332 frame? (no GPU needed)
%
% For each rendered view of a field (renders/<FIELD>/<view>/radiance.exr + view.json, written by
% render_field.m with the NIR build), runs the same twin chain on the same render cut to bands
% <= 700 nm. That is exactly what the visible-only pbrt build gives for the same light paths (band
% k's radiance doesn't depend on other bands), without a second render. Output:
% renders/<FIELD>_vis/<view>/. Then: python -m s2r.eval.field renders/<FIELD> renders/<FIELD>_vis
% and python -m s2r.eval.compare_nir renders/<FIELD>.
%
% Run: matlab -batch "setenv('FIELD','field_nir_base'); run('%USERPROFILE%\projects\dbvf_studies\sim2real\scene\nir_ablation.m')"
% FIELD (default field_nir_base); VIEWS (comma list, default all rendered views).

ieInit;
here = fileparts(mfilename('fullpath'));
work = fullfile(here, '..', 'work');                 % generated scenes + renders (not versioned)
addpath(fullfile(here, '..', 'sensor'), fullfile(here, '..', 'matlab'));
FIELD = getenv('FIELD'); if isempty(FIELD), FIELD = 'field_nir_base'; end
VIEWS = getenv('VIEWS');
python = s2r.config().python;                         % venv with the s2r package (pip install -e .)
src = fullfile(work, 'renders', FIELD);
thisR = piRead(fullfile(work, 'scenes', FIELD, [FIELD '.pbrt']), 'exporter', 'Copy');

d = dir(fullfile(src, '*', 'radiance.exr'));
for i = 1:numel(d)
    vdir = d(i).folder; [~, name] = fileparts(vdir);
    if ~isempty(VIEWS) && ~ismember(name, strtrim(split(VIEWS, ','))), continue; end
    view = jsondecode(fileread(fullfile(vdir, 'view.json')));
    if ~isfield(view, 'radiance_scale') || view.bands ~= 61
        fprintf('[ablation] %s: not a 61-band render with a stored radiance scale, skipping\n', name); continue
    end
    thisR.set('from', view.from(:)'); thisR.set('to', view.to(:)'); thisR.set('up', view.up(:)');
    outDir = fullfile(work, 'renders', [FIELD '_vis'], name);
    T = twinRender(thisR, outDir, 'spp', view.spp, 'distance_m', norm(view.from - view.to), ...
        'meanLuminance', -1, 'radianceScale', view.radiance_scale, ...
        'exr', fullfile(vdir, 'radiance.exr'), 'maxWave', 700);
    % NIR share of the full-band frame's signal (electrons summed over the frame, split at 700 nm)
    F = twinRender(thisR, fullfile(work, 'renders', 'nir_ablation', FIELD, name), 'spp', view.spp, ...
        'distance_m', norm(view.from - view.to), 'meanLuminance', -1, 'radianceScale', view.radiance_scale, ...
        'exr', fullfile(vdir, 'radiance.exr'), 'exposure_s', view.exposure_s);
    w = oiGet(F.oi, 'wave'); qe = sensorGet(F.sensor, 'spectral qe');
    e = squeeze(sum(sum(oiGet(F.oi, 'photons'), 1), 2)) .* qe(:);
    nirShare = sum(e(w > 700)) / sum(e);
    fprintf('[ablation] %s: %.0f%% of signal above 700 nm; AE exposure %.3f ms (400-1000) vs %.3f ms (400-700)\n', ...
        name, 100 * nirShare, 1e3 * view.exposure_s, 1e3 * T.exposure_s);
    vv = struct('name', name, 'from', view.from, 'to', view.to, 'up', view.up, 'sigma_px', T.sigma_px, ...
        'exposure_s', T.exposure_s, 'scene_mean_cd_m2', sceneGet(T.scene, 'mean luminance'), ...
        'radiance_scale', view.radiance_scale, 'bands', 31, 'spp', view.spp, 'nir_share_full', nirShare);
    fid = fopen(fullfile(outDir, 'view.json'), 'w'); fprintf(fid, '%s', jsonencode(vv)); fclose(fid);
    [st, msg] = system(sprintf('"%s" -m s2r.camera.mjpeg "%s"', python, fullfile(outDir, '2_sensor_dn.png')));
    if st ~= 0, warning('mjpeg stage failed: %s', msg); end
end
