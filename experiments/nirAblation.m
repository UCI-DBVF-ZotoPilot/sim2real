function nirAblation(opts)
% nirAblation - does rendering 700-1000 nm change the B0332 frame? Camera model only, no pbrt or GPU.
%
% For each rendered view of a field (work/renders/<Field>/<view>/radiance.exr + view.json, from
% renderField with the NIR build), runs the same twin chain on the same render cut to bands <= 700 nm.
% That is what the visible-only pbrt build gives for the same light paths (band k's radiance doesn't
% depend on other bands), without a second render. Output: work/renders/<Field>_vis/<view>/.
%
%   nirAblation()                                          % field_nir_base, every 61-band view
%   nirAblation('Field', 'paint_base', 'Views', "H_30ft")
%
% Then: python -m s2r.eval.field work/renders/<Field> work/renders/<Field>_vis
%       python -m s2r.eval.compare_nir work/renders/<Field>

arguments
    opts.Field (1,:) char = 'field_nir_base'
    opts.Views string = string.empty          % subset of view names; empty = all rendered views
end
s2r.isetInit();
p = s2r.paths();
src = fullfile(p.renders, opts.Field);
thisR = piRead(fullfile(p.scenes, opts.Field, [opts.Field '.pbrt']), 'exporter', 'Copy');

d = dir(fullfile(src, '*', 'radiance.exr'));
for i = 1:numel(d)
    vdir = d(i).folder; [~, name] = fileparts(vdir);
    if ~isempty(opts.Views) && ~ismember(name, strtrim(opts.Views)), continue; end
    view = jsondecode(fileread(fullfile(vdir, 'view.json')));
    if ~isfield(view, 'radiance_scale') || view.bands ~= 61
        fprintf('[ablation] %s: not a 61-band render with a stored radiance scale, skipping\n', name); continue
    end
    thisR.set('from', view.from(:)'); thisR.set('to', view.to(:)'); thisR.set('up', view.up(:)');
    outDir = fullfile(p.renders, [opts.Field '_vis'], name);
    T = s2r.twinRender(thisR, outDir, 'spp', view.spp, 'distance_m', norm(view.from - view.to), ...
        'meanLuminance', -1, 'radianceScale', view.radiance_scale, ...
        'exr', fullfile(vdir, 'radiance.exr'), 'maxWave', 700);
    % NIR share of the full-band frame's signal (electrons summed over the frame, split at 700 nm)
    F = s2r.twinRender(thisR, fullfile(p.renders, 'nir_ablation', opts.Field, name), 'spp', view.spp, ...
        'distance_m', norm(view.from - view.to), 'meanLuminance', -1, 'radianceScale', view.radiance_scale, ...
        'exr', fullfile(vdir, 'radiance.exr'), 'exposure_s', view.exposure_s);
    w = oiGet(F.oi, 'wave'); qe = sensorGet(F.sensor, 'spectral qe');
    e = squeeze(sum(sum(oiGet(F.oi, 'photons'), 1), 2)) .* qe(:);
    nirShare = sum(e(w > 700)) / sum(e);
    fprintf('[ablation] %s: %.0f%% of signal above 700 nm; AE exposure %.3f ms (400-1000) vs %.3f ms (400-700)\n', ...
        name, 100 * nirShare, 1e3 * view.exposure_s, 1e3 * T.exposure_s);
    s2r.writeJson(fullfile(outDir, 'view.json'), struct('name', name, 'from', view.from, 'to', view.to, ...
        'up', view.up, 'sigma_px', T.sigma_px, 'exposure_s', T.exposure_s, ...
        'scene_mean_cd_m2', sceneGet(T.scene, 'mean luminance'), 'radiance_scale', view.radiance_scale, ...
        'bands', 31, 'spp', view.spp, 'nir_share_full', nirShare));
    s2r.mjpegStage(fullfile(outDir, '2_sensor_dn.png'));
end
end
