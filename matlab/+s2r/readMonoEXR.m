function [S, bandW, wave] = readMonoEXR(exrFile, radianceScale)
% s2r.readMonoEXR - the OV9281's QE-weighted signal straight from a pbrt radiance EXR, one band at a
% time: S = radianceScale * sum_b photons_b * QE_b * band width (s2r.twinRender 'mono'), without
% holding the band cube (a 2x supersampled keyframe's 61-band cube is ~3 GB in double).
%   bandW: S's sum per band (weights the per-band blur), wave: band centres (nm).
% Same steps as s2r.readRadianceEXR (Energy2Quanta per band) + twinRender's mono collapse.
info = exrinfo(exrFile);
names = info.ChannelInfo.Properties.RowNames;
rad = sort(names(startsWith(names, 'Radiance.C')));
n = numel(rad);
if ~ismember(n, [31 61])
    error('s2r.readMonoEXR: %d radiance channels in %s (expected 31 or 61)', n, exrFile);
end
wave = 400:10:(400 + 10 * (n - 1));
S0 = s2r.ov9281Sensor('gain', 0, 'wave', wave);
wq = sensorGet(S0, 'spectral qe') * (wave(2) - wave(1));  % QE x band width
% Energy2Quanta's formula, written out: on a 2-D plane with one wavelength it pops an errordlg
% ("row length equal to numWave") although the result is right
e2q = 1e-9 * wave / (vcConstants('h') * vcConstants('c'));
S = 0; bandW = zeros(n, 1);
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
