function [t, st] = aeExposure(rate, sN, zN, sPerE, sClip, p, target)
% s2r.aeExposure - the camera's auto-exposure for s2r.twinRender: the exposure time at which the power
% mean (mean z^p)^(1/p) of the noise-free output frame equals target (measured: p 2.5, 126 DN).
%
%   t = s2r.aeExposure(rate, sN, zN, sPerE, sClip, p, target)
%
% rate: electrons per second per pixel; sN, zN: tone-curve nodes (z = f(s)); sPerE: electrons -> s;
% sClip: where s clips.
%
% THE DEFINITION is the bisection twinRender has always run ('bisect' below): 50 steps in x = log t on
% [log 1e-7, log 1], each comparing the full-frame power mean pm(exp(mid)) with target; t is
% exp((lo + hi) / 2). t depends only on those 50 yes/no outcomes.
%
% The default ('replay', 2026-12-19) returns the SAME t, bit for bit, with about 19 full-frame
% evaluations instead of 50:
%   1. find the crossing xr (bisection on a pixel subsample, then a secant search on the full frame);
%   2. certify it with the same pm: pm(exp(a)) < target - K and pm(exp(b)) >= target + K, for
%      a = xr - d, b = xr + d;
%   3. replay the same 50 midpoints with the same arithmetic. A midpoint <= a goes low and one >= b goes
%      high without evaluation; a midpoint inside (a, b) is evaluated with the same pm as the bisection.
% Step 3 is exact under two conditions, both checked or measured:
%   - the true power mean does not fall as t rises: the tone curve's nodes rise strictly (checked here on
%     every call) and every rate is finite and >= 0 (checked here);
%   - pm's rounding error is below K / 2. K is 16384 units in the last place of target (2.3e-10 DN at
%     126). Measured on 1280x800 frames with 24 threads against a compensated sum: 0 to 4 units on
%     ordinary frames, 85 on a frame of near-equal values (mx_aefuzz, 2026-12-19).
% Anything else (no crossing found, a flat or NaN curve, a gap below K even after widening) runs the
% bisection itself, so the result is today's in every case.
%
% Environment:
%   S2R_AE        'replay' (default) or 'bisect'
%   S2R_AE_CHECK  N: also run the bisection on the 1st call and every Nth after it and compare (default 16;
%                 1 = every call, 0 = never). On a difference: the bisection's value is used, a warning is
%                 printed, and this MATLAB session stays on the bisection.
% st: evaluation counts (nSearch, nCert, nReplay), fallback, checked, mismatch.
%
%   c = s2r.aeExposure('stats')   this session's counts so far: calls, replay (result from the replay),
%                                 fallback (replay not certified: bisection), forced (S2R_AE=bisect, or after
%                                 a mismatch), checked (replay compared with the bisection), mismatch.
%   s2r.aeExposure('newjob')      the next call counts as the first again, so the S2R_AE_CHECK rhythm of a
%                                 job is the same whether MATLAB was started for it or not (s2r.renderJobs).
%                                 After a mismatch the session stays on the bisection all the same.
persistent nCall bisectOnly C
if isempty(nCall)
    nCall = 0; bisectOnly = false;
    C = struct('calls', 0, 'replay', 0, 'fallback', 0, 'forced', 0, 'checked', 0, 'mismatch', 0);
end
if ischar(rate) || isstring(rate)
    t = C; st = [];
    switch char(rate)
        case 'stats'
        case 'newjob'                                     % s2r.renderJobs: the next call is a job's first again
            nCall = 0;
        otherwise
            error('s2r:aeExposure', 'unknown command %s', rate);
    end
    return
end
nCall = nCall + 1; C.calls = C.calls + 1;
r = rate(:);
zOf = @(t) interp1(sN, zN, min(r * t * sPerE, sClip), 'linear');   % twinRender's expressions, unchanged
pm = @(t) mean(zOf(t) .^ p) ^ (1 / p);
st = struct('nSearch', 0, 'nCert', 0, 'nReplay', 0, 'fallback', false, 'checked', false, 'mismatch', false);
if bisectOnly || strcmpi(getenv('S2R_AE'), 'bisect')
    [t, st.nReplay] = bisect(pm, target); st.fallback = true;
    C.forced = C.forced + 1;
    return
