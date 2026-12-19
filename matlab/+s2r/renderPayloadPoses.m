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
    opts.Sequence (1,1) logical = true                  % one pbrt process for all rendered frames (below)
end
% Sequence mode (opts.Sequence, pbrt patch 0011, user 2026-12-18): the frames that need pbrt (every frame,
% or the keyframes) are rendered by ONE pbrt process from one written scene: the scene is parsed and its
% acceleration structures built once, and only the camera and the drone change per frame. Each frame's
% EXR then goes through the same camera stage as before, in frame order, while pbrt renders the next
% ones. A frame's pixels equal its per-frame render bit for bit: both render in world space
% (s2r.renderLocal) with the drone as an object instance (ObjectBegin + ObjectInstance per frame). Frames
% already done are skipped; anything left (STOP_SWEEP, an exe without sequence mode) renders per frame.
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
% frames differ only in the camera: let s2r.renderLocal reuse the first frame's passed lint. Each call
% here uses a value of its own, and s2r.renderLocal reuses a lint only under the same value: a second job
% in the same MATLAB session (s2r.renderJobs) is linted again, as a job in a session of its own is.
hadLintCache = isenv('S2R_LINT_CACHE'); oldLintCache = getenv('S2R_LINT_CACHE');
setenv('S2R_LINT_CACHE', sprintf('job %d %s', feature('getpid'), char(java.util.UUID.randomUUID())));
restoreLint = onCleanup(@() restoreEnv('S2R_LINT_CACHE', hadLintCache, oldLintCache));

