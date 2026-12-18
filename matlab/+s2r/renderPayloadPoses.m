function renderPayloadPoses(trajectoryCsv, outDir, opts)
% s2r.renderPayloadPoses - render the payload on the course grass from a list of camera poses.
%
% The engine side of sequence studies (e.g. frame-following tests in ../tracking_tests): the payload
% stays put at opts.At with a fixed yaw; the CAMERA follows the trajectory, looking straight down
% with an optional heading, or tilted by an optional roll and pitch. Same scene, lighting and camera
% model as payloadGrassSweep; one render at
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
% optional columns (missing = 0, so older CSVs give exactly the old nadir poses):
%   cam_pitch_deg camera pitch, + = nose up (the camera turns towards image-up / forward)
%   cam_roll_deg  camera roll, + = right side down (the camera turns towards image-left)
%
% Attitude convention (shared with tracking_tests/frame_following/flight_noise.camera_look):
% world x east, y north, z up; aerospace Z-Y-X order: heading psi (from +y towards +x), then pitch
% theta about the drone's right axis, then roll phi about its forward axis. With forward f0 =
% [sin psi, cos psi, 0], right r0 = [cos psi, -sin psi, 0], down d0 = [0 0 -1]:
%   up (= drone forward, image up) = f0 cos(theta) - d0 sin(theta)
%   d  (= optical axis, drone down) = f0 sin(theta) cos(phi) - r0 sin(phi) + d0 cos(theta) cos(phi)
%   to = from + h d   (h = camera height: the point below the camera at zero tilt, as before)
% The camera frame is then s2r.eval.field.camera_pose's: OpenCV x right, y down, z forward (along d).
% At roll = pitch = 0 this is the old LookAt bit for bit (to = [x y 0], up = [sin psi, cos psi, 0]).
%
% Per frame, outDir/fNNNN/ gets 1_scene_radiance.png, 2_sensor_dn.png, 3_mjpeg.png and pose.json
% (everything needed to project the truth: camera from/to/up, payload position, lift, ring height,
% and the attitude cam_roll_deg / cam_pitch_deg). The 61-band radiance EXR is not kept (opts.KeepExr)
% to save ~150 MB per frame.
%
% opts.Sun = [elevation azimuth lux] relights the scene (s2r.scene.sun_schedule gives them per local time).
% opts.Drone = a folder from `python -m s2r.scene.drone frames <csv> <folder>`: each frame's airframe include is
% copied over the scene's drone_pose.pbrt before that frame renders, so the drone's shadow moves with the camera
% (opts.DroneModel: the model JSON for a CAD airframe; '' = assets/drone/placeholder.json).
% opts.DryRun = true writes only outDir/trajectory.csv and each frame's pose.json (exposure and
% radiance scale null, "dry_run": true): no scene is written, nothing is rendered, ISET is not started.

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
    opts.KeyEvery (1,1) double {mustBeInteger, mustBeNonnegative} = 0   % 0: render every frame
    opts.KeyPad (1,1) double {mustBeInteger, mustBeNonnegative} = 64    % keyframe overscan, px per side
    opts.RefRuns (1,1) double {mustBeInteger, mustBeNonnegative} = 0    % also render warped frames (test)
    opts.KeySS (1,1) double {mustBeInteger, mustBePositive} = 1        % keyframes at KeySS x resolution
    opts.DryRun (1,1) logical = false                   % pose.json only: no scene, no render
    opts.Drone (1,:) char = ''                          % folder of per-frame airframe includes (s2r.scene.drone frames)
    opts.DroneModel (1,:) char = ''                     % s2r.scene.drone model JSON ('' = placeholder)
    opts.SceneName (1,:) char = 'payload_grass'         % concurrent workers: one scene folder each (run_sweep -Workers)
end
% Keyframes (opts.KeyEvery = N > 0, docs/speedup-plan.md step 5): frames 1, 1+N, 1+2N, ... and the last
% are rendered with opts.KeyPad more overscan and save key.mat (mono signal, depth, LookAt); every other
% frame is s2r.reprojectMono from its two bracketing keyframes (weighted by time) and then runs the
% camera stage only. opts.RefRuns = R also renders each warped frame R times in full into
% <outDir>/ref<r>/fNNNN (pbrt --seed r), to measure the warp against the render's own noise.
if ~isempty(opts.Drone) && opts.KeyEvery > 0      % a moving shadow breaks the keyframe warp
    error('s2r.renderPayloadPoses: Drone needs KeyEvery = 0 (every frame rendered)');
