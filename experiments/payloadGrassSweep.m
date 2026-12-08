function payloadGrassSweep(opts)
% payloadGrassSweep - the payload on the painted field's grass, camera straight down at 2-10 m.
%
% Field paint_base (2027-04-07 11:00 EDT, sun el 46.6 az 130.4, 86 klx). The payload stays at
% (30.48, 0) m (open grass, no field paint in view); the CAMERA moves so the payload lands at each
% image position; payload yaw random. Absolute scale from the field's white reference. One render
% at a time, resumable (finished poses are skipped); create work/STOP_SWEEP to stop between renders.
%
%   payloadGrassSweep()                                         % 66 poses (6 heights x 11), 128 spp
%   payloadGrassSweep('Poses', [1 12], 'Spp', 64)               % a subset (rows of the pose list)
%   payloadGrassSweep('Rings', '0.055:0.075,0.095:0.125,0.130:0.148@k9', ...
%       'Floor', '0.010:0.025', 'Out', 'payload_id_A9')          % ID-coded payload (layout A, k = 9)
%   payloadGrassSweep('Sun', [73.81 174.4 121850], 'Drone', true, 'ShadowPoses', true, ...
%       'Out', 'payload_shadow_A9')                              % drone shadow, midsummer noon
%
% Score:  python -m s2r.eval.payload work/renders/<Out> --scene payload_grass
%         python -m s2r.eval.decode_id work/renders/<Out>

arguments
    opts.Spp (1,1) double {mustBeInteger, mustBePositive} = 128
    opts.Poses double = []                    % rows of the pose list; [] = all
    opts.Rings (1,:) char = '0.055:0.075,0.095:0.125'   % s2r.scene.payload_field --rings (r0:r1[@kN], m)
    opts.Floor (1,:) char = 'none'            % --floor: rings on the hole floor
    opts.Out (1,:) char = 'payload_grass'     % work/renders/<Out>
    opts.Sun double = []                      % [elevation azimuth lux] override, e.g. midsummer noon
    opts.Drone (1,1) logical = false          % drone silhouette above the camera (casts its shadow)
    opts.ShadowPoses (1,1) logical = false    % per height: drone over the payload + shadow on the payload
end
s2r.isetInit();
p = s2r.paths();
python = s2r.config().python;
sceneName = 'payload_grass';
g = s2r.payloadGeometry();
at = [30.48 0]; lift = g.lift_on_grass_m; zRing = g.ring_z_m + lift;
cal = jsondecode(fileread(p.intrinsics));
fx = cal.camera_matrix(1, 1);
W = 1280; H = 800;
% order (user 2026-12-07): 30 ft first, then higher, then work down; capped at 10 m
heights = [10 9.144 7 5 3 2];
uv = [0 0; 0.5 0; 0 -0.5; 0.8 0.75; -0.75 0.6; 0.45 -0.85; ...
      0.97 0.95; -0.97 -0.95; 0.97 0; 0 0.97; -0.97 0.95];  % last 5: severe, payload at the frame edge/corner
rng(7);
P = [];
for h = heights
    for k = 1:size(uv, 1)
        P(end + 1, :) = [h uv(k, :) 360 * rand]; %#ok<AGROW>
    end
end
setpref('ISETDocker', 'workDir', fullfile(piRootPath, 'local'));

system(sprintf('"%s" -m s2r.scene.payload_field --yaw-deg 0', python));
sceneDir = fullfile(p.scenes, sceneName);
meta = jsondecode(fileread(fullfile(sceneDir, 'scene_meta.json')));
el = meta.sun_elevation_deg; az = meta.sun_azimuth_deg;
if ~isempty(opts.Sun)       % e.g. 2027-06-21 13:00 EDT at the site: [73.81 174.4 121850] (s2r.scene.field model)
    el = opts.Sun(1); az = opts.Sun(2); meta.illuminance_lux = opts.Sun(3);
end
if opts.ShadowPoses
    P = [];
    for h = [10 7 5 3 2]
        P(end + 1, :) = [h 0 0 0]; P(end + 1, :) = [h NaN NaN 0]; %#ok<AGROW>
    end
end
idx = opts.Poses; if isempty(idx), idx = 1:size(P, 1); end
sunDir = 100 * [cosd(el) * sind(az), cosd(el) * cosd(az), sind(el)];
lights = s2r.sunSkyLights(sunDir, meta.sky_fraction * sind(el) / pi);
radianceScale = s2r.whiteReferenceScale(sceneDir, meta, lights);

for i = idx
    if isfile(p.stopFile)
        fprintf('[sweep] STOP_SWEEP found, stopping before pose %d\n', i); break
    end
    h = P(i, 1); u = P(i, 2); v = P(i, 3); yaw = P(i, 4);
    if isnan(u)                                             % shadow pose: payload where the drone's shadow lands
        off = -(h + 0.03 - zRing) / tand(el) * [sind(az) cosd(az)];
        name = sprintf('h%05.2f_shadow_on_payload', h);
    else
        name = sprintf('h%05.2f_u%+.2f_v%+.2f', h, u, v);
        rpx = 0.23 * fx / (h - zRing);
        px = u * (W / 2 - rpx - 10); py = v * (H / 2 - rpx - 10);
        off = [px py] * (h - zRing) / fx;                    % payload relative to the camera, metres
    end
    outDir = fullfile(p.renders, opts.Out, name);
    if isfile(fullfile(outDir, '3_mjpeg.png')), fprintf('[grass] %s done, skipping\n', name); continue; end
    droneArg = '';
    if opts.Drone, droneArg = sprintf(' --drone %.4f %.4f %.4f', at - off, h); end
    [st, msg] = system(sprintf('"%s" -m s2r.scene.payload_field --yaw-deg %.2f --lift-m %.3f --at %.4f %.4f --rings %s --floor %s%s', ...
        python, yaw, lift, at, opts.Rings, opts.Floor, droneArg));
    if st ~= 0, error('s2r.scene.payload_field failed: %s', msg); end
    thisR = piRead(fullfile(sceneDir, [sceneName '.pbrt']), 'exporter', 'Copy');
    thisR.set('outputfile', fullfile(piRootPath, 'local', sceneName, [sceneName '.pbrt']));
    thisR.lights = lights;
    cam = [at - off, h];
    thisR.set('from', cam); thisR.set('to', [cam(1:2) 0]); thisR.set('up', [0 1 0]);
    fprintf('\n[grass] %d/%d %s: height %.2f m, payload offset [%.2f %.2f] m (%.1f deg off nadir), yaw %.0f\n', ...
        i, size(P, 1), name, h, off, atand(norm(off) / (h - zRing)), yaw);
    T = s2r.twinRender(thisR, outDir, 'W', W, 'H', H, 'spp', opts.Spp, 'distance_m', h - zRing, ...
        'meanLuminance', -1, 'radianceScale', radianceScale);
    s2r.writeJson(fullfile(outDir, 'pose.json'), struct('height_m', h, 'offset_m', off, 'yaw_deg', yaw, ...
        'u', u, 'v', v, 'lift_m', lift, 'camera_m', cam, 'off_nadir_deg', atand(norm(off) / (h - zRing)), ...
        'exposure_s', T.exposure_s, 'spp', opts.Spp, 'radiance_scale', radianceScale, 'rings', opts.Rings, ...
        'floor', opts.Floor));
    copyfile(T.exr, fullfile(outDir, 'radiance.exr'));     % for camera-only re-runs (payloadIdExtremes)
    s2r.mjpegStage(fullfile(outDir, '2_sensor_dn.png'));
end
fprintf('[grass] wrote %s\n', fullfile(p.renders, opts.Out));
end
