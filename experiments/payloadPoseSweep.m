function payloadPoseSweep(opts)
% payloadPoseSweep - the ringed payload on GREY ground from many poses (superseded by payloadGrassSweep;
% kept to reproduce the 2026-12-07 results). Camera straight down at 2-15 m, payload anywhere in the
% frame, random yaw. Each pose: s2r.scene.payload_ground -> pbrt -> s2r.twinRender -> MJPEG. One
% render at a time, resumable; create work/STOP_SWEEP to stop between renders.
%
%   payloadPoseSweep()                                     % 42 poses, 128 spp
%   payloadPoseSweep('Poses', [1 2], 'Spp', 64)            % a small first test
%
% Score: python -m s2r.eval.payload work/renders/payload_pose --scene payload_pose

arguments
    opts.Spp (1,1) double {mustBeInteger, mustBePositive} = 128
    opts.Poses double = []                    % rows of the pose list; [] = all
end
s2r.isetInit();
p = s2r.paths();
python = s2r.config().python;
sceneName = 'payload_pose';
cal = jsondecode(fileread(p.intrinsics));
fx = cal.camera_matrix(1, 1);
W = 1280; H = 800;
heights = [2 3 5 7 9.144 12 15];
uv = [0 0; 0.5 0; 0 -0.5; 0.8 0.75; -0.75 0.6; 0.45 -0.85];   % payload position, fraction of the usable half-frame
rng(7);
P = [];
for h = heights
    for k = 1:size(uv, 1)
        P(end + 1, :) = [h uv(k, :) 360 * rand]; %#ok<AGROW>
    end
end
idx = opts.Poses; if isempty(idx), idx = 1:size(P, 1); end
g = s2r.payloadGeometry();
el = deg2rad(50); az = deg2rad(30);                          % same lights as renderPayload
sunDir = 100 * [cos(el) * cos(az), cos(el) * sin(az), sin(el)];
lights = s2r.sunSkyLights(sunDir, 0.18 * sin(el) / pi);
for i = idx
    if isfile(p.stopFile)
        fprintf('[sweep] STOP_SWEEP found, stopping before pose %d\n', i); break
    end
    h = P(i, 1); u = P(i, 2); v = P(i, 3); yaw = P(i, 4);
    name = sprintf('h%05.2f_u%+.2f_v%+.2f', h, u, v);
    outDir = fullfile(p.renders, sceneName, name);
    if isfile(fullfile(outDir, '3_mjpeg.png')), fprintf('[pose] %s done, skipping\n', name); continue; end
    zRing = g.ring_z_m;
    rpx = 0.23 * fx / (h - zRing);                            % bottom-plate radius in px (upper bound)
    px = u * (W / 2 - rpx - 10); py = v * (H / 2 - rpx - 10);
    off = [px py] * (h - zRing) / fx;
    [st, msg] = system(sprintf('"%s" -m s2r.scene.payload_ground --height-m %.4f --offset-m %.5f %.5f --yaw-deg %.2f --spp %d --out "%s"', ...
        python, h, off(1), off(2), yaw, opts.Spp, fullfile(p.scenes, sceneName)));
    if st ~= 0, error('s2r.scene.payload_ground failed: %s', msg); end
    thisR = piRead(fullfile(p.scenes, sceneName, [sceneName '.pbrt']), 'exporter', 'Copy');
    thisR.set('outputfile', fullfile(piRootPath, 'local', sceneName, [sceneName '.pbrt']));
    thisR.lights = lights;
    fprintf('\n[pose] %d/%d %s: height %.2f m, offset [%.2f %.2f] m (%.1f deg off nadir), yaw %.0f\n', ...
        i, size(P, 1), name, h, off, atand(norm(off) / (h - zRing)), yaw);
    T = s2r.twinRender(thisR, outDir, 'W', W, 'H', H, 'spp', opts.Spp, 'distance_m', h - g.top_z_m, 'meanLuminance', 6000);
    s2r.writeJson(fullfile(outDir, 'pose.json'), struct('height_m', h, 'offset_m', off, 'yaw_deg', yaw, ...
        'u', u, 'v', v, 'off_nadir_deg', atand(norm(off) / (h - zRing)), 'exposure_s', T.exposure_s, 'spp', opts.Spp));
    s2r.mjpegStage(fullfile(outDir, '2_sensor_dn.png'));
end
fprintf('[pose] wrote %s\n', fullfile(p.renders, sceneName));
end
