function [S, bandW, wave] = readMonoEXR(exrFile, radianceScale, pre, varargin)
% s2r.readMonoEXR - the OV9281's QE-weighted signal straight from a pbrt radiance EXR, one band at a
% time: S = radianceScale * sum_b photons_b * QE_b * band width (s2r.twinRender 'mono'), without
% holding the band cube in double (a 2x supersampled keyframe's 61-band cube is ~3 GB in double).
%   bandW: S's sum per band (weights the per-band blur), wave: band centres (nm).
% Same steps as s2r.readRadianceEXR (Energy2Quanta per band) + twinRender's mono collapse.
%
% pre (optional): the file's radiance bands already read by s2r.readMonoEXR('read', exrFile), e.g. on a
% background thread while the previous frame was in the camera stage (s2r.frameAsync 'ahead').
%
% The band loop on the background thread (2026-12-19). S is element by element, so its bits do not depend
% on the thread. bandW is 61 sums, whose last bits depend on how MATLAB splits a sum over its threads: on
% a backgroundPool thread of R2026b that split is the main thread's. What that rests on
% (docs/performance.md, "Camera stage: background steps"): a MEASURED property of this MATLAB release, not
% a documented one. The number of computation threads is one setting for the whole MATLAB process
% (maxNumCompThreads reads the same on a pool thread, and follows the main thread's when that is changed),
% and a sum's bits follow that setting and the data, not the thread that asks or the load beside it.
% So it is checked while it is used:
%   k   = s2r.readMonoEXR('consts', radianceScale)           main thread: each band's factor, as below
%   pre = s2r.readMonoEXR('read', exrFile, k, keepBands, j)  any thread: bands read AND the loop run
%   [S, bandW, wave] = s2r.readMonoEXR(exrFile, radianceScale, pre)
% returns pre's S and bandW, after two checks:
%   - every frame: pre carries ONE band's plane (band mod(j - 1, bands) + 1, j = the frame's number in
%     the job, so the band changes from frame to frame); its sum is taken again here and compared;
%   - when pre carries all bands (keepBands: s2r.frameAsync asks for them on the job's first frame and
%     every S2R_BAND_CHECK-th, default 16; 1 = every frame), the whole loop is run again here and S and
%     all sums are compared.
% Both bit for bit. On a difference this thread's result is used (the file is read again if needed), a
% warning is printed and the rest of the MATLAB session runs the loop here. S2R_BAND_ASYNC=0: always here.
%   c = s2r.readMonoEXR('stats')   this session's counts: frames, fromThread, oneBand, checked, mismatch
%
% Speed (2026-12-19, same bits): exrread decompresses the whole file on every call, so a frame of normal
% size is read in ONE call (0.9 -> 0.4 s per frame) and the band loop walks the single-precision cube
% exactly as before. Above cubeLimit bytes (2x keyframes: 1.1 GB in single) the bands are read 16 at a time
% as before.
persistent C mainOnly
if isempty(C), C = struct('frames', 0, 'fromThread', 0, 'oneBand', 0, 'checked', 0, 'mismatch', 0); mainOnly = false; end
if ischar(exrFile) || isstring(exrFile)
    switch char(exrFile)
        case 'read'                                       % s2r.readMonoEXR('read', file[, consts, keepBands, j]) -> pre
            if nargin >= 3
                keep = nargin >= 4 && varargin{1};
                j = 1; if nargin >= 5, j = varargin{2}; end
                S = readBands(radianceScale, pre, keep, j);
            else
                S = readBands(radianceScale, [], true, 1);
            end
            return
        case 'consts'                                     % main thread only (ISETCam)
            S = struct('rs', radianceScale, 'c31', bandFactors(31, radianceScale), 'c61', bandFactors(61, radianceScale));
            return
        case 'stats'
            S = C; S.threadOff = mainOnly || strcmp(getenv('S2R_BAND_ASYNC'), '0');
            return
    end
end
C.frames = C.frames + 1;
if nargin < 3 || isempty(pre) || ~isstruct(pre) || ~strcmp(pre.file, exrFile)
    pre = readBands(exrFile, [], true, 1);
end
rad = pre.rad;
n = numel(rad);
wave = 400:10:(400 + 10 * (n - 1));
c = bandFactors(n, radianceScale);
hasS = isfield(pre, 'S') && ~isempty(pre.S);
fromThread = hasS && ~mainOnly && ~strcmp(getenv('S2R_BAND_ASYNC'), '0') && isequal(pre.rs, radianceScale) && isequal(pre.c, c);
if hasS && ~fromThread && isempty(pre.E)
    pre = readBands(exrFile, [], true, 1);                % a thread result that is not to be used, without its bands
end
if fromThread && isempty(pre.E)
    same = true;
    if isfield(pre, 'oneE') && ~isempty(pre.oneE)         % one band's sum taken again here, every frame
        b = pre.oneBand;
        ph = double(pre.oneE) * c(b);
        same = isequal(sum(ph(:)), pre.bandW(b));
        C.oneBand = C.oneBand + 1;
    end
    if same
        S = pre.S; bandW = pre.bandW; C.fromThread = C.fromThread + 1;
        return
    end
    C.mismatch = C.mismatch + 1; mainOnly = true; fromThread = false;
    warning('s2r:readMonoEXR', ['the sum of band %d of %s differs between the background thread and this one. ', ...
        'Reading the file again and using this thread''s sums, here and for the rest of this session. ', ...
        'Please report this frame.'], pre.oneBand, exrFile);
    pre = readBands(exrFile, [], true, 1);
end
if ~isempty(pre.E)                                        % single, H x W x n: the whole file in one read
    [S, bandW] = bandLoop(pre.E, c);
    if fromThread
        C.checked = C.checked + 1;
        if isequal(S, pre.S) && isequal(bandW, pre.bandW)
            C.fromThread = C.fromThread + 1;
        else
            C.mismatch = C.mismatch + 1; mainOnly = true;
            warning('s2r:readMonoEXR', ['the band sums of %s differ between the background thread and this one ', ...
                '(S equal %d, %d of %d band sums differ). Using this thread''s, here and for the rest of this session. ', ...
                'Please report this frame.'], exrFile, isequal(S, pre.S), nnz(bandW ~= pre.bandW), n);
        end
    end
    return
end
clear pre
S = 0; bandW = zeros(n, 1);
chunk = 16;                % exrread decompresses the file once per call: read bands 16 at a time
for b0 = 1:chunk:n
    bs = b0:min(b0 + chunk - 1, n);
    E = exrread(exrFile, Channels = string(rad(bs)'));   % single, H x W x numel(bs)
    for j = 1:numel(bs)
        b = bs(j);
        ph = double(E(:, :, j)) * c(b);
        bandW(b) = sum(ph(:));
        S = S + ph;
    end
    clear E
end
end

function [S, bandW] = bandLoop(E, c)
% S = sum over the bands of photons x QE x band width x radiance scale, and each band's sum. The same
% code on either thread.
n = size(E, 3);
S = 0; bandW = zeros(n, 1);
for b = 1:n
    ph = double(E(:, :, b)) * c(b);
    bandW(b) = sum(ph(:));
    S = S + ph;
end
end

function c = bandFactors(n, radianceScale)
% each band's factor on the EXR's radiance: Energy2Quanta x radiance scale x (QE x band width)
wave = 400:10:(400 + 10 * (n - 1));
wq = qeTimesWidth(wave);                                  % QE x band width
% Energy2Quanta's formula, written out: on a 2-D plane with one wavelength it pops an errordlg
% ("row length equal to numWave") although the result is right
e2q = 1e-9 * wave / (vcConstants('h') * vcConstants('c'));
c = zeros(1, n);
for b = 1:n, c(b) = e2q(b) * radianceScale * wq(b); end
end

function pre = readBands(exrFile, k, keep, j)
% The file's radiance channel names and, when the cube is small enough, all bands in one exrread call.
% With k (s2r.readMonoEXR 'consts') also the band loop; the bands themselves are then returned only when
% keep is set, otherwise one band's plane (which one: by j) for the main thread's every-frame check.
% No ISETCam call: safe on a backgroundPool thread (s2r.frameAsync 'ahead').
cubeLimit = 600e6;                                        % bytes in single; a 1344x840x61 frame is 275e6
info = exrinfo(exrFile);
names = info.ChannelInfo.Properties.RowNames;
rad = sort(names(startsWith(names, 'Radiance.C')));
n = numel(rad);
if ~ismember(n, [31 61])
    error('s2r.readMonoEXR: %d radiance channels in %s (expected 31 or 61)', n, exrFile);
end
pre = struct('file', exrFile, 'rad', {rad}, 'E', []);
dw = double(info.DataWindow);                             % [xmin ymin xmax ymax]
if 4 * (dw(3) - dw(1) + 1) * (dw(4) - dw(2) + 1) * n <= cubeLimit
    pre.E = exrread(exrFile, Channels = string(rad'));
    if ~isempty(k)
        pre.rs = k.rs; pre.c = k.(sprintf('c%d', n));
        [pre.S, pre.bandW] = bandLoop(pre.E, pre.c);
        if ~keep
            pre.oneBand = mod(j - 1, n) + 1;
            pre.oneE = pre.E(:, :, pre.oneBand);
            pre.E = [];
        end
    end
end
end

function wq = qeTimesWidth(wave)
% QE x band width of the sensor model; it depends only on the band centres (s2r.ov9281Sensor reads no
% file), so it is built once per band count and MATLAB session instead of once per frame.
persistent cache
if isempty(cache), cache = containers.Map('KeyType', 'double', 'ValueType', 'any'); end
n = numel(wave);
if ~isKey(cache, n)
    S0 = s2r.ov9281Sensor('gain', 0, 'wave', wave);
    cache(n) = sensorGet(S0, 'spectral qe') * (wave(2) - wave(1));
end
wq = cache(n);
end