end
if ~opts.DryRun, s2r.isetInit(); end
p = s2r.paths();
sceneName = opts.SceneName;
g = s2r.payloadGeometry();
at = opts.At; lift = g.lift_on_grass_m; zRing = g.ring_z_m + lift;
W = 1280; H = 800;
T = readtable(trajectoryCsv);
need = {'frame', 't_s', 'cam_dx_m', 'cam_dy_m', 'height_m', 'cam_yaw_deg'};
missing = setdiff(need, T.Properties.VariableNames);
if ~isempty(missing), error('s2r.renderPayloadPoses: trajectory lacks columns: %s', strjoin(missing, ', ')); end
for c = {'cam_roll_deg', 'cam_pitch_deg'}                % optional attitude: 0 = the old nadir camera
    if ~ismember(c{1}, T.Properties.VariableNames), T.(c{1}) = zeros(height(T), 1); end
end
if ~isfolder(outDir), mkdir(outDir); end
if opts.DryRun
    copyfile(trajectoryCsv, fullfile(outDir, 'trajectory.csv'));
    for i = 1:height(T)
        fDir = fullfile(outDir, sprintf('f%04d', T.frame(i)));
        if ~isfolder(fDir), mkdir(fDir); end
        [cam, up, to] = cameraPose(T, i, at);
        writePose(fDir, T, i, cam, up, to, at, lift, g, opts, NaN, NaN, struct('keyframe', true, 'dry_run', true));
    end
    fprintf('[sequence] DryRun: wrote %d pose.json files to %s (nothing rendered)\n', height(T), outDir);
    return
end
python = s2r.config().python;
% only when it differs: concurrent workers would otherwise all rewrite the prefs file at start
if ~isequal(getpref('ISETDocker', 'workDir', ''), fullfile(piRootPath, 'local'))
    setpref('ISETDocker', 'workDir', fullfile(piRootPath, 'local'));
end

% one scene for the whole sequence: the payload does not move
outArg = ''; if ~strcmp(sceneName, 'payload_grass'), outArg = sprintf(' --out %s', sceneName); end
droneArgs = '';
if ~isempty(opts.Drone)                                 % the airframe moves with the camera: an include per frame
    droneArgs = ' --drone-dynamic';
    if ~isempty(opts.DroneModel), droneArgs = sprintf('%s --drone-model "%s"', droneArgs, opts.DroneModel); end
end
[st, msg] = system(sprintf('"%s" -m s2r.scene.payload_field --yaw-deg %.2f --lift-m %.3f --at %.4f %.4f --rings %s --floor %s%s%s', ...
    python, opts.PayloadYaw, lift, at, opts.Rings, opts.Floor, droneArgs, outArg));
if st ~= 0, error('s2r.scene.payload_field failed: %s', msg); end
sceneDir = fullfile(p.scenes, sceneName);
meta = jsondecode(fileread(fullfile(sceneDir, 'scene_meta.json')));
el = meta.sun_elevation_deg; az = meta.sun_azimuth_deg;
if ~isempty(opts.Sun), el = opts.Sun(1); az = opts.Sun(2); meta.illuminance_lux = opts.Sun(3); end
meta0lux = meta.illuminance_lux;                        % (meta is reused per frame below)
sunDir = 100 * [cosd(el) * sind(az), cosd(el) * cosd(az), sind(el)];
lights = s2r.sunSkyLights(sunDir, meta.sky_fraction * sind(el) / pi);
wrefOut = ''; if ~strcmp(sceneName, 'payload_grass'), wrefOut = [sceneName '_whiteref']; end
radianceScale = s2r.whiteReferenceScale(sceneDir, meta, lights, wrefOut);
copyfile(trajectoryCsv, fullfile(outDir, 'trajectory.csv'));
% frames differ only in the camera: let s2r.renderLocal reuse the first frame's passed lint
oldLintCache = getenv('S2R_LINT_CACHE');
setenv('S2R_LINT_CACHE', '1');
restoreLint = onCleanup(@() setenv('S2R_LINT_CACHE', oldLintCache));

