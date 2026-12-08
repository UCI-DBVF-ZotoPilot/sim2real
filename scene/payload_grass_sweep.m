% payload_grass_sweep.m - the ringed payload on the painted field's grass (paint_base: 2027-04-07 11:00
% EDT, sun el 46.6 az 130.4, 86 klx), same poses as payload_pose_sweep.m: camera straight down at
% 2-15 m, payload anywhere in the frame, random payload yaw. The payload stays at (30.48, 0) m (open
% grass between zones D and L, no field paint in view); the CAMERA moves so the payload lands at each
% image position. Absolute scale from the field's white reference, as render_field.m does.
% One render at a time; resumable. Score: evaluate_payload.py scene/renders/payload_grass --scene payload_grass
%
%   matlab -batch "run('%USERPROFILE%\projects\dbvf_studies\sim2real\scene\payload_grass_sweep.m')"
% env: SPP (128), POSES ("all" or e.g. "1,40")

ieInit;
here = fileparts(mfilename('fullpath'));
work = fullfile(here, '..', 'work');                 % generated scenes + renders (not versioned)
addpath(fullfile(here, '..', 'sensor'), fullfile(here, '..', 'matlab'));
python = fullfile(here, '..', '.venv', 'Scripts', 'python.exe');
spp = str2double(getenv('SPP')); if isnan(spp), spp = 128; end
sceneName = 'payload_grass';
paint = getenv('RINGS'); if isempty(paint), paint = '0.055:0.075,0.095:0.125'; end   % payload_into_field.py --rings
floorPaint = getenv('FLOOR'); if isempty(floorPaint), floorPaint = 'none'; end           % --floor (hole floor)
outName = getenv('GRASS_OUT'); if isempty(outName), outName = sceneName; end            % work/renders/<outName>
at = [30.48 0]; lift = 0.03; zTop = 0.405 + lift;
cal = jsondecode(fileread(fullfile(here, '..', 'assets', 'camera', 'calibration', 'combined', 'intrinsics.json')));
fx = cal.camera_matrix(1, 1);
W = 1280; H = 800;
% order (user 2026-12-07): 30 ft first, then higher, then work down
heights = [10 9.144 7 5 3 2];                               % capped at 10 m sharp (user 2026-12-07)
uv = [0 0; 0.5 0; 0 -0.5; 0.8 0.75; -0.75 0.6; 0.45 -0.85; ...
      0.97 0.95; -0.97 -0.95; 0.97 0; 0 0.97; -0.97 0.95];  % last 5: severe, payload at the frame edge/corner
rng(7);
P = [];
for h = heights
    for k = 1:size(uv, 1)
        P(end + 1, :) = [h uv(k, :) 360 * rand]; %#ok<AGROW>
    end
end
sel = getenv('POSES');
if isempty(sel) || strcmpi(sel, 'all'), idx = 1:size(P, 1); else, idx = str2num(sel); end %#ok<ST2NM>
setpref('ISETDocker', 'workDir', fullfile(piRootPath, 'local'));

