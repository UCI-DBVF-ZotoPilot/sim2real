function payloadIdExtremes(opts)
% payloadIdExtremes - camera-setting extremes on the ID-coded payload over grass. Camera model only:
% re-runs s2r.twinRender on saved renders (radiance.exr + pose.json from payloadGrassSweep) for each
% of s2r.cameraVariants. No pbrt, no GPU.
%
%   payloadIdExtremes()                                    % every work/renders/payload_idx_A*/h*/ render
%   payloadIdExtremes('Source', 'payload_idx_A9/h10*', 'Variants', ["base" "ae_240"])
%
% Output: work/renders/<Out>/<design>_<pose>_<variant>/.
% Score:  python -m s2r.eval.payload work/renders/<Out> --scene payload_grass
%         python -m s2r.eval.decode_id work/renders/<Out>

arguments
    opts.Source (1,:) char = 'payload_idx_A*/h*'   % render folders under work/renders (wildcards)
    opts.Variants string = string.empty            % subset of s2r.cameraVariants names; empty = all
    opts.Out (1,:) char = 'payload_idx_extremes'
end
s2r.isetInit();
p = s2r.paths();
sceneName = 'payload_grass';
g = s2r.payloadGeometry();
zRing = g.ring_z_m + g.lift_on_grass_m;
V = s2r.cameraVariants();
D = dir(fullfile(p.renders, opts.Source, 'radiance.exr'));
thisR = piRead(fullfile(p.scenes, sceneName, [sceneName '.pbrt']), 'exporter', 'Copy');
thisR.set('outputfile', fullfile(piRootPath, 'local', sceneName, [sceneName '.pbrt']));
for j = 1:numel(D)
    [~, design] = fileparts(fileparts(D(j).folder)); [~, pose] = fileparts(D(j).folder);
    P = jsondecode(fileread(fullfile(D(j).folder, 'pose.json')));
    cam = P.camera_m(:)';
    thisR.set('from', cam); thisR.set('to', [cam(1:2) 0]); thisR.set('up', [0 1 0]);
    for i = 1:size(V, 1)
        if ~isempty(opts.Variants) && ~ismember(V{i, 1}, opts.Variants), continue; end
        if isfile(p.stopFile), fprintf('[extremes] STOP_SWEEP found\n'); return; end
        outDir = fullfile(p.renders, opts.Out, sprintf('%s_%s_%s', strrep(design, 'payload_idx_', ''), pose, V{i, 1}));
        if isfile(fullfile(outDir, '3_mjpeg.png')), continue; end
        rng(i);                                             % the variant's row: same noise draw per variant
        T = s2r.twinRender(thisR, outDir, 'W', 1280, 'H', 800, 'distance_m', P.height_m - zRing, ...
            'meanLuminance', -1, 'radianceScale', P.radiance_scale, 'exr', fullfile(D(j).folder, 'radiance.exr'), ...
            V{i, 2}{:});
        P2 = P; P2.variant = V{i, 1}; P2.exposure_s = T.exposure_s;
        s2r.writeJson(fullfile(outDir, 'pose.json'), P2);
        s2r.mjpegStage(fullfile(outDir, '2_sensor_dn.png'));
    end
end
fprintf('[extremes] wrote %s\n', fullfile(p.renders, opts.Out));
end