n = height(T);
isKey = true(n, 1);
if opts.KeyEvery > 0
    if ~opts.Mono, error('s2r.renderPayloadPoses: KeyEvery needs Mono'); end
    isKey = mod((0:n - 1)', opts.KeyEvery) == 0; isKey(n) = true;
end
keyIdx = find(isKey);
base = {'W', W, 'H', H, 'spp', opts.Spp, 'meanLuminance', -1, 'radianceScale', radianceScale, 'mono', opts.Mono};

% pass 1: keyframes (every frame when KeyEvery = 0); pass 2: frames between keyframes, then references
order = [keyIdx; find(~isKey)];
for i = order(:)'
    if isfile(p.stopFile)
        fprintf('[sequence] STOP_SWEEP found, stopping before frame %d\n', T.frame(i)); break
    end
    name = sprintf('f%04d', T.frame(i));
    fDir = fullfile(outDir, name);
    [cam, up, to, d] = cameraPose(T, i, at); h = cam(3);
    dist = (h - zRing) / -d(3);                         % along the optical axis to the ring plane (h - zRing at nadir)
    meta = struct('keyframe', isKey(i));
    if ~isfile(fullfile(fDir, '3_mjpeg.png'))
        fprintf('\n[sequence] %d/%d %s%s: t %.3f s, height %.2f m, camera - payload [%.2f %.2f] m, heading %.0f deg, roll %.1f, pitch %.1f deg\n', ...
            find(order == i), n, name, repmat(' (keyframe)', 1, isKey(i) && opts.KeyEvery > 0), T.t_s(i), h, ...
            cam(1:2) - at, T.cam_yaw_deg(i), T.cam_roll_deg(i), T.cam_pitch_deg(i));
        if ~isempty(opts.Drone)                         % this frame's airframe (s2r.scene.drone frames)
            dFile = fullfile(opts.Drone, sprintf('drone_f%04d.pbrt', T.frame(i)));
            if ~isfile(dFile), error('s2r.renderPayloadPoses: no drone include %s', dFile); end
            copyfile(dFile, fullfile(sceneDir, 'drone_pose.pbrt'));
        end
        thisR = sequenceRecipe(sceneDir, sceneName, lights, cam, up, to);
        if isKey(i) && opts.KeyEvery > 0
            R = s2r.twinRender(thisR, fDir, base{:}, 'distance_m', dist, 'extraPad', opts.KeyPad, ...
                'saveKey', fullfile(fDir, 'key.mat'), 'keySS', opts.KeySS);
        elseif isKey(i)
            R = s2r.twinRender(thisR, fDir, base{:}, 'distance_m', dist);
        else
            a = keyIdx(find(keyIdx < i, 1, 'last')); b = keyIdx(find(keyIdx > i, 1));
            tw = tic;
            K = [loadKey(outDir, T.frame(a)), loadKey(outDir, T.frame(b))];
            u = (T.t_s(i) - T.t_s(a)) / (T.t_s(b) - T.t_s(a));
            K(1).w = 1 - u; K(2).w = u;
            pad = round([W H] / 40);
            tg = struct('from', cam, 'to', to, 'up', up, 'f', K(1).f, 'size', [H W] + 2 * pad([2 1]));
            tg.f = tg.f / K(1).ss;                       % key f is at the key's resolution
            [S, info] = s2r.reprojectMono(K, tg, 'ss', K(1).ss);
            tWarp = toc(tw);
            fprintf('[warp] f%04d + f%04d (u %.2f): %.1f s; both %.4f, one %.4f (disagree %.4f), filled %.4f\n', ...
                T.frame(a), T.frame(b), u, tWarp, info.both, info.one, info.disagree, info.filled);
            R = s2r.twinRender(thisR, fDir, base{:}, 'distance_m', dist, ...
                'monoIn', struct('S', S, 'bandW', K(1).bandW, 'wave', K(1).wave));
            meta = struct('keyframe', false, 'warped_from', T.frame([a b]), 'warp_u', u, 'warp', info, 'warp_s', tWarp);
        end
        meta.optics_image_scale = R.optics_image_scale;      % 1: geometry-neutral optics (absent = before 2026-12-14)
        if ~isempty(opts.Sun), meta.sun_elevation_azimuth_lux = [el az meta0lux]; end
        if ~isempty(opts.Drone), meta.drone_include = dFile; end
        writePose(fDir, T, i, cam, up, to, at, lift, g, opts, R.exposure_s, radianceScale, meta);
        if opts.KeepExr && ~isempty(R.exr), copyfile(R.exr, fullfile(fDir, 'radiance.exr')); end
        s2r.mjpegStage(fullfile(fDir, '2_sensor_dn.png'));
    else
        fprintf('[sequence] %s done, skipping\n', name);
    end
    if ~isKey(i)
        for r = 1:opts.RefRuns                          % full renders of this warped pose (test)
            rDir = fullfile(outDir, sprintf('ref%d', r), name);
            if isfile(fullfile(rDir, '3_mjpeg.png')), continue; end
            setenv('S2R_PBRT_SEED', num2str(r));
            restoreSeed = onCleanup(@() setenv('S2R_PBRT_SEED', ''));
            fprintf('\n[sequence] %s reference render %d (pbrt --seed %d)\n', name, r, r);
            thisR = sequenceRecipe(sceneDir, sceneName, lights, cam, up, to);
            R = s2r.twinRender(thisR, rDir, base{:}, 'distance_m', dist, 'extraPad', opts.KeyPad, ...
                'saveKey', fullfile(rDir, 'key.mat'));
            clear restoreSeed
            writePose(rDir, T, i, cam, up, to, at, lift, g, opts, R.exposure_s, radianceScale, ...
                struct('keyframe', true, 'optics_image_scale', R.optics_image_scale));
            s2r.mjpegStage(fullfile(rDir, '2_sensor_dn.png'));
        end
    end
end
fprintf('[sequence] wrote %s\n', outDir);
end

function thisR = sequenceRecipe(sceneDir, sceneName, lights, cam, up, to)
thisR = piRead(fullfile(sceneDir, [sceneName '.pbrt']), 'exporter', 'Copy');
thisR.set('outputfile', fullfile(piRootPath, 'local', sceneName, [sceneName '.pbrt']));
thisR.lights = lights;
thisR.set('from', cam); thisR.set('to', to); thisR.set('up', up);
end

function [cam, up, to, d] = cameraPose(T, i, at)
% LookAt for frame i, attitude convention in the header (flight_noise.camera_look in tracking_tests).
% At roll = pitch = 0: d = [0 0 -1], to = [cam(1:2) 0], up = [sind(yaw) cosd(yaw) 0], bit for bit.
cam = [at + [T.cam_dx_m(i) T.cam_dy_m(i)], T.height_m(i)];
psi = T.cam_yaw_deg(i); th = T.cam_pitch_deg(i); ph = T.cam_roll_deg(i);
f0 = [sind(psi) cosd(psi) 0]; r0 = [cosd(psi) -sind(psi) 0]; d0 = [0 0 -1];
up = f0 * cosd(th) + d0 * (-sind(th));
d = f0 * (sind(th) * cosd(ph)) + r0 * (-sind(ph)) + d0 * (cosd(th) * cosd(ph));
to = cam + d * cam(3);
end

function K = loadKey(outDir, frame)
% the last two keyframes stay in memory: consecutive warped frames share them
persistent cache
if isempty(cache), cache = struct('file', {}, 'K', {}); end
f = fullfile(outDir, sprintf('f%04d', frame), 'key.mat');
hit = find(strcmp({cache.file}, f), 1);
if ~isempty(hit), K = cache(hit).K; return; end
K = load(f);
if ~isfield(K, 'ss'), K.ss = 1; end                     % keys written before keySS
cache =[cache(max(end, 1):end), struct('file', f, 'K', K)];   % keep the newest one plus this
end

function writePose(fDir, T, i, cam, up, to, at, lift, g, opts, exposure_s, radianceScale, meta)
% the fields up to mono_camera_stage are unchanged from before tilt support (same order and values
% at zero tilt); the attitude follows them
s = struct('frame', T.frame(i), 't_s', T.t_s(i), ...
    'camera_from_m', cam, 'camera_to_m', to, 'camera_up', up, 'cam_yaw_deg', T.cam_yaw_deg(i), ...
    'height_m', cam(3), 'payload_at_m', at, 'payload_yaw_deg', opts.PayloadYaw, 'lift_m', lift, ...
    'ring_z_m', g.ring_z_m, 'rings', opts.Rings, 'floor', opts.Floor, 'spp', opts.Spp, ...
    'exposure_s', exposure_s, 'radiance_scale', radianceScale, 'mono_camera_stage', opts.Mono, ...
    'cam_roll_deg', T.cam_roll_deg(i), 'cam_pitch_deg', T.cam_pitch_deg(i), ...
    'attitude_convention', 'Z-Y-X yaw-pitch-roll; pitch + nose up, roll + right down; s2r.renderPayloadPoses header');
for f = fieldnames(meta)', s.(f{1}) = meta.(f{1}); end
s2r.writeJson(fullfile(fDir, 'pose.json'), s);
end