system(sprintf('"%s" "%s" --yaw-deg 0', python, fullfile(here, 'payload_into_field.py')));
meta = jsondecode(fileread(fullfile(work, 'scenes', sceneName, 'scene_meta.json')));
el = meta.sun_elevation_deg; az = meta.sun_azimuth_deg;
% sun override, e.g. midsummer noon at the site (2027-06-21 13:00 EDT: el 73.81, az 174.4, 121850 lx from
% write_field_scene.py's own NOAA + clear-sky model): SUN="73.81 174.4 121850"
sunEnv = str2num(getenv('SUN')); %#ok<ST2NM>
if numel(sunEnv) == 3, el = sunEnv(1); az = sunEnv(2); meta.illuminance_lux = sunEnv(3); end
drone = ~isempty(getenv('DRONE'));                          % drone silhouette above the camera (shadow)
if ~isempty(getenv('SHADOW_POSES'))                         % per height: drone right over the payload, and the
    P = [];                                                 % drone's shadow falling on the payload
    for h = [10 7 5 3 2]
        P(end + 1, :) = [h 0 0 0]; P(end + 1, :) = [h NaN NaN 0]; %#ok<AGROW>
    end
    if isempty(sel) || strcmpi(sel, 'all'), idx = 1:size(P, 1); end
end
sunDir = 100 * [cosd(el) * sind(az), cosd(el) * cosd(az), sind(el)];
[sunSpd, skySpd] = sunSkySpectra();
lights = {piLightCreate('sun', 'type', 'distant', 'spd', sunSpd, 'specscale', 1, ...
              'cameracoordinate', false, 'from', sunDir, 'to', [0 0 0]), ...
          piLightCreate('sky', 'type', 'infinite', 'spd', skySpd, 'specscale', meta.sky_fraction * sind(el) / pi)};
wref = fullfile(work, 'scenes', sceneName, meta.white_reference);   % relative to the scene folder
[~, refName] = fileparts(wref);
R = piRead(wref, 'exporter', 'Copy');
R.set('outputfile', fullfile(piRootPath, 'local', refName, [refName '.pbrt']));
R.lights = lights;
piWrite(R); piLightWrite(R);
refScene = readRadianceEXR(piRenderLocalWin(R), R);
radianceScale = (meta.illuminance_lux / pi) / sceneGet(refScene, 'mean luminance');

for i = idx
    if isfile(fullfile(work, 'STOP_SWEEP'))                % graceful stop between renders
        fprintf('[sweep] STOP_SWEEP found, stopping before pose %d\n', i); break
    end
    h = P(i, 1); u = P(i, 2); v = P(i, 3); yaw = P(i, 4);
    if isnan(u)                                             % shadow pose: payload where the drone's shadow lands
        off = -(h + 0.03 - zTop) / tand(el) * [sind(az) cosd(az)];
        name = sprintf('h%05.2f_shadow_on_payload', h);
    else
        name = sprintf('h%05.2f_u%+.2f_v%+.2f', h, u, v);
        rpx = 0.23 * fx / (h - zTop);
        px = u * (W / 2 - rpx - 10); py = v * (H / 2 - rpx - 10);
        off = [px py] * (h - zTop) / fx;                    % payload relative to the camera, metres
    end
    outDir = fullfile(work, 'renders', outName, name);
    if isfile(fullfile(outDir, '3_mjpeg.png')), fprintf('[grass] %s done, skipping\n', name); continue; end
    droneArg = '';
    if drone, droneArg = sprintf(' --drone %.4f %.4f %.4f', at - off, h); end
    [st, msg] = system(sprintf('"%s" "%s" --yaw-deg %.2f --lift-m %.3f --at %.4f %.4f --rings %s --floor %s%s', python, ...
        fullfile(here, 'payload_into_field.py'), yaw, lift, at, paint, floorPaint, droneArg));
    if st ~= 0, error('payload_into_field failed: %s', msg); end
    thisR = piRead(fullfile(work, 'scenes', sceneName, [sceneName '.pbrt']), 'exporter', 'Copy');
    thisR.set('outputfile', fullfile(piRootPath, 'local', sceneName, [sceneName '.pbrt']));
    thisR.lights = lights;
    cam = [at - off, h];
    thisR.set('from', cam); thisR.set('to', [cam(1:2) 0]); thisR.set('up', [0 1 0]);
    fprintf('\n[grass] %d/%d %s: height %.2f m, payload offset [%.2f %.2f] m (%.1f deg off nadir), yaw %.0f\n', ...
        i, size(P, 1), name, h, off, atand(norm(off) / (h - zTop)), yaw);
    T = twinRender(thisR, outDir, 'W', W, 'H', H, 'spp', spp, 'distance_m', h - zTop, ...
        'meanLuminance', -1, 'radianceScale', radianceScale);
    fid = fopen(fullfile(outDir, 'pose.json'), 'w');
    fprintf(fid, '%s', jsonencode(struct('height_m', h, 'offset_m', off, 'yaw_deg', yaw, 'u', u, 'v', v, ...
        'lift_m', lift, 'camera_m', cam, 'off_nadir_deg', atand(norm(off) / (h - zTop)), ...
        'exposure_s', T.exposure_s, 'spp', spp, 'radiance_scale', radianceScale, 'rings', paint, ...
        'floor', floorPaint))); fclose(fid);
    copyfile(T.exr, fullfile(outDir, 'radiance.exr'));     % for camera-only re-runs (payload_id_extremes.m)
    [st, msg] = system(sprintf('"%s" "%s" "%s"', python, fullfile(here, 'mjpeg_stage.py'), ...
        fullfile(outDir, '2_sensor_dn.png')));
    if st ~= 0, warning('mjpeg stage failed: %s', msg); end
end
fprintf('[grass] wrote %s\n', fullfile(work, 'renders', outName));
