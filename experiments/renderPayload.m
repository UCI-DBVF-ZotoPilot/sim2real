function T = renderPayload(opts)
% renderPayload - render the payload-on-grey-ground scene and run it through the B0332 twin.
%
% First write the scene:  python -m s2r.scene.payload_ground [--height-m 9.144 ...]
%
%   T = renderPayload();                                   % payload_scene, 1280x800, 32 spp
%   renderPayload('Spp', 256)                              % final quality (GPU at >= 80 spp)
%   renderPayload('Preview', true)                         % 640x400 at 16 spp, quick look
%
% Lighting: sun at 50 deg elevation plus a uniform sky giving ~18% of the horizontal irradiance,
% spectra 395-1005 nm; the scene is scaled to ~6000 cd/m^2 mean (sunny day, 20% ground). With the NIR
% pbrt build the render has 61 bands: the B0332 has no IR-cut filter. Output: work/renders/<Scene>/.

arguments
    opts.Scene (1,:) char = 'payload_scene'
    opts.Spp (1,1) double {mustBeInteger, mustBePositive} = 32
    opts.Preview (1,1) logical = false
end
s2r.isetInit();
p = s2r.paths();
sceneName = opts.Scene;
outDir = fullfile(p.renders, sceneName);
if ~isfolder(outDir), mkdir(outDir); end
% Docker fallback (when no native pbrt.exe is configured): ISET3d's local-CPU setup
% (iset3d/docs/setting-up-iset3d.md; ':test' because ':latest' needs AVX-512).
setpref('ISETDocker', 'device', 'cpu');
setpref('ISETDocker', 'deviceID', '');
setpref('ISETDocker', 'dockerImage', 'digitalprodev/pbrt-v4-cpu:test');
setpref('ISETDocker', 'remoteHost', '');
setpref('ISETDocker', 'remoteUser', '');
setpref('ISETDocker', 'renderContext', 'default');
setpref('ISETDocker', 'workDir', fullfile(piRootPath, 'local'));

thisR = piRead(fullfile(p.scenes, sceneName, [sceneName '.pbrt']), 'exporter', 'Copy');   % verbatim world block
% ISET3d on Windows builds the output path as <iset3d>\local\<full input path>; set it explicitly.
thisR.set('outputfile', fullfile(piRootPath, 'local', sceneName, [sceneName '.pbrt']));
if opts.Preview
    W = 640; H = 400; spp = 16;
    outDir = fullfile(outDir, 'preview');
else
    W = 1280; H = 800; spp = opts.Spp;
end
el = deg2rad(50); az = deg2rad(30);
sunDir = 100 * [cos(el)*cos(az), cos(el)*sin(az), sin(el)];
thisR.lights = s2r.sunSkyLights(sunDir, 0.18 * sin(el) / pi);   % sky = 18% of the sun's horizontal E
meta = jsondecode(fileread(fullfile(p.scenes, sceneName, 'scene_meta.json')));
T = s2r.twinRender(thisR, outDir, 'W', W, 'H', H, 'spp', spp, ...
    'distance_m', meta.height_m - s2r.payloadGeometry().top_z_m, 'meanLuminance', 6000);   % focus on the payload top
save(fullfile(outDir, 'twin.mat'), '-struct', 'T', '-v7.3');
fprintf('wrote %s\n', outDir);
end
