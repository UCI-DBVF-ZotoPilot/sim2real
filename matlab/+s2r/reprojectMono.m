function [S, info] = reprojectMono(keys, tgt, opts)
% s2r.reprojectMono - warp keyframe mono signals into another camera pose using their depth.
%
%   [S, info] = s2r.reprojectMono(keys, tgt)
%
% keys: struct array (1 or 2 keyframes) from s2r.twinRender 'saveKey' files, fields
%   S (Hk x Wk mono signal), Z (Hk x Wk camera-space depth, m), from, to, up (LookAt), f (px), and
%   w (blend weight, e.g. 1 - |t - t_k| / spacing).
% tgt: struct with from, to, up, f and size [Ht Wt] (the pinhole grid twinRender's warp expects).
% S: Ht x Wt signal. info: fractions of target pixels blended from both keys ('both'), taken from
% one key ('one'; of which 'disagree': both keys had a sample at different depths) and inpainted
% ('filled').
%
% Method, per keyframe (backward warp with a forward-splatted depth; Yang et al., ACM TOG 2011):
%   1. every keyframe pixel -> 3-D point (pinhole, z-depth, principal point at the grid centre),
%      projected into the target; the nearest target pixel keeps the smallest depth (z-buffer);
%      empty pixels (cracks under magnification) take the 2x2 neighbours' splat ('direct' = not).
%   2. every target pixel with that depth -> 3-D point -> the keyframe; signal there (opts.interp),
%      kept if the keyframe's depth agrees (bilinear or nearest) within tolRel*z + tolAbs.
% Then: keys whose depths agree are blended with their weights; where they disagree, a directly
% splatted key wins over a crack-filled one, else the nearer surface; holes are inpainted.
% A single z-buffer shared by both keys (opts.mode 'shared', the first version) biased grass at
% 2.2 m by +0.7%: the nearer of two noisy depths at blade edges picks the sunlit blade over the
% ground behind it (docs/speedup-plan.md).
% Cameras: PBRT LookAt + ISET3d's 'Scale -1 1 1', i.e. OpenCV axes (x right, y down, z forward),
% as s2r.eval.field.camera_pose. P.Z in the g-buffer EXR is this z.

arguments
    keys struct
    tgt struct
    % depth agreement: 1% + 5 cm blends across grass-blade depth noise (a tighter test biased the
    % 2.2 m grass by up to +1.5%) and still separates the payload top, 0.4 m above the ground
    opts.tolRel (1,1) double = 0.01
    opts.tolAbs (1,1) double = 0.05
    opts.interp (1,:) char = 'cubic'    % signal resampling; analytic test: 10x less error than linear
    opts.mode (1,:) char {mustBeMember(opts.mode, {'perkey', 'shared'})} = 'perkey'
    opts.disagree (1,:) char {mustBeMember(opts.disagree, {'pick', 'blend'})} = 'pick'  % both valid, depths differ
    opts.ss (1,1) double {mustBeInteger, mustBePositive} = 1  % warp on an ss x grid, then ss x ss means
end                                                           % (keys from twinRender 'keySS', f x ss)
if opts.ss > 1
    tgt.size = tgt.size * opts.ss; tgt.f = tgt.f * opts.ss;
end
% Known limit (keytest_2m): the payload's silhouette against the grass. Its pixels mix two depths
% 0.4 m apart, so at 2.2 m a ~2-3 px band around the rim is off by ~18% rms after the camera blur
% (floor 3%). Preferring the key off the edge, or not splatting edge pixels, did not help (the
% latter also drops grass-blade edges: 2-18% of the frame inpainted). Remedy: closer keyframes low.
Ht = tgt.size(1); Wt = tgt.size(2); n = Ht * Wt;
Rt = camR(tgt.from, tgt.to, tgt.up);
nK = numel(keys);
tol = @(z) opts.tolRel * z + opts.tolAbs;

% per key: target depth (own z-buffer) and whether it was splatted directly
D = inf(n, nK); direct = false(n, nK);
for k = 1:nK
    [D(:, k), direct(:, k)] = splatDepth(keys(k), Rt, tgt);
end
if strcmp(opts.mode, 'shared')                           % one z-buffer for all keys
    Dd = D; Dd(~direct) = Inf;
    dR = min(Dd, [], 2);                                 % direct splats first, then crack fills
    dA = min(D, [], 2);
    dR(isinf(dR)) = dA(isinf(dR));
    D = repmat(dR, 1, nK); direct = repmat(any(direct, 2), 1, nK);
end

% sample every key through its depth
s = nan(n, nK);
[cc, rr] = meshgrid(1:Wt, 1:Ht);
xn = (cc(:) - 0.5 - Wt / 2) / tgt.f; yn = (rr(:) - 0.5 - Ht / 2) / tgt.f;
for k = 1:nK
    K = keys(k);
    has = isfinite(D(:, k));
    Pw = [xn(has) .* D(has, k), yn(has) .* D(has, k), D(has, k)] * Rt + tgt.from(:)';
    [Hk, Wk] = size(K.Z);
    Pk = (Pw - K.from(:)') * camR(K.from, K.to, K.up)';
    ck = snapEdge(K.f * Pk(:, 1) ./ Pk(:, 3) + Wk / 2 + 0.5, Wk);
    rk = snapEdge(K.f * Pk(:, 2) ./ Pk(:, 3) + Hk / 2 + 0.5, Hk);
    v = interp2(double(K.S), ck, rk, opts.interp, NaN);
    zl = interp2(double(K.Z), ck, rk, 'linear', NaN);
    zn = interp2(double(K.Z), ck, rk, 'nearest', NaN);
    ok = abs(zl - Pk(:, 3)) < tol(Pk(:, 3)) | abs(zn - Pk(:, 3)) < tol(Pk(:, 3));
    v(~ok) = NaN;
    s(has, k) = v;
end

% combine
valid = ~isnan(s);
w = reshape([keys.w], 1, []);
S = nan(n, 1);
if nK == 1
    S(valid) = s(valid);
    both = false(n, 1); one = valid; disagree = false(n, 1);
else
    agree = all(valid, 2) & abs(D(:, 1) - D(:, 2)) < tol(min(D, [], 2));
    S(agree) = (s(agree, :) * w') / sum(w);
    disagree = all(valid, 2) & ~agree;
    pick = zeros(n, 1);
    pick(valid(:, 1) & ~valid(:, 2)) = 1;
    pick(valid(:, 2) & ~valid(:, 1)) = 2;
    dd = find(disagree);
    oneDirect = xor(direct(dd, 1), direct(dd, 2));
    pick(dd(oneDirect)) = 1 + direct(dd(oneDirect), 2);
    [~, nearer] = min(D(dd(~oneDirect), :), [], 2);
    pick(dd(~oneDirect)) = nearer;
    for k = 1:2
        m = pick == k; S(m) = s(m, k);
    end
    if strcmp(opts.disagree, 'blend')                    % both keys sampled validly: blend anyway
        S(disagree) = (s(disagree, :) * w') / sum(w);
    end
    both = agree; one = pick > 0;
end
S = reshape(S, Ht, Wt);
hole = isnan(S);
if any(hole(:))
    S0 = S; S0(hole) = 0;
    S = regionfill(S0, hole);
end
S = max(S, 0);                                           % cubic overshoot at edges
if opts.ss > 1                                           % 0.5 px box pixel filter: block means
    k = opts.ss;
    S = reshape(mean(reshape(S, k, Ht / k, k, Wt / k), [1 3]), Ht / k, Wt / k);
end
info = struct('both', nnz(both) / n, 'one', nnz(one) / n, 'disagree', nnz(disagree) / n, ...
    'filled', nnz(hole) / n);
end

function [d, direct] = splatDepth(K, Rt, tgt)
% the keyframe's points in the target: nearest-pixel z-buffer, cracks from the 2x2 neighbours
Ht = tgt.size(1); Wt = tgt.size(2);
[Hk, Wk] = size(K.Z);
[c, r] = meshgrid(1:Wk, 1:Hk);
Z = double(K.Z(:));
Pc = [(c(:) - 0.5 - Wk / 2) / K.f .* Z, (r(:) - 0.5 - Hk / 2) / K.f .* Z, Z];
Pt = (Pc * camR(K.from, K.to, K.up) + K.from(:)' - tgt.from(:)') * Rt';
zt = Pt(:, 3);
ct = tgt.f * Pt(:, 1) ./ zt + Wt / 2 + 0.5;
rt = tgt.f * Pt(:, 2) ./ zt + Ht / 2 + 0.5;
ok = zt > 0;
d = zbuf(round(ct), round(rt), zt, ok, Ht, Wt);
direct = isfinite(d);
for dc = [0 1]
    for dr = [0 1]
        dn = zbuf(floor(ct) + dc, floor(rt) + dr, zt, ok, Ht, Wt);
        d(~direct) = min(d(~direct), dn(~direct));
    end
end
end

function d = zbuf(ci, ri, z, ok, Ht, Wt)
in = ok & ci >= 1 & ci <= Wt & ri >= 1 & ri <= Ht;
d = accumarray(sub2ind([Ht Wt], ri(in), ci(in)), z(in), [Ht * Wt 1], @min, Inf);
end

function q = snapEdge(q, n)
q(q < 1 & q > 1 - 1e-3) = 1;
q(q > n & q < n + 1e-3) = n;
end

function R = camR(frm, to, up)
% world -> camera rotation, rows x, y, z (s2r.eval.field.camera_pose)
z = to(:)' - frm(:)'; z = z / norm(z);
y = -(up(:)' - dot(up(:)', z) * z); y = y / norm(y);
x = cross(y, z);
R = [x; y; z];
end
