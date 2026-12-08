function payloadSweep(opts)
% payloadSweep - camera-setting tolerance of the ringed payload on grey ground: re-runs only the camera
% model on the saved payload render (work/renders/<Scene>/radiance.exr from renderPayload) for each of
% s2r.cameraVariants, then the MJPEG stage. No pbrt, no GPU.
%
%   payloadSweep()                                         % payload_scene
%   payloadSweep('Scene', 'payload_scene_norings')
%
% Output: work/renders/payload_sweep<suffix>/<variant>/. Score: python -m s2r.eval.payload <that folder>

arguments
    opts.Scene (1,:) char = 'payload_scene'
end
s2r.isetInit();
p = s2r.paths();
sceneName = opts.Scene;
thisR = piRead(fullfile(p.scenes, sceneName, [sceneName '.pbrt']), 'exporter', 'Copy');
thisR.set('outputfile', fullfile(piRootPath, 'local', sceneName, [sceneName '.pbrt']));
meta = jsondecode(fileread(fullfile(p.scenes, sceneName, 'scene_meta.json')));
exr = fullfile(p.renders, sceneName, 'radiance.exr');
V = s2r.cameraVariants();
outRoot = fullfile(p.renders, ['payload_sweep' strrep(sceneName, 'payload_scene', '')]);
for i = 1:size(V, 1)
    outDir = fullfile(outRoot, V{i, 1});
    rng(i);                                                 % the variant's row: same noise draw per variant
    T = s2r.twinRender(thisR, outDir, 'W', 1280, 'H', 800, 'distance_m', meta.height_m - s2r.payloadGeometry().top_z_m, ...
        'meanLuminance', 6000, 'exr', exr, V{i, 2}{:});
    s2r.writeJson(fullfile(outDir, 'variant.json'), struct('name', V{i, 1}, 'exposure_s', T.exposure_s, ...
        'opts', {V{i, 2}}));
    s2r.mjpegStage(fullfile(outDir, '2_sensor_dn.png'));
end
fprintf('[sweep] wrote %s\n', outRoot);
end