% Same-output speed-ups of the frame loop (2026-12-19, s2r.frameAsync): EXRs read ahead on a background
% thread, the preview PNG written on one, the MJPEG stage in one Python process for the whole job. The
% camera stage itself stays on the main thread in frame order (same numbers, same noise draws).
% Only for frames that come from pbrt's sequence mode, and not in keyframe jobs (KeyEvery > 0): those are
% the paths tested at job level. Every other frame runs each step in line as before, and so does
% everything with S2R_FRAME_ASYNC=0.
async = opts.Mono && opts.Sequence && opts.KeyEvery == 0 && ~strcmp(getenv('S2R_FRAME_ASYNC'), '0');
% A frame keeps up to three background tasks busy at once (the read-ahead, which waits for pbrt's next
% frame, and the two image writes). MATLAB without Parallel Computing Toolbox may give backgroundPool a
% single worker (MathWorks' reference page): the writes would then queue behind the waiting read. Below
% three workers every step runs in line, as before. (This machine: 24.)
nBg = 0;
try, bp = backgroundPool; nBg = bp.NumWorkers; catch, end
async = async && nBg >= 3;
% The exposure search of a sequence frame beside the next frame's warp and blur (s2r.twinRender 'aeAsync',
% s2r.aeExposure 'start' / 'take'; doFrame below): one more background task per frame. The noise draws
% stay on this thread, in frame order. S2R_AE_ASYNC=0: the search on this thread, as before.
aeAsync = async && nBg >= 4 && ~strcmp(getenv('S2R_AE_ASYNC'), '0');
ae0 = s2r.aeExposure('stats'); rd0 = s2r.readMonoEXR('stats');
if maxNumCompThreads ~= feature('numcores')
    % sums and means round differently with another thread count (bandW, the exposure's power mean)
    fprintf('[sequence] NOTE: maxNumCompThreads is %d on %d cores; the last bits of a frame depend on it\n', ...
        maxNumCompThreads, feature('numcores'));
end
fprintf('[sequence] maxNumCompThreads %d; backgroundPool workers %d; background steps for sequence frames %s, exposure search among them %s\n', ...
    maxNumCompThreads, nBg, mat2str(async), mat2str(aeAsync));
pendingFrame('drop');
endAsync = onCleanup(@() stopAsync());
if async && ~strcmp(getenv('S2R_BAND_ASYNC'), '0')
    % the read-ahead thread also sums the bands (s2r.readMonoEXR: checked against this thread as it goes)
    s2r.frameAsync('reader', s2r.readMonoEXR('consts', radianceScale));
end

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

c = struct('T', T, 'at', at, 'zRing', zRing, 'outDir', outDir, 'opts', opts, 'isKey', isKey, 'order', order, ...
    'n', n, 'base', {base}, 'keyIdx', keyIdx, 'W', W, 'H', H, 'el', el, 'az', az, 'meta0lux', meta0lux, ...
    'lift', lift, 'g', g, 'radianceScale', radianceScale, 'sceneDir', sceneDir, 'sceneName', sceneName, ...
    'lights', {lights}, 'async', async, 'aeAsync', aeAsync);

if opts.Sequence && ~isfile(p.stopFile) && ~strcmpi(getenv('PBRT_EXE'), 'docker') && ~strcmpi(getenv('PBRT_DEVICE'), 'cpu')
    todo = keyIdx(arrayfun(@(i) ~isfile(fullfile(outDir, sprintf('f%04d', T.frame(i)), '3_mjpeg.png')), keyIdx));
    if numel(todo) >= 2                                 % (one frame: the per-frame path below)
        obj = repmat({'-'}, numel(todo), 1);
        if ~isempty(opts.Drone)                         % every frame's airframe, as definitions only
            dFiles = arrayfun(@(i) fullfile(opts.Drone, sprintf('drone_f%04d.pbrt', T.frame(i))), todo, 'UniformOutput', false);
            bad = dFiles(~cellfun(@isfile, dFiles));
            if ~isempty(bad), error('s2r.renderPayloadPoses: no drone include %s', bad{1}); end
            writeDrone(fullfile(sceneDir, 'drone_pose.pbrt'), dFiles, T.frame(todo), false);
            obj = arrayfun(@(i) sprintf('s2r_drone_f%04d', T.frame(i)), todo, 'UniformOutput', false);
        end
        % the scene, written exactly as the first frame's render would write it
        [cam, up, to, d] = cameraPose(T, todo(1), at);
        thisR = sequenceRecipe(sceneDir, sceneName, lights, cam, up, to);
        f1 = fullfile(outDir, sprintf('f%04d', T.frame(todo(1))));
        ra = renderArgs(c, todo(1), f1, (cam(3) - zRing) / -d(3));
        s2r.twinRender(thisR, f1, base{:}, ra{:}, 'writeOnly', true);
        rDir = fullfile(thisR.get('output folder'), 'renderings');
        if ~isfolder(rDir), mkdir(rDir); end
        framesFile = fullfile(rDir, [sceneName '_frames.txt']);
        fid = fopen(framesFile, 'w');
        fprintf(fid, '# s2r.renderPayloadPoses sequence: <exr> <LookAt as piWrite writes it> <drone object>\n');
        for k = 1:numel(todo)
            [cam, up, to] = cameraPose(T, todo(k), at);
            thisR.set('from', cam); thisR.set('to', to); thisR.set('up', up);
            fprintf(fid, '%s %s%s\n', strrep(fullfile(rDir, sprintf('%s_f%04d.exr', sceneName, T.frame(todo(k)))), '\', '/'), ...
                lookAtText(thisR), obj{k});
        end
        fclose(fid);
        % guard: frame 1's LookAt text must be what piWrite wrote into the scene for frame 1
        [cam, up, to] = cameraPose(T, todo(1), at);
        thisR.set('from', cam); thisR.set('to', to); thisR.set('up', up);
        written = regexp(fileread(thisR.get('output file')), '(?m)^LookAt ([^\r\n]*)', 'tokens', 'once');
        if ~strcmp(strtrim(written{1}), strtrim(lookAtText(thisR)))
            error('s2r.renderPayloadPoses: sequence LookAt text differs from piWrite''s: %s vs %s', written{1}, lookAtText(thisR));
        end
        fprintf('\n[sequence] one pbrt process for %d frames (%s)\n', numel(todo), framesFile);
        if async
            s2r.renderLocal(thisR, 'sequence', framesFile, 'readAhead', true, ...
                'onFrame', @(k, exr, pre) doFrame(c, todo(k), thisR, exr, pre), 'onIdle', @() pendingFrame('ready'));
        else
            s2r.renderLocal(thisR, 'sequence', framesFile, 'onFrame', @(k, exr) doFrame(c, todo(k), thisR, exr, []));
        end
        pendingFrame('finish');                         % the last frame's second half
        s2r.frameAsync('flush');                        % every 3_mjpeg.png is there before "done" is tested below
        if ~any(arrayfun(@(i) isfile(fullfile(outDir, sprintf('f%04d', T.frame(i)), '3_mjpeg.png')), todo)) && ~isfile(p.stopFile)
            warning('s2r.renderPayloadPoses: no frame came back from pbrt''s sequence mode (an exe without it?); rendering per frame');
        end
    end
end

for i = order(:)'
    if isfile(p.stopFile)
        fprintf('[sequence] STOP_SWEEP found, stopping before frame %d\n', T.frame(i)); break
    end
    name = sprintf('f%04d', T.frame(i));
    [cam, up, to, d] = cameraPose(T, i, at);
    dist = (cam(3) - zRing) / -d(3);                    % along the optical axis to the ring plane (h - zRing at nadir)
    if ~isfile(fullfile(outDir, name, '3_mjpeg.png'))
        doFrame(c, i, [], '', []);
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
pendingFrame('finish');
s2r.frameAsync('finish');
clear endAsync
ae = s2r.aeExposure('stats');
fprintf(['[sequence] auto-exposure: %d frames; %d by the replay, %d by the bisection (%d not certified, %d forced); ', ...
    '%d replays checked against the bisection, %d mismatches; %d searched on a background thread (each with one ', ...
    'power mean taken again here), %d thread mismatches\n'], ae.calls - ae0.calls, ae.replay - ae0.replay, ...
    ae.fallback - ae0.fallback + ae.forced - ae0.forced, ae.fallback - ae0.fallback, ae.forced - ae0.forced, ...
    ae.checked - ae0.checked, ae.mismatch - ae0.mismatch, ae.thread - ae0.thread, ae.threadMismatch - ae0.threadMismatch);
rd = s2r.readMonoEXR('stats');
fprintf(['[sequence] band sums: %d frames; %d from the reading thread (%d with one band summed again here, ', ...
    '%d checked in full against this thread), %d mismatches\n'], rd.frames - rd0.frames, ...
    rd.fromThread - rd0.fromThread, rd.oneBand - rd0.oneBand, rd.checked - rd0.checked, rd.mismatch - rd0.mismatch);
fprintf('[sequence] wrote %s\n', outDir);
end

function doFrame(c, i, thisR, exr, pre)
% One frame: pbrt (exr '': render it here; else the sequence's EXR, rendered from thisR's scene) or the
% keyframe warp, then the camera stage and pose.json. Same steps and order as before sequence mode.
% pre: the EXR's bands when s2r.renderLocal read them ahead ([] = read here). For a sequence frame with
% c.async the preview PNG is written on a background thread and the MJPEG stage answers later
% (s2r.frameAsync); the files and their contents are the same, and 3_mjpeg.png still appears last.
% With c.aeAsync such a frame runs in two halves (s2r.twinRender 'aeAsync'): up to its optical image here,
% its exposure search then runs on a background thread, and the rest (frameRest: the sensor with the noise
% draws, the DN image, pose.json, the MJPEG request) when the NEXT frame's first half is done, or earlier
% when this thread has nothing to do (pendingFrame 'ready', called by s2r.renderLocal while it waits for
% pbrt). The second halves run in frame order, so the noise draws are in the order they always had; a
% frame's two log lines ('[sequence] k/n' and '[twin]') are printed together at its second half.
if c.async, s2r.frameAsync('drain'); end
bg = c.async && ~isempty(exr);                           % frames rendered here, one by one: every step in line
two = bg && c.aeAsync && c.isKey(i);
if ~two, pendingFrame('finish'); end                     % (nothing waits unless the frame before was in two halves)
T = c.T; opts = c.opts; at = c.at; isKey = c.isKey; keyIdx = c.keyIdx; W = c.W; H = c.H; outDir = c.outDir;
name = sprintf('f%04d', T.frame(i));
fDir = fullfile(outDir, name);
[cam, up, to, d] = cameraPose(T, i, at); h = cam(3);
dist = (h - c.zRing) / -d(3);                           % along the optical axis to the ring plane (h - zRing at nadir)
meta = struct('keyframe', isKey(i));
head = sprintf('\n[sequence] %d/%d %s%s: t %.3f s, height %.2f m, camera - payload [%.2f %.2f] m, heading %.0f deg, roll %.1f, pitch %.1f deg\n', ...
    find(c.order == i), c.n, name, repmat(' (keyframe)', 1, isKey(i) && opts.KeyEvery > 0), T.t_s(i), h, ...
    cam(1:2) - at, T.cam_yaw_deg(i), T.cam_roll_deg(i), T.cam_pitch_deg(i));
if ~two, fprintf('%s', head); end
dFile = '';
if ~isempty(opts.Drone)                                 % this frame's airframe (s2r.scene.drone frames)
    dFile = fullfile(opts.Drone, sprintf('drone_f%04d.pbrt', T.frame(i)));
    if isempty(exr)
        if ~isfile(dFile), error('s2r.renderPayloadPoses: no drone include %s', dFile); end
        writeDrone(fullfile(c.sceneDir, 'drone_pose.pbrt'), {dFile}, T.frame(i), true);
    end
end
if isempty(exr)
    thisR = sequenceRecipe(c.sceneDir, c.sceneName, c.lights, cam, up, to);
else
    thisR.set('from', cam); thisR.set('to', to); thisR.set('up', up);
end
if isKey(i)
    ra = renderArgs(c, i, fDir, dist);
    if two
        R = s2r.twinRender(thisR, fDir, c.base{:}, ra{:}, 'exr', exr, 'exrData', pre, 'previewAsync', true, 'aeAsync', true);
        % this frame's first half is done: now the frame before from its exposure on, then this one waits
        pendingFrame('finish');
        pendingFrame('set', struct('head', head, 'aeJob', R.aeJob, 'finish', R.finish, ...
            'rest', @(R) frameRest(c, i, fDir, cam, up, to, meta, dFile, exr, true, R)));
        return
    end
    R = s2r.twinRender(thisR, fDir, c.base{:}, ra{:}, 'exr', exr, 'exrData', pre, 'previewAsync', bg);
else
    a = keyIdx(find(keyIdx < i, 1, 'last')); b = keyIdx(find(keyIdx > i, 1));
    tw = tic;
    K = [loadKey(outDir, T.frame(a)), loadKey(outDir, T.frame(b))];
    u = (T.t_s(i) - T.t_s(a)) / (T.t_s(b) - T.t_s(a));
    K(1).w = 1 - u; K(2).w = u;
    pad = round([W H] / 40);
    tg = struct('from', cam, 'to', to, 'up', up, 'f', K(1).f, 'size', [H W] + 2 * pad([2 1]));
    tg.f = tg.f / K(1).ss;                               % key f is at the key's resolution
    [S, info] = s2r.reprojectMono(K, tg, 'ss', K(1).ss);
    tWarp = toc(tw);
    fprintf('[warp] f%04d + f%04d (u %.2f): %.1f s; both %.4f, one %.4f (disagree %.4f), filled %.4f\n', ...
        T.frame(a), T.frame(b), u, tWarp, info.both, info.one, info.disagree, info.filled);
    R = s2r.twinRender(thisR, fDir, c.base{:}, 'distance_m', dist, ...
        'monoIn', struct('S', S, 'bandW', K(1).bandW, 'wave', K(1).wave));
    meta = struct('keyframe', false, 'warped_from', T.frame([a b]), 'warp_u', u, 'warp', info, 'warp_s', tWarp);
end
frameRest(c, i, fDir, cam, up, to, meta, dFile, exr, bg, R);
end

function frameRest(c, i, fDir, cam, up, to, meta, dFile, exr, bg, R)
% a frame after its camera stage: pose.json, the kept EXR, the MJPEG stage (in line, or its request)
opts = c.opts;
meta.optics_image_scale = R.optics_image_scale;          % 1: geometry-neutral optics (absent = before 2026-12-14)
if ~isempty(opts.Sun), meta.sun_elevation_azimuth_lux = [c.el c.az c.meta0lux]; end
if ~isempty(opts.Drone), meta.drone_include = dFile; end
writePose(fDir, c.T, i, cam, up, to, c.at, c.lift, c.g, opts, R.exposure_s, c.radianceScale, meta);
if opts.KeepExr && ~isempty(R.exr), copyfile(R.exr, fullfile(fDir, 'radiance.exr')); end
if bg
    preview = []; if isfield(R, 'preview'), preview = R.preview; end
    % the EXR goes when the MJPEG request does: after this frame's image files are on disk
    s2r.frameAsync('mjpeg', fullfile(fDir, '2_sensor_dn.png'), preview, exr);
else
    s2r.mjpegStage(fullfile(fDir, '2_sensor_dn.png'));
    if ~isempty(exr) && isfile(exr), delete(exr); end    % sequence EXRs: one per frame, ~110 MB each
end
end

function pendingFrame(cmd, x)
% The one frame whose first half is done and whose exposure is being searched (doFrame, c.aeAsync).
%   'set', p     p.finish: the frame's second half (s2r.twinRender), p.rest: what follows it, p.head: its
%                log line, p.aeJob: its exposure search
%   'finish'     run it now, waiting for the search if need be (nothing waits: nothing happens)
%   'ready'      run it if the search has ended (never waits)
%   'drop'       forget it (a new job; an error exit: the frame is not marked done and is redone on a rerun)
persistent pend
switch cmd
    case 'set'
        pend = x;
    case 'drop'
        pend = [];
    case {'finish', 'ready'}
        if isempty(pend), return; end
        if strcmp(cmd, 'ready') && ~(isempty(pend.aeJob) || s2r.aeExposure('ready', pend.aeJob)), return; end
        p = pend; pend = [];
        fprintf('%s', p.head);
        p.rest(p.finish());
end
end

function stopAsync()
% error exits (onCleanup)
pendingFrame('drop');
s2r.frameAsync('stop');
end

function restoreEnv(name, had, value)
% back to what it was: unset again when it was not set (an empty value would still be listed by getenv(),
% which s2r.whiteReferenceScale's reuse key reads)
if had, setenv(name, value); else, unsetenv(name); end
end

function s = lookAtText(thisR)
% LookAt's nine numbers exactly as piWrite writes them (utilities/piWrite.m)
from = thisR.get('from'); to = thisR.get('to'); up = thisR.get('up');
s = sprintf('%0.6f ', [from(:); to(:); up(:)]);
end

function a = renderArgs(c, i, fDir, dist)
% twinRender arguments of a rendered frame (keyframes: more overscan, key.mat)
a = {'distance_m', dist};
if c.isKey(i) && c.opts.KeyEvery > 0
    a = [a, {'extraPad', c.opts.KeyPad, 'saveKey', fullfile(fDir, 'key.mat'), 'keySS', c.opts.KeySS}];
end
end

function writeDrone(file, dFiles, frames, withInstance)
% The airframe as object definitions (ObjectBegin "s2r_drone_fNNNN" ... ObjectEnd), one per frame; a
% per-frame render also places its one (ObjectInstance). Sequence and per-frame renders then build the
% drone the same way and give the same bits (pbrt sequence mode adds the frame's instance itself).
fid = fopen(file, 'w');
for k = 1:numel(dFiles)
    fprintf(fid, 'ObjectBegin "s2r_drone_f%04d"\n%sObjectEnd\n', frames(k), fileread(dFiles{k}));
end
if withInstance
    fprintf(fid, 'ObjectInstance "s2r_drone_f%04d"\n', frames(1));
end
fclose(fid);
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
% the last two keyframes stay in memory: consecutive warped frames share them (a file written again
% since, by a later job of the same MATLAB session, is loaded again: size and date are compared)
persistent cache
if isempty(cache), cache = struct('file', {}, 'K', {}, 'stamp', {}); end
f = fullfile(outDir, sprintf('f%04d', frame), 'key.mat');
d = dir(f); stamp = []; if isscalar(d), stamp = [d.bytes d.datenum]; end
hit = find(strcmp({cache.file}, f), 1);
if ~isempty(hit) && isequal(cache(hit).stamp, stamp), K = cache(hit).K; return; end
cache(hit) = [];
K = load(f);
if ~isfield(K, 'ss'), K.ss = 1; end                     % keys written before keySS
cache =[cache(max(end, 1):end), struct('file', f, 'K', K, 'stamp', stamp)];   % keep the newest one plus this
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
