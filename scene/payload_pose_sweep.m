% payload_pose_sweep.m - the ringed payload seen from many poses: camera always straight down,
% heights 2-15 m, payload anywhere in the frame (up to ~40 deg off nadir at the corners), random
% yaw. Each pose: s2r.scene.payload_ground -> pbrt (GPU at >= 80 spp) -> twinRender (measured tone curve
% + AE) -> MJPEG. One render at a time; resumable (finished poses are skipped).
% Score with:  .venv/Scripts/python.exe -m s2r.eval.payload scene/renders/payload_pose
%
%   matlab -batch "run('%USERPROFILE%\projects\dbvf_studies\sim2real\scene\payload_pose_sweep.m')"
% env: SPP (128), POSES ("all" or e.g. "1,2" for a small first test)

ieInit;
here = fileparts(mfilename('fullpath'));
work = fullfile(here, '..', 'work');                 % generated scenes + renders (not versioned)
addpath(fullfile(here, '..', 'sensor'), fullfile(here, '..', 'matlab'));
python = s2r.config().python;                         % venv with the s2r package (pip install -e .)
spp = str2double(getenv('SPP')); if isnan(spp), spp = 128; end
sceneName = 'payload_pose';
cal = jsondecode(fileread(fullfile(here, '..', 'assets', 'camera', 'calibration', 'combined', 'intrinsics.json')));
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
sel = getenv('POSES');
if isempty(sel) || strcmpi(sel, 'all'), idx = 1:size(P, 1); else, idx = str2num(sel); end %#ok<ST2NM>

el = deg2rad(50); az = deg2rad(30);                          % same lights as render_payload.m
sunDir = 100 * [cos(el) * cos(az), cos(el) * sin(az), sin(el)];
[sunSpd, skySpd] = sunSkySpectra();
for i = idx
    if isfile(fullfile(work, 'STOP_SWEEP'))                % graceful stop between renders
        fprintf('[sweep] STOP_SWEEP found, stopping before pose %d\n', i); break
    end
    h = P(i, 1); u = P(i, 2); v = P(i, 3); yaw = P(i, 4);
    name = sprintf('h%05.2f_u%+.2f_v%+.2f', h, u, v);
    outDir = fullfile(work, 'renders', sceneName, name);
    if isfile(fullfile(outDir, '3_mjpeg.png')), fprintf('[pose] %s done, skipping\n', name); continue; end
    zTop = 0.405;
    rpx = 0.23 * fx / (h - zTop);                            % bottom-plate radius in px (upper bound)
    px = u * (W / 2 - rpx - 10); py = v * (H / 2 - rpx - 10);
    off = [px py] * (h - zTop) / fx;
    [st, msg] = system(sprintf('"%s" -m s2r.scene.payload_ground --height-m %.4f --offset-m %.5f %.5f --yaw-deg %.2f --spp %d --out "%s"', ...
        python, h, off(1), off(2), yaw, spp, fullfile(work, 'scenes', sceneName)));
    if st ~= 0, error('s2r.scene.payload_ground failed: %s', msg); end
    thisR = piRead(fullfile(work, 'scenes', sceneName, [sceneName '.pbrt']), 'exporter', 'Copy');
    thisR.set('outputfile', fullfile(piRootPath, 'local', sceneName, [sceneName '.pbrt']));
    thisR.lights = {piLightCreate('sun', 'type', 'distant', 'spd', sunSpd, 'specscale', 1, ...
                        'cameracoordinate', false, 'from', sunDir, 'to', [0 0 0]), ...
                    piLightCreate('sky', 'type', 'infinite', 'spd', skySpd, 'specscale', 0.18 * sin(el) / pi)};
    fprintf('\n[pose] %d/%d %s: height %.2f m, offset [%.2f %.2f] m (%.1f deg off nadir), yaw %.0f\n', ...
        i, size(P, 1), name, h, off, atand(norm(off) / (h - zTop)), yaw);
    T = twinRender(thisR, outDir, 'W', W, 'H', H, 'spp', spp, 'distance_m', h - 0.431, 'meanLuminance', 6000);
    fid = fopen(fullfile(outDir, 'pose.json'), 'w');
    fprintf(fid, '%s', jsonencode(struct('height_m', h, 'offset_m', off, 'yaw_deg', yaw, 'u', u, 'v', v, ...
        'off_nadir_deg', atand(norm(off) / (h - zTop)), 'exposure_s', T.exposure_s, 'spp', spp))); fclose(fid);
    [st, msg] = system(sprintf('"%s" -m s2r.camera.mjpeg "%s"', python, ...
        fullfile(outDir, '2_sensor_dn.png')));
    if st ~= 0, warning('mjpeg stage failed: %s', msg); end
end
fprintf('[pose] wrote %s\n', fullfile(work, 'renders', sceneName));
