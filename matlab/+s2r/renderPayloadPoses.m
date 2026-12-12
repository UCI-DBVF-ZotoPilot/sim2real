function renderPayloadPoses(trajectoryCsv, outDir, opts)
% s2r.renderPayloadPoses - render the payload on the course grass from a list of camera poses.
%
% The engine side of sequence studies (e.g. frame-following tests in ../tracking_tests): the payload
% stays put at opts.At with a fixed yaw; the CAMERA follows the trajectory, looking straight down
% with an optional heading. Same scene, lighting and camera model as payloadGrassSweep; one render at
% a time through s2r.renderLocal's safety gates; resumable (finished frames are skipped); create
% work/STOP_SWEEP to stop between frames.
%
%   s2r.renderPayloadPoses('descent.csv', 'C:\...\tracking_tests\frame_following\renders\descent_A7', ...
%       'Rings', '0.055:0.075,0.095:0.125,0.130:0.148@k7', 'Floor', '0.010:0.025')
%
% trajectoryCsv columns (header row required):
%   frame      integer frame index (folder fNNNN)
%   t_s        time stamp, seconds (recorded only)
%   cam_dx_m   camera position minus payload position, world x (m)
%   cam_dy_m   camera position minus payload position, world y (m)
%   height_m   camera height above the soil (m)
%   cam_yaw_deg camera heading: image "up" direction, degrees from world +y towards +x
%
% Per frame, outDir/fNNNN/ gets 1_scene_radiance.png, 2_sensor_dn.png, 3_mjpeg.png and pose.json
% (everything needed to project the truth: camera from/to/up, payload position, lift, ring height).
% The 61-band radiance EXR is not kept (opts.KeepExr) to save ~150 MB per frame.

arguments
    trajectoryCsv (1,:) char
    outDir (1,:) char
    opts.Spp (1,1) double {mustBeInteger, mustBePositive} = 128
    opts.Rings (1,:) char = '0.055:0.075,0.095:0.125'   % s2r.scene.payload_field --rings
    opts.Floor (1,:) char = 'none'                      % --floor
    opts.PayloadYaw (1,1) double = 27.47                % degrees, fixed for the whole sequence
    opts.At (1,2) double = [30.48 0]                    % payload position on the field (open grass)
    opts.Sun double = []                                % [elevation azimuth lux] override
    opts.KeepExr (1,1) logical = false
    opts.Mono (1,1) logical = true                      % s2r.twinRender 'mono': camera stage 8.4 -> 1.5 s
end
s2r.isetInit();
p = s2r.paths();
python = s2r.config().python;
sceneName = 'payload_grass';
g = s2r.payloadGeometry();
at = opts.At; lift = g.lift_on_grass_m; zRing = g.ring_z_m + lift;
W = 1280; H = 800;
T = readtable(trajectoryCsv);
need = {'frame', 't_s', 'cam_dx_m', 'cam_dy_m', 'height_m', 'cam_yaw_deg'};
missing = setdiff(need, T.Properties.VariableNames);
if ~isempty(missing), error('s2r.renderPayloadPoses: trajectory lacks columns: %s', strjoin(missing, ', ')); end
setpref('ISETDocker', 'workDir', fullfile(piRootPath, 'local'));

% one scene for the whole sequence: the payload does not move
[st, msg] = system(sprintf('"%s" -m s2r.scene.payload_field --yaw-deg %.2f --lift-m %.3f --at %.4f %.4f --rings %s --floor %s', ...
    python, opts.PayloadYaw, lift, at, opts.Rings, opts.Floor));
if st ~= 0, error('s2r.scene.payload_field failed: %s', msg); end
sceneDir = fullfile(p.scenes, sceneName);
meta = jsondecode(fileread(fullfile(sceneDir, 'scene_meta.json')));
el = meta.sun_elevation_deg; az = meta.sun_azimuth_deg;
if ~isempty(opts.Sun), el = opts.Sun(1); az = opts.Sun(2); meta.illuminance_lux = opts.Sun(3); end
sunDir = 100 * [cosd(el) * sind(az), cosd(el) * cosd(az), sind(el)];
lights = s2r.sunSkyLights(sunDir, meta.sky_fraction * sind(el) / pi);
radianceScale = s2r.whiteReferenceScale(sceneDir, meta, lights);
if ~isfolder(outDir), mkdir(outDir); end
copyfile(trajectoryCsv, fullfile(outDir, 'trajectory.csv'));
% frames differ only in the camera: let s2r.renderLocal reuse the first frame's passed lint
oldLintCache = getenv('S2R_LINT_CACHE');
setenv('S2R_LINT_CACHE', '1');
restoreLint = onCleanup(@() setenv('S2R_LINT_CACHE', oldLintCache));

for i = 1:height(T)
    if isfile(p.stopFile)
        fprintf('[sequence] STOP_SWEEP found, stopping before frame %d\n', T.frame(i)); break
    end
    name = sprintf('f%04d', T.frame(i));
    fDir = fullfile(outDir, name);
    if isfile(fullfile(fDir, '3_mjpeg.png')), fprintf('[sequence] %s done, skipping\n', name); continue; end
    h = T.height_m(i); yaw = T.cam_yaw_deg(i);
    cam = [at + [T.cam_dx_m(i) T.cam_dy_m(i)], h];
    up = [sind(yaw) cosd(yaw) 0];
    thisR = piRead(fullfile(sceneDir, [sceneName '.pbrt']), 'exporter', 'Copy');
    thisR.set('outputfile', fullfile(piRootPath, 'local', sceneName, [sceneName '.pbrt']));
    thisR.lights = lights;
    thisR.set('from', cam); thisR.set('to', [cam(1:2) 0]); thisR.set('up', up);
    fprintf('\n[sequence] %d/%d %s: t %.2f s, height %.2f m, camera - payload [%.2f %.2f] m, heading %.0f deg\n', ...
        i, height(T), name, T.t_s(i), h, cam(1:2) - at, yaw);
    R = s2r.twinRender(thisR, fDir, 'W', W, 'H', H, 'spp', opts.Spp, 'distance_m', h - zRing, ...
        'meanLuminance', -1, 'radianceScale', radianceScale, 'mono', opts.Mono);
    s2r.writeJson(fullfile(fDir, 'pose.json'), struct('frame', T.frame(i), 't_s', T.t_s(i), ...
        'camera_from_m', cam, 'camera_to_m', [cam(1:2) 0], 'camera_up', up, 'cam_yaw_deg', yaw, ...
        'height_m', h, 'payload_at_m', at, 'payload_yaw_deg', opts.PayloadYaw, 'lift_m', lift, ...
        'ring_z_m', g.ring_z_m, 'rings', opts.Rings, 'floor', opts.Floor, 'spp', opts.Spp, ...
        'exposure_s', R.exposure_s, 'radiance_scale', radianceScale, 'mono_camera_stage', opts.Mono));
    if opts.KeepExr, copyfile(R.exr, fullfile(fDir, 'radiance.exr')); end
    s2r.mjpegStage(fullfile(fDir, '2_sensor_dn.png'));
end
fprintf('[sequence] wrote %s\n', outDir);
end
