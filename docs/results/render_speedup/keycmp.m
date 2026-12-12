function keycmp(testDir, outDir)
% keycmp - a warped frame against two full renders of the same pose (s2r.renderPayloadPoses
% 'KeyEvery', 2, 'RefRuns', 2 on a 3-pose trajectory: keyframe, warped frame, keyframe).
%
% Signal: the warp recomputed from the two key.mat files vs ref1's signal; ref2 vs ref1 is the
% render's own noise floor. Rows: whole frame, the payload's 0.30 m disc, the grass around it.
% DN: the camera stage on each signal with the same exposure and sensor-noise seed.
% Writes outDir/dn_{warp,ref1,ref2}/3_mjpeg.png for the detector (keydet.py) and diff images.
s2r.isetInit();
fr = dir(fullfile(testDir, 'f*'));
names = {fr([fr.isdir]).name};
mid = names{2};
P = jsondecode(fileread(fullfile(testDir, mid, 'pose.json')));
K = [load(fullfile(testDir, names{1}, 'key.mat')), load(fullfile(testDir, names{3}, 'key.mat'))];
K(1).w = 1 - P.warp_u; K(2).w = P.warp_u;
pad = round([1280 800] / 40);
tg = struct('from', P.camera_from_m(:)', 'to', P.camera_to_m(:)', 'up', P.camera_up(:)', 'f', K(1).f, ...
    'size', [800 1280] + 2 * pad([2 1]));
t = tic; [Sw, info] = s2r.reprojectMono(K, tg); tWarp = toc(t);
crop = @(S, e) double(S(e + 1:end - e, e + 1:end - e));
R1 = load(fullfile(testDir, 'ref1', mid, 'key.mat')); R2 = load(fullfile(testDir, 'ref2', mid, 'key.mat'));
e = (size(R1.S, 1) - size(Sw, 1)) / 2;
S1 = crop(R1.S, e); S2 = crop(R2.S, e); Z1 = crop(R1.Z, e);

% regions: payload disc (ring centre +- 0.15 m at its depth) and grass annulus
Rt = camR(tg.from, tg.to, tg.up);
c3 = [P.payload_at_m(:)', P.ring_z_m + P.lift_m];
pc = (c3 - tg.from) * Rt';
cc = tg.f * pc(1) / pc(3) + tg.size(2) / 2 + 0.5; rc = tg.f * pc(2) / pc(3) + tg.size(1) / 2 + 0.5;
rpx = tg.f * 0.15 / pc(3);
[xx, yy] = meshgrid(1:tg.size(2), 1:tg.size(1));
dd = hypot(xx - cc, yy - rc);
reg = {true(size(dd)), dd < rpx, dd >= 1.2 * rpx & dd < 3 * rpx};
regName = {'frame', 'payload', 'grass ring'};
fprintf('\n%s: height %.2f m, warp u %.2f, %.1f s; both %.4f one %.4f (disagree %.4f) filled %.4f\n', ...
    testDir, P.height_m, P.warp_u, tWarp, info.both, info.one, info.disagree, info.filled);
fprintf('signal rel. diff vs ref1 (rms / mean bias), %% of mean signal:\n');
fprintf('%-11s %16s %16s %8s\n', 'region', 'warp', 'ref2 (floor)', 'x floor');
for j = 1:3
    m = reg{j}; mu = mean(S1(m));
    dw = Sw(m) - S1(m); d2 = S2(m) - S1(m);
    fprintf('%-11s %7.3f / %+6.3f %7.3f / %+6.3f %8.2f\n', regName{j}, 100 * rms(dw) / mu, 100 * mean(dw) / mu, ...
        100 * rms(d2) / mu, 100 * mean(d2) / mu, rms(dw) / rms(d2));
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
% difference images (x8 around mid-grey) for the eye
imwrite(uint8(128 + 8 * d1), fullfile(outDir, 'diff_warp_ref1_x8.png'));
imwrite(uint8(128 + 8 * d2), fullfile(outDir, 'diff_ref2_ref1_x8.png'));
fprintf('payload centre (pinhole, overscan grid) %.1f, %.1f; radius %.1f px\n', cc, rc, rpx);
end

function R = camR(frm, to, up)
z = to - frm; z = z / norm(z);
y = -(up - dot(up, z) * z); y = y / norm(y);
R = [cross(y, z); y; z];
end
