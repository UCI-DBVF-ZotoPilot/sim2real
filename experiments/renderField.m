function renderField(opts)
% renderField - mock B0332 frames over the DBVF 2026-27 course (RFP v2 Fig. 2) from mission viewpoints.
%
% First write the field:  python -m s2r.scene.field [--paint white|fluor_orange] [--out work/scenes/field_scene]
%
%   renderField()                                          % field_scene, all views, 256 spp (GPU)
%   renderField('Field', 'paint_base', 'Views', ["H_30ft" "ABC_30ft"])
%   renderField('Field', 'paint_base', 'ReuseExr', true)   % camera model only, from the saved radiance
%   renderField('Field', 'paint_base', 'OutTag', '_vis')   % with PBRT_EXE = the visible-only build
%
% The recipe is read with the 'Copy' exporter (spectral grass mix materials and alpha-masked paint go
% to pbrt verbatim). Absolute radiance from the field's white reference (s2r.whiteReferenceScale),
% then s2r.twinRender (distortion, defocus blur, OV9281 sensor) and the MJPEG stage.
% Output: work/renders/<Field><OutTag>/<view>/. Score: python -m s2r.eval.field work/renders/<Field>

arguments
    opts.Field (1,:) char = 'field_scene'     % scene folder under work/scenes
    opts.Views string = string.empty          % subset of the view names below; empty = all
    opts.Spp (1,1) double {mustBeInteger, mustBePositive} = 256
    opts.OutTag (1,:) char = ''               % suffix for the output folder
    opts.SkipDone (1,1) logical = false       % resume: skip views rendered after the scene was written
    opts.ReuseExr (1,1) logical = false       % no pbrt: rerun the camera model on <view>/radiance.exr
    opts.LinearDn (1,1) logical = false       % the pre-2026-12-07 linear output (no tone curve)
end
s2r.isetInit();
p = s2r.paths();
sceneDir = fullfile(p.scenes, opts.Field);
meta = jsondecode(fileread(fullfile(sceneDir, 'scene_meta.json')));
outRoot = fullfile(p.renders, [opts.Field opts.OutTag]);

ft = 0.3048;
xH = meta.waypoints_ft.H(1) * ft;
% Mission viewpoints: name, camera position [x y z] m, look-at point, image-up direction.
% x east, y north, origin = centre of B. "up" is the direction toward the image top.
V = {
    'H_30ft',        [xH 0 30*ft],       [xH 0 0],        [0 1 0]    % FM-1/3 hover over Home
    'H_20ft',        [xH 0 20*ft],       [xH 0 0],        [0 1 0]    % vertical descent onto H
    'H_10ft',        [xH 0 10*ft],       [xH 0 0],        [0 1 0]
    'H_05ft',        [xH 0 5*ft],        [xH 0 0],        [0 1 0]
    'ABC_30ft',      [0 0 30*ft],        [0 0 0],         [1 0 0]    % FM-2 drop altitude; long axis N-S
    'C_30ft',        [0 -10*ft 30*ft],   [0 -10*ft 0],    [1 0 0]    % centred on the smallest ring
    'D_approach_tilt20', [6 0 30*ft],    [6 - 30*ft*tand(20) 0 0], [-1 0 0]   % flying west, 20 deg nose-down
    'L_NEcorner_30ft', [200*ft 37.5*ft 30*ft], [200*ft 37.5*ft 0], [0 1 0]    % zone outline corner
    'S_overview_50ft', [275*ft 0 50*ft], [275*ft 0 0],    [0 1 0]    % higher view: H and S edges
    };
if ~isempty(opts.Views)
    V = V(ismember(V(:, 1), strtrim(opts.Views)), :);
end

setpref('ISETDocker', 'workDir', fullfile(piRootPath, 'local'));

% Lights from the computed sun position (s2r.scene.field: NOAA, venue, date/time); sky E = fraction x
% the sun's horizontal E. The white reference sets the absolute level.
el = meta.sun_elevation_deg; az = meta.sun_azimuth_deg;
sunDir = 100 * [cosd(el) * sind(az), cosd(el) * cosd(az), sind(el)];   % x east, y north
lights = s2r.sunSkyLights(sunDir, meta.sky_fraction * sind(el) / pi);
[radianceScale, Lw] = s2r.whiteReferenceScale(sceneDir, meta, lights);
fprintf('[field] sun el %.1f az %.1f deg, E %.0f lux; white ref %.4g cd/m2 -> scale %.4g\n', ...
    el, az, meta.illuminance_lux, Lw, radianceScale);

thisR = piRead(fullfile(sceneDir, [opts.Field '.pbrt']), 'exporter', 'Copy');
thisR.set('outputfile', fullfile(piRootPath, 'local', opts.Field, [opts.Field '.pbrt']));
thisR.lights = lights;
for i = 1:size(V, 1)
    [name, from, to, up] = V{i, :};
    thisR.set('from', from); thisR.set('to', to); thisR.set('up', up);
    outDir = fullfile(outRoot, name);
    vj = dir(fullfile(outDir, 'view.json')); sm = dir(fullfile(sceneDir, 'scene_meta.json'));
    if opts.SkipDone && ~isempty(vj) && vj.datenum > sm.datenum && isfile(fullfile(outDir, '3_mjpeg.png'))
        fprintf('[field] view %s: already rendered, skipping\n', name); continue
    end
    fprintf('\n[field] view %s: camera [%.1f %.1f %.2f] m\n', name, from);
    exrIn = '';
    if opts.ReuseExr, exrIn = fullfile(outDir, 'radiance.exr'); end
    T = s2r.twinRender(thisR, outDir, 'spp', opts.Spp, 'distance_m', norm(from - to), ...
        'meanLuminance', -1, 'radianceScale', radianceScale, 'exr', exrIn, 'toneCurve', ~opts.LinearDn);
    [~, ~, ext] = fileparts(T.exr);
    if isempty(exrIn)
        copyfile(T.exr, fullfile(outDir, ['radiance' ext]));  % kept for camera-model reruns (nirAblation)
    end
    s2r.writeJson(fullfile(outDir, 'view.json'), struct('name', name, 'from', from, 'to', to, 'up', up, ...
        'sigma_px', T.sigma_px, 'exposure_s', T.exposure_s, 'scene_mean_cd_m2', sceneGet(T.scene, 'mean luminance'), ...
        'radiance_scale', radianceScale, 'bands', numel(sceneGet(T.scene, 'wave')), 'spp', opts.Spp));
    s2r.mjpegStage(fullfile(outDir, '2_sensor_dn.png'));
end
fprintf('[field] wrote %s\n', outRoot);
end
