% render_payload.m - render the payload scene with ISET3d (PBRT-v4: native Windows build, GPU or CPU), then run it
% through the OV9281 twin (ISETCam optics + sensor). Writes results to scene/renders/<scene>/.
%
% Before running: python -m s2r.scene.payload_ground [--height-m ...]  (writes payload_scene/)
% Run:  matlab -batch "run('%USERPROFILE%\projects\dbvf_studies\sim2real\scene\render_payload.m')"
%
% Lighting: sun (distant light) at 50 deg elevation plus a uniform sky (infinite light) giving ~18%
% of the horizontal irradiance; spectra 395-1005 nm from sunSkySpectra.m. The scene is then scaled
% so the mean luminance (400-700 nm) matches a sunny day on 20%-reflectance ground (~6000 cd/m^2).
% With build_nir/pbrt.exe the render has 61 bands (400-1000 nm): the B0332 has no IR-cut filter.

ieInit;                                  % clears variables, so it goes first
here = fileparts(mfilename('fullpath'));
work = fullfile(here, '..', 'work');                 % generated scenes + renders (not versioned)
sceneName = getenv('PAYLOAD_SCENE'); if isempty(sceneName), sceneName = 'payload_scene'; end   % e.g. payload_scene_norings
pbrtFile = fullfile(work, 'scenes', sceneName, [sceneName '.pbrt']);
outDir = fullfile(work, 'renders', sceneName);
if ~isfolder(outDir), mkdir(outDir); end
addpath(fullfile(here, '..', 'sensor'), fullfile(here, '..', 'matlab'));

% Renderer: piRenderLocalWin uses the native pbrt.exe (%USERPROFILE%\projects\pbrt-v4-cu129) when
% present - GPU at >= 80 spp, CPU below (PBRT_DEVICE overrides) - else Docker. The Docker prefs below
% are the iset3d/docs/setting-up-iset3d.md local-CPU setup (':test': ':latest' needs AVX-512).
% SPP env: default 32 (~8 s, CPU); SPP=256 for final quality (~29 s, GPU).
if ~exist('PREVIEW', 'var'), PREVIEW = getenv('PREVIEW'); end   % set PREVIEW=1 for a quick look
PREVIEW = ~isempty(PREVIEW) && ~isequal(PREVIEW, '0');
setpref('ISETDocker', 'device', 'cpu');
setpref('ISETDocker', 'deviceID', '');
setpref('ISETDocker', 'dockerImage', 'digitalprodev/pbrt-v4-cpu:test');
setpref('ISETDocker', 'remoteHost', '');
setpref('ISETDocker', 'remoteUser', '');
setpref('ISETDocker', 'renderContext', 'default');
setpref('ISETDocker', 'workDir', fullfile(piRootPath, 'local'));

thisR = piRead(pbrtFile, 'exporter', 'Copy');   % verbatim world block: planar ring texture + mix material
% ISET3d on Windows builds the output path as <iset3d>\local\<full input path>; set it explicitly.
thisR.set('outputfile', fullfile(piRootPath, 'local', sceneName, [sceneName '.pbrt']));
if PREVIEW
    W = 640; H = 400; spp = 16;
    outDir = fullfile(outDir, 'preview');
else
    W = 1280; H = 800;
    spp = str2double(getenv('SPP')); if isnan(spp), spp = 32; end
end

% lights
el = deg2rad(50); az = deg2rad(30);
sunDir = 100 * [cos(el)*cos(az), cos(el)*sin(az), sin(el)];
[sunSpd, skySpd] = sunSkySpectra();      % 395-1005 nm, same as render_field.m
sun = piLightCreate('sun', 'type', 'distant', 'spd', sunSpd, 'specscale', 1, ...
    'cameracoordinate', false, 'from', sunDir, 'to', [0 0 0]);
skyScale = 0.18 * sin(el) / pi;          % sky horizontal irradiance = 18% of the sun's
sky = piLightCreate('sky', 'type', 'infinite', 'spd', skySpd, 'specscale', skyScale);
thisR.lights = {sun, sky};      % Copy recipe: piWrite Includes the lights file (see render_field.m addLights)

% Render + twin (overscan, distortion, defocus blur at this height, OV9281 sensor): twinRender.m.
% The scene is scaled to ~6000 cd/m^2 mean (sunny day, 20% ground).
meta = jsondecode(fileread(fullfile(work, 'scenes', sceneName, 'scene_meta.json')));
T = twinRender(thisR, outDir, 'W', W, 'H', H, 'spp', spp, ...
    'distance_m', meta.height_m - 0.431, 'meanLuminance', 6000);   % blur at the payload top (431 mm)
save(fullfile(outDir, 'twin.mat'), '-struct', 'T', '-v7.3');
fprintf('wrote %s\n', outDir);