end
[t, st] = replay(pm, r, sN, zN, sPerE, sClip, p, target, st);
if st.fallback, C.fallback = C.fallback + 1; else, C.replay = C.replay + 1; end
every = str2double(getenv('S2R_AE_CHECK')); if isnan(every), every = 16; end
if ~st.fallback && every > 0 && mod(nCall - 1, every) == 0
    st.checked = true; C.checked = C.checked + 1;
    t0 = bisect(pm, target);
    if ~isequal(t, t0)
        st.mismatch = true; bisectOnly = true; C.mismatch = C.mismatch + 1;
        warning('s2r:aeExposure', ['auto-exposure replay gave %.17g s, the bisection %.17g s (call %d). Using the ', ...
            'bisection''s value and the bisection for the rest of this session. Please report this frame.'], t, t0, nCall);
        t = t0;
    end
end
end

function [t, nEval] = bisect(pm, target)
% the definition (s2r.twinRender until 2026-12-19, unchanged)
lo = log(1e-7); hi = log(1); nEval = 0;
for k = 1:50
    mid = (lo + hi) / 2;
    if pm(exp(mid)) < target, lo = mid; else, hi = mid; end
    nEval = nEval + 1;
end
t = exp((lo + hi) / 2);
end

function [t, st] = replay(pm, r, sN, zN, sPerE, sClip, p, target, st)
lo0 = log(1e-7); hi0 = log(1);
ok = isscalar(target) && isfinite(target) && isscalar(p) && p > 0 && sPerE > 0 && ...
    all(diff(sN) > 0) && all(diff(zN) > 0) && all(isfinite(r)) && all(r >= 0);
xr = NaN;
if ok
    % 1. start from the bisection on a subsample (cheap, approximate), then a secant search on the full
    % frame. Nothing here decides the result: it only proposes xr.
    rs = r(1:257:end);
    zs = @(t) interp1(sN, zN, min(rs * t * sPerE, sClip), 'linear');
    lo = lo0; hi = hi0;
    for k = 1:40
        mid = (lo + hi) / 2;
        if mean(zs(exp(mid)) .^ p) ^ (1 / p) < target, lo = mid; else, hi = mid; end
    end
    x0 = (lo + hi) / 2;
    g = @(x) pm(exp(x)) - target;
    xa = x0; ga = g(xa);
    xb = x0 + 1e-3 * sign(-ga + (ga == 0)); gb = g(xb); st.nSearch = 2;
    ok = false;
    for it = 1:8
        if ~(gb ~= ga), break; end                        % flat or NaN
        xc = xb - gb * (xb - xa) / (gb - ga);
        if ~isfinite(xc) || xc <= lo0 || xc >= hi0, break; end
        step = abs(xc - xb);
        xa = xb; ga = gb; xb = xc;
        if step < 1e-13, ok = true; break; end            % the last evaluated point was within 1e-13 of this one
        gb = g(xb); st.nSearch = st.nSearch + 1;
    end
    xr = xb;
end
if ok
    % 2. certify by value: both ends at least K away from target, on the right sides
    K = 16384 * eps(target);
    d = 1.6e-11; ok = false;
    for w = 1:4
        a = xr - d; b = xr + d;
        pa = pm(exp(a)); pb = pm(exp(b)); st.nCert = st.nCert + 2;
        if pa < target - K && pb >= target + K, ok = true; break; end
        if ~(pa < target && pb >= target), break; end     % the crossing is not inside: bisection
        d = d * 8;                                        % inside but too flat: widen
    end
    ok = ok && a > lo0 && b < hi0;
end
if ~ok
    st.fallback = true;
    [t, n] = bisect(pm, target); st.nReplay = st.nReplay + n;
    return
end
% 3. replay the bisection's 50 steps
lo = lo0; hi = hi0;
for k = 1:50
    mid = (lo + hi) / 2;
    if mid <= a
        lo = mid;
    elseif mid >= b
        hi = mid;
    else
        st.nReplay = st.nReplay + 1;
        if pm(exp(mid)) < target, lo = mid; else, hi = mid; end
    end
end
t = exp((lo + hi) / 2);
end
