% render_field.m - mock B0332 frames over the DBVF 2026-27 course (RFP v2 Fig. 2).
%
% Before running: python scene/write_field_scene.py [--paint white|fluor_orange] [--out field_scene]
% Run:  matlab -batch "setenv('FIELD','field_scene'); run('%USERPROFILE%\projects\dbvf_studies\sim2real\scene\render_field.m')"
% Settings come from the environment (ieInit clears workspace variables):
%   FIELD  scene folder under scene/ (default field_scene)
%   VIEWS  comma-separated subset of view names (default: all)
%   SPP    samples per pixel (default 256: GPU)
%
% ISET3d: piRead with the 'Copy' exporter (the world block - spectral grass mix materials,
% alpha-masked paint - is passed to PBRT verbatim), lights with piLightCreate, camera pose with
% the recipe's from/to/up, piWrite, then piEXR2ISET. The render step is piRenderLocalWin.
% Absolute radiance: a reflectance-1 plane under the same lights is rendered once; the scene is
% scaled so that plane would have luminance E/pi, E = clear-sky illuminance at the computed sun
% elevation (write_field_scene.py). Then twinRender: distortion, defocus blur, OV9281 sensor;
% scene/mjpeg_stage.py applies the camera's MJPEG tables.

ieInit;
here = fileparts(mfilename('fullpath'));
work = fullfile(here, '..', 'work');                 % generated scenes + renders (not versioned)
addpath(fullfile(here, '..', 'sensor'), fullfile(here, '..', 'matlab'));
FIELD = getenv('FIELD');
if isempty(FIELD), FIELD = 'field_scene'; end
VIEWS = getenv('VIEWS');
spp = str2double(getenv('SPP')); if isnan(spp), spp = 256; end
meta = jsondecode(fileread(fullfile(work, 'scenes', FIELD, 'scene_meta.json')));
outRoot = fullfile(work, 'renders', [FIELD getenv('OUTTAG')]);   % OUTTAG: e.g. '_vis' with PBRT_EXE=build\pbrt.exe
python = fullfile(here, '..', '.venv', 'Scripts', 'python.exe');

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
if ~isempty(VIEWS)
    V = V(ismember(V(:, 1), strtrim(split(VIEWS, ','))), :);
end

setpref('ISETDocker', 'workDir', fullfile(piRootPath, 'local'));

% Lights from the computed sun position (write_field_scene.py: NOAA, venue, date/time).
el = meta.sun_elevation_deg; az = meta.sun_azimuth_deg;
sunDir = 100 * [cosd(el) * sind(az), cosd(el) * cosd(az), sind(el)];   % x east, y north
% Sun and sky spectra 395-1005 nm (sunSkySpectra.m: solar shape with the 760/940 nm absorption
% bands; sky = sun x Rayleigh/aerosol falloff). The white reference sets the absolute level.
[sunSpd, skySpd] = sunSkySpectra();
lights = {piLightCreate('sun', 'type', 'distant', 'spd', sunSpd, 'specscale', 1, ...
              'cameracoordinate', false, 'from', sunDir, 'to', [0 0 0]), ...
          piLightCreate('sky', 'type', 'infinite', 'spd', skySpd, ...
              'specscale', meta.sky_fraction * sind(el) / pi)};        % sky E = fraction x sun's horizontal E

% ---- absolute scale from the white reference -------------------------------------------------
wref = fullfile(work, 'scenes', FIELD, meta.white_reference);       % relative to the scene folder
[~, refName] = fileparts(wref);
R = piRead(wref, 'exporter', 'Copy');
R.set('outputfile', fullfile(piRootPath, 'local', refName, [refName '.pbrt']));
R = addLights(R, lights);
piWrite(R); piLightWrite(R);
refScene = readRadianceEXR(piRenderLocalWin(R), R);
Lw = sceneGet(refScene, 'mean luminance');
radianceScale = (meta.illuminance_lux / pi) / Lw;
fprintf('[field] sun el %.1f az %.1f deg, E %.0f lux; white ref %.4g cd/m2 -> scale %.4g\n', ...
    el, az, meta.illuminance_lux, Lw, radianceScale);

% ---- the views --------------------------------------------------------------------------------
thisR = piRead(fullfile(work, 'scenes', FIELD, [FIELD '.pbrt']), 'exporter', 'Copy');
thisR.set('outputfile', fullfile(piRootPath, 'local', FIELD, [FIELD '.pbrt']));
thisR = addLights(thisR, lights);
for i = 1:size(V, 1)
    [name, from, to, up] = V{i, :};
    thisR.set('from', from); thisR.set('to', to); thisR.set('up', up);
    outDir = fullfile(outRoot, name);
    % SKIPDONE=1: resume an interrupted batch (skip views rendered after the scene was written)
    vj = dir(fullfile(outDir, 'view.json')); sm = dir(fullfile(work, 'scenes', FIELD, 'scene_meta.json'));
    if ~isempty(getenv('SKIPDONE')) && ~isempty(vj) && vj.datenum > sm.datenum && ...
            isfile(fullfile(outDir, '3_mjpeg.png'))
        fprintf('[field] view %s: already rendered, skipping\n', name); continue
    end
    fprintf('\n[field] view %s: camera [%.1f %.1f %.2f] m\n', name, from);
    exrIn = '';                                               % REUSE_EXR=1: camera model only, no pbrt
    if ~isempty(getenv('REUSE_EXR')), exrIn = fullfile(outDir, 'radiance.exr'); end
    T = twinRender(thisR, outDir, 'spp', spp, 'distance_m', norm(from - to), ...
        'meanLuminance', -1, 'radianceScale', radianceScale, 'exr', exrIn, ...
        'toneCurve', isempty(getenv('LINEAR_DN')));          % LINEAR_DN=1: pre-2026-12-07 linear output
    [~, ~, ext] = fileparts(T.exr);
    if isempty(exrIn)
        copyfile(T.exr, fullfile(outDir, ['radiance' ext])); % kept for camera-model reruns (nir_ablation.m)
    end
    view = struct('name', name, 'from', from, 'to', to, 'up', up, 'sigma_px', T.sigma_px, ...
        'exposure_s', T.exposure_s, 'scene_mean_cd_m2', sceneGet(T.scene, 'mean luminance'), ...
        'radiance_scale', radianceScale, 'bands', numel(sceneGet(T.scene, 'wave')), 'spp', spp);
    fid = fopen(fullfile(outDir, 'view.json'), 'w'); fprintf(fid, '%s', jsonencode(view)); fclose(fid);
    [st, msg] = system(sprintf('"%s" "%s" "%s"', python, fullfile(here, 'mjpeg_stage.py'), ...
        fullfile(outDir, '2_sensor_dn.png')));
    if st ~= 0, warning('mjpeg stage failed: %s', msg); end
end
fprintf('[field] wrote %s\n', outRoot);

function R = addLights(R, lights)
% ISET3d's 'Copy' path: piWrite Includes <name>_lights.pbrt after WorldBegin when thisR.lights is
% set, and piLightWrite writes that file (twinRender calls it after piWrite). The asset-tree route
% (thisR.set('light', ..., 'add')) needs a parsed scene.
R.lights = lights;
end
