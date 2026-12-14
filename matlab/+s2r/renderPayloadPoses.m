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
    opts.KeyEvery (1,1) double {mustBeInteger, mustBeNonnegative} = 0   % 0: render every frame
    opts.KeyPad (1,1) double {mustBeInteger, mustBeNonnegative} = 64    % keyframe overscan, px per side
    opts.RefRuns (1,1) double {mustBeInteger, mustBeNonnegative} = 0    % also render warped frames (test)
    opts.KeySS (1,1) double {mustBeInteger, mustBePositive} = 1        % keyframes at KeySS x resolution
end
% Keyframes (opts.KeyEvery = N > 0, docs/speedup-plan.md step 5): frames 1, 1+N, 1+2N, ... and the last
% are rendered with opts.KeyPad more overscan and save key.mat (mono signal, depth, LookAt); every other
% frame is s2r.reprojectMono from its two bracketing keyframes (weighted by time) and then runs the
% camera stage only. opts.RefRuns = R also renders each warped frame R times in full into
% <outDir>/ref<r>/fNNNN (pbrt --seed r), to measure the warp against the render's own noise.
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

n = height(T);
isKey = true(n, 1);
if opts.KeyEvery > 0
    if ~opts.Mono, error('s2r.renderPayloadPoses: KeyEvery needs Mono'); end
    isKey = mod((0:n - 1)', opts.KeyEvery) == 0; isKey(n) = true;
end
keyIdx = find(isKey);
pose = @(i) deal([at + [T.cam_dx_m(i) T.cam_dy_m(i)], T.height_m(i)], ...
    [sind(T.cam_yaw_deg(i)) cosd(T.cam_yaw_deg(i)) 0]);
base = {'W', W, 'H', H, 'spp', opts.Spp, 'meanLuminance', -1, 'radianceScale', radianceScale, 'mono', opts.Mono};

% pass 1: keyframes (every frame when KeyEvery = 0); pass 2: frames between keyframes, then references
order = [keyIdx; find(~isKey)];
for i = order(:)'
    if isfile(p.stopFile)
        fprintf('[sequence] STOP_SWEEP found, stopping before frame %d\n', T.frame(i)); break
    end
    name = sprintf('f%04d', T.frame(i));
    fDir = fullfile(outDir, name);
    [cam, up] = pose(i); h = cam(3);
    meta = struct('keyframe', isKey(i));
    if ~isfile(fullfile(fDir, '3_mjpeg.png'))
        fprintf('\n[sequence] %d/%d %s%s: t %.3f s, height %.2f m, camera - payload [%.2f %.2f] m, heading %.0f deg\n', ...
            find(order == i), n, name, repmat(' (keyframe)', 1, isKey(i) && opts.KeyEvery > 0), T.t_s(i), h, ...
            cam(1:2) - at, T.cam_yaw_deg(i));
        thisR = sequenceRecipe(sceneDir, sceneName, lights, cam, up);
        if isKey(i) && opts.KeyEvery > 0
            R = s2r.twinRender(thisR, fDir, base{:}, 'distance_m', h - zRing, 'extraPad', opts.KeyPad, ...
                'saveKey', fullfile(fDir, 'key.mat'), 'keySS', opts.KeySS);
        elseif isKey(i)
            R = s2r.twinRender(thisR, fDir, base{:}, 'distance_m', h - zRing);
        else
            a = keyIdx(find(keyIdx < i, 1, 'last')); b = keyIdx(find(keyIdx > i, 1));
            tw = tic;
            K = [loadKey(outDir, T.frame(a)), loadKey(outDir, T.frame(b))];
            u = (T.t_s(i) - T.t_s(a)) / (T.t_s(b) - T.t_s(a));
            K(1).w = 1 - u; K(2).w = u;
            pad = round([W H] / 40);
            tg = struct('from', cam, 'to', [cam(1:2) 0], 'up', up, 'f', K(1).f, 'size', [H W] + 2 * pad([2 1]));
            tg.f = tg.f / K(1).ss;                       % key f is at the key's resolution
            [S, info] = s2r.reprojectMono(K, tg, 'ss', K(1).ss);
            tWarp = toc(tw);
            fprintf('[warp] f%04d + f%04d (u %.2f): %.1f s; both %.4f, one %.4f (disagree %.4f), filled %.4f\n', ...
                T.frame(a), T.frame(b), u, tWarp, info.both, info.one, info.disagree, info.filled);
            R = s2r.twinRender(thisR, fDir, base{:}, 'distance_m', h - zRing, ...
                'monoIn', struct('S', S, 'bandW', K(1).bandW, 'wave', K(1).wave));
            meta = struct('keyframe', false, 'warped_from', T.frame([a b]), 'warp_u', u, 'warp', info, 'warp_s', tWarp);
        end
        writePose(fDir, T, i, cam, up, at, lift, g, opts, R.exposure_s, radianceScale, meta);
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
            thisR = sequenceRecipe(sceneDir, sceneName, lights, cam, up);
            R = s2r.twinRender(thisR, rDir, base{:}, 'distance_m', h - zRing, 'extraPad', opts.KeyPad, ...
                'saveKey', fullfile(rDir, 'key.mat'));
            clear restoreSeed
            writePose(rDir, T, i, cam, up, at, lift, g, opts, R.exposure_s, radianceScale, struct('keyframe', true));
            s2r.mjpegStage(fullfile(rDir, '2_sensor_dn.png'));
        end
    end
end
fprintf('[sequence] wrote %s\n', outDir);
end

function thisR = sequenceRecipe(sceneDir, sceneName, lights, cam, up)
thisR = piRead(fullfile(sceneDir, [sceneName '.pbrt']), 'exporter', 'Copy');
thisR.set('outputfile', fullfile(piRootPath, 'local', sceneName, [sceneName '.pbrt']));
thisR.lights = lights;
thisR.set('from', cam); thisR.set('to', [cam(1:2) 0]); thisR.set('up', up);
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

function writePose(fDir, T, i, cam, up, at, lift, g, opts, exposure_s, radianceScale, meta)
s = struct('frame', T.frame(i), 't_s', T.t_s(i), ...
    'camera_from_m', cam, 'camera_to_m', [cam(1:2) 0], 'camera_up', up, 'cam_yaw_deg', T.cam_yaw_deg(i), ...
    'height_m', cam(3), 'payload_at_m', at, 'payload_yaw_deg', opts.PayloadYaw, 'lift_m', lift, ...
    'ring_z_m', g.ring_z_m, 'rings', opts.Rings, 'floor', opts.Floor, 'spp', opts.Spp, ...
    'exposure_s', exposure_s, 'radiance_scale', radianceScale, 'mono_camera_stage', opts.Mono);
for f = fieldnames(meta)', s.(f{1}) = meta.(f{1}); end
s2r.writeJson(fullfile(fDir, 'pose.json'), s);
end
