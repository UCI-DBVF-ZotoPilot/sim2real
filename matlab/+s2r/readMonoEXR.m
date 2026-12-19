function [S, bandW, wave] = readMonoEXR(exrFile, radianceScale, pre)
% s2r.readMonoEXR - the OV9281's QE-weighted signal straight from a pbrt radiance EXR, one band at a
% time: S = radianceScale * sum_b photons_b * QE_b * band width (s2r.twinRender 'mono'), without
% holding the band cube in double (a 2x supersampled keyframe's 61-band cube is ~3 GB in double).
%   bandW: S's sum per band (weights the per-band blur), wave: band centres (nm).
% Same steps as s2r.readRadianceEXR (Energy2Quanta per band) + twinRender's mono collapse.
%
% pre (optional): the file's radiance bands already read by s2r.readMonoEXR('read', exrFile), e.g. on a
% background thread while the previous frame was in the camera stage (s2r.frameAsync 'ahead'). The sums
% below always run here, on the caller's thread: their last bits depend on MATLAB's thread count.
%
% Speed (2026-12-19, same bits): exrread decompresses the whole file on every call, so a frame of normal
% size is read in ONE call (0.9 -> 0.4 s per frame) and the band loop walks the single-precision cube
% exactly as before. Above cubeLimit bytes (2x keyframes: 1.1 GB in single) the bands are read 16 at a time
% as before.
if nargin == 2 && (ischar(exrFile) || isstring(exrFile)) && strcmp(exrFile, 'read')
    S = readBands(radianceScale);                         % s2r.readMonoEXR('read', file) -> pre
    return
end
if nargin < 3 || isempty(pre) || ~isstruct(pre) || ~strcmp(pre.file, exrFile)
    pre = readBands(exrFile);
end
rad = pre.rad;
n = numel(rad);
wave = 400:10:(400 + 10 * (n - 1));
wq = qeTimesWidth(wave);                                  % QE x band width
% Energy2Quanta's formula, written out: on a 2-D plane with one wavelength it pops an errordlg
% ("row length equal to numWave") although the result is right
e2q = 1e-9 * wave / (vcConstants('h') * vcConstants('c'));
S = 0; bandW = zeros(n, 1);
if ~isempty(pre.E)
    E = pre.E; clear pre                                  % single, H x W x n: the whole file in one read
    for b = 1:n
        ph = double(E(:, :, b)) * (e2q(b) * radianceScale * wq(b));
        bandW(b) = sum(ph(:));
        S = S + ph;
    end
    return
end
chunk = 16;                % exrread decompresses the file once per call: read bands 16 at a time
for b0 = 1:chunk:n
    bs = b0:min(b0 + chunk - 1, n);
    E = exrread(exrFile, Channels = string(rad(bs)'));   % single, H x W x numel(bs)
    for j = 1:numel(bs)
        b = bs(j);
        ph = double(E(:, :, j)) * (e2q(b) * radianceScale * wq(b));
        bandW(b) = sum(ph(:));
        S = S + ph;
    end
    clear E
end
end

function pre = readBands(exrFile)
% The file's radiance channel names and, when the cube is small enough, all bands in one exrread call.
% No arithmetic: safe on any thread (s2r.frameAsync 'ahead').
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
