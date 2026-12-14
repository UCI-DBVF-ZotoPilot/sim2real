function M = keycmp(testDir, outDir, metricsFile)
% keycmp - a warped frame against two full renders of the same pose (s2r.renderPayloadPoses
% 'KeyEvery', 2, 'RefRuns', 2 on a 3-pose trajectory: keyframe, warped frame, keyframe).
%
% Signal: the warp recomputed from the two key.mat files vs ref1's signal; ref2 vs ref1 is the
% render's own noise floor. Raw and after a 0.6 px Gaussian (the camera's blur at these heights),
% in: the whole frame, the payload's 0.30 m disc, its silhouette (pixels within 2 px of a depth
% step > 0.15 m near the payload) and the grass around it.
% DN: the camera stage on each signal with the same exposure and sensor-noise seed.
% Writes outDir/dn_{warp,ref1,ref2}/3_mjpeg.png for the detector (keydet.py, keyacc.py), diff
% images, and the metrics as JSON to metricsFile (optional).
s2r.isetInit();
fr = dir(fullfile(testDir, 'f*'));
names = {fr([fr.isdir]).name};
mid = names{2};
P = jsondecode(fileread(fullfile(testDir, mid, 'pose.json')));
K = [load(fullfile(testDir, names{1}, 'key.mat')), load(fullfile(testDir, names{3}, 'key.mat'))];
K(1).w = 1 - P.warp_u; K(2).w = P.warp_u;
ss = 1; if isfield(K, 'ss'), ss = K(1).ss; end          % keys rendered at ss x (twinRender keySS)
pad = round([1280 800] / 40);
tg = struct('from', P.camera_from_m(:)', 'to', P.camera_to_m(:)', 'up', P.camera_up(:)', 'f', K(1).f / ss, ...
    'size', [800 1280] + 2 * pad([2 1]));
t = tic; [Sw, info] = s2r.reprojectMono(K, tg, 'ss', ss); tWarp = toc(t);
crop = @(S, e) double(S(e + 1:end - e, e + 1:end - e));
R1 = load(fullfile(testDir, 'ref1', mid, 'key.mat')); R2 = load(fullfile(testDir, 'ref2', mid, 'key.mat'));
e = (size(R1.S, 1) - size(Sw, 1)) / 2;
S1 = crop(R1.S, e); S2 = crop(R2.S, e); Z1 = crop(R1.Z, e);

% regions
Rt = camR(tg.from, tg.to, tg.up);
c3 = [P.payload_at_m(:)', P.ring_z_m + P.lift_m];
pc = (c3 - tg.from) * Rt';
cc = tg.f * pc(1) / pc(3) + tg.size(2) / 2 + 0.5; rc = tg.f * pc(2) / pc(3) + tg.size(1) / 2 + 0.5;
rpx = tg.f * 0.15 / pc(3);
[xx, yy] = meshgrid(1:tg.size(2), 1:tg.size(1));
dd = hypot(xx - cc, yy - rc);
step = (imdilate(Z1, ones(5)) - imerode(Z1, ones(5))) > 0.15;
reg = {true(size(dd)), dd < rpx, step & dd < 2.5 * rpx, dd >= 1.2 * rpx & dd < 3 * rpx};
regKey = {'frame', 'payload', 'silhouette', 'grass'};
fprintf('\n%s: height %.2f m, warp u %.2f, %.1f s; both %.4f one %.4f (disagree %.4f) filled %.4f\n', ...
    testDir, P.height_m, P.warp_u, tWarp, info.both, info.one, info.disagree, info.filled);
fprintf('%-11s %6s | %22s | %22s\n', 'region', 'px', 'raw: warp / floor (x)', 'blur 0.6: warp / floor (x)');
b = @(a) imgaussfilt(a, 0.6);
Bw = b(Sw); B1 = b(S1); B2 = b(S2);
M = struct('test', testDir, 'height_m', P.height_m, 'warp_u', P.warp_u, 'warp', info);
for j = 1:4
    m = reg{j}; mu = mean(S1(m));
    if nnz(m) == 0, continue; end
    r = [rms(Sw(m) - S1(m)), rms(S2(m) - S1(m)), rms(Bw(m) - B1(m)), rms(B2(m) - B1(m))] / mu * 100;
    bias = [mean(Sw(m) - S1(m)), mean(S2(m) - S1(m))] / mu * 100;
    fprintf('%-11s %6d | %6.2f / %6.2f (%4.2f) | %6.2f / %6.2f (%4.2f)\n', regKey{j}, nnz(m), r(1), r(2), ...
        r(1) / r(2), r(3), r(4), r(3) / r(4));
    M.(regKey{j}) = struct('px', nnz(m), 'raw_warp', r(1), 'raw_floor', r(2), 'blur_warp', r(3), ...
        'blur_floor', r(4), 'blur_ratio', r(3) / r(4), 'bias_warp', bias(1), 'bias_floor', bias(2));
end

% camera stage, same exposure and seed
if ~isfolder(outDir), mkdir(outDir); end
thisR = piRead(fullfile(s2r.paths().scenes, 'payload_grass', 'payload_grass.pbrt'), 'exporter', 'Copy');
args = {'W', 1280, 'H', 800, 'spp', P.spp, 'distance_m', P.height_m - P.ring_z_m - P.lift_m, ...
    'meanLuminance', -1, 'radianceScale', P.radiance_scale, 'exposure_s', P.exposure_s, 'mono', true};
tags = {'warp', 'ref1', 'ref2'}; Ss = {Sw, S1, S2}; dn = cell(1, 3);
for j = 1:3
    o = fullfile(outDir, ['dn_' tags{j}]);
    rng(1);
    T = s2r.twinRender(thisR, o, args{:}, 'monoIn', struct('S', Ss{j}, 'bandW', K(1).bandW, 'wave', K(1).wave));
    s2r.mjpegStage(fullfile(o, '2_sensor_dn.png'));
    dn{j} = double(T.dn);
end
d1 = dn{1} - dn{2}; d2 = dn{3} - dn{2};
fprintf('DN vs ref1 (same exposure and seed): warp rms %.3f max %g mean %+.3f | ref2 rms %.3f max %g mean %+.3f\n', ...
    rms(d1(:)), max(abs(d1(:))), mean(d1(:)), rms(d2(:)), max(abs(d2(:))), mean(d2(:)));
M.dn = struct('warp_rms', rms(d1(:)), 'warp_max', max(abs(d1(:))), 'floor_rms', rms(d2(:)), ...
    'floor_max', max(abs(d2(:))), 'ratio', rms(d1(:)) / rms(d2(:)));
imwrite(uint8(128 + 8 * d1), fullfile(outDir, 'diff_warp_ref1_x8.png'));
imwrite(uint8(128 + 8 * d2), fullfile(outDir, 'diff_ref2_ref1_x8.png'));
if nargin > 2 && ~isempty(metricsFile)
    fid = fopen(metricsFile, 'w'); fwrite(fid, jsonencode(M, 'PrettyPrint', true)); fclose(fid);
end
end

function R = camR(frm, to, up)
z = to - frm; z = z / norm(z);
y = -(up - dot(up, z) * z); y = y / norm(y);
R = [cross(y, z); y; z];
end
