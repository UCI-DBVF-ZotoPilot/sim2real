function kcmp(ref, ref2, tests)
% kcmp - compare test EXRs (fewer wavelengths per ray) against two reference renders (61).
%   ref, ref2: two independent renders of the same scene with the reference build (noise floor)
%   tests: cellstr of test EXRs
% Reports, for the OV9281 mono signal M = sum_b QE(l_b) * l_b * L_b (photon-weighted, the
% quantity the sensor integrates) and per band:
%   bias  = mean(test) / mean(ref) - 1        (ref2 gives the same number for the reference)
%   noise = per-pixel noise of test relative to ref's own noise, from
%           var(test - ref) = v_test + v_ref and var(ref2 - ref) = 2 v_ref.
qeW = [400 500 600 700 800 850 900 940 1000];
qeV = [0.35 0.55 0.58 0.52 0.42 0.36 0.27 0.18 0.08];   % s2r.ov9281Sensor
w = 400:10:1000;
qe = interp1(qeW, qeV, w, 'linear', 0) .* w;
R = load_bands(ref); R2 = load_bands(ref2);
Mr = mono(R, qe); Mr2 = mono(R2, qe);
vref = var(Mr2(:) - Mr(:)) / 2;
fprintf('%-28s %10s %10s %10s %12s %12s\n', 'file', 'M bias', 'noise x', 'band bias', 'worst band', 'M rel rms');
report('ref2 (61, 2nd run)', R2, Mr2);
for k = 1:numel(tests)
    T = load_bands(tests{k});
    report(tests{k}, T, mono(T, qe));
end

    function report(name, B, M)
        mb = mean(M(:)) / mean(Mr(:)) - 1;
        vt = var(M(:) - Mr(:)) - vref;
        nx = sqrt(max(vt, 0) / vref);
        bb = squeeze(mean(B, [1 2])) ./ squeeze(mean(R, [1 2])) - 1;
        [~, iw] = max(abs(bb));
        rr = sqrt(var(M(:) - Mr(:))) / mean(Mr(:));
        [~, nm] = fileparts(name);
        fprintf('%-28s %+10.2e %10.2f %10.2e %8d nm %+.1e %12.3e\n', nm, mb, nx, ...
            mean(abs(bb)), w(iw), bb(iw), rr);
    end
end

function B = load_bands(f)
info = exrinfo(f);
names = info.ChannelInfo.Properties.RowNames;
rad = sort(names(startsWith(names, 'Radiance.C')));
assert(numel(rad) == 61, '%s: %d radiance channels', f, numel(rad));
B = [];
for b = 1:61
    x = double(exrread(f, Channels=rad(b)));
    if isempty(B), B = zeros([size(x) 61]); end
    B(:, :, b) = x;
end
end

function M = mono(B, qe)
M = sum(B .* reshape(qe, 1, 1, []), 3);
end
