function check_renderer(outDir)
% check_renderer - render one fixed frame with this machine's pbrt and compare it with the reference.
%
% The reference (reference/) is the DBVF laptop's production K16 build (build_nir_k16, RTX 5080 Laptop,
% driver 621.47), 2026-12-15. A fresh build from renderer/pbrt-win/patches on that laptop matched it
% exactly: 61-band radiance identical in all 68,866,560 values, every camera image pixel-identical.
%
%   check_renderer()                 % renders into work/renderer_check (needs the GPU, ~1 min)
%   check_renderer('C:\some\folder')
%
% Verdicts:
%   IDENTICAL  bit-exact radiance: same build and GPU behaviour.
%   CLOSE      every per-band mean within 0.5%: same physics with different sampling noise (e.g. another
%              GPU model). Fine for sweeps; note it in reports. Full-image run-to-run noise on the reference
%              is relative L1 1.43e-3 (docs/performance.md); the sensor DN difference is printed for the record.
%   DIFFERENT  stop: wrong build, flags or CUDA/OptiX. A broken band normalisation shows up as ~3.8x
%              errors here. See renderer/SETUP_WINDOWS_GPU.md.
% Uses the normal safety gates (s2r.renderLocal). Set PBRT_DEVICE=gpu, PBRT_MAX_SAMPLES=327680 and
% S2R_LINT_LAMBDA_PER_RAY=16 before starting MATLAB, as for sweeps.
here = fileparts(mfilename('fullpath'));
root = fileparts(fileparts(here));
if nargin < 1, outDir = fullfile(root, 'work', 'renderer_check'); end
ref = jsondecode(fileread(fullfile(here, 'reference', 'radiance_stats.json')));
s2r.renderPayloadPoses(fullfile(here, 'frame.csv'), outDir, 'Rings', '0.055:0.075,0.095:0.125,0.130:0.148@k7', ...
    'Floor', '0.010:0.025', 'Sun', [57.323 176.728 103569], 'KeepExr', true);
f = fullfile(outDir, 'f0000');
r = s2r.readRadianceEXR(fullfile(f, 'radiance.exr'));
P = r.data.photons;
bandMean = squeeze(mean(mean(P, 1), 2));
rel = abs(bandMean(:) - ref.band_mean(:)) ./ ref.band_mean(:);
x = double(imread(fullfile(f, '2_sensor_dn.png'))); y = double(imread(fullfile(here, 'reference', '2_sensor_dn.png')));
dnRms = sqrt(mean((x(:) - y(:)).^2));
same = isequal(size(P), ref.size(:)') && strcmp(radianceHash(P), ref.sha256_photons);
fprintf('\n[renderer check] radiance %s; per-band mean max rel diff %.3g%% (band %d nm); sensor DN rms diff %.3g\n', ...
    mat2str(size(P)), 100*max(rel), ref.wave_nm(find(rel == max(rel), 1)), dnRms);
if same
    fprintf('[renderer check] IDENTICAL to the reference (bit-exact 61-band radiance)\n');
elseif max(rel) < 0.005
    fprintf('[renderer check] CLOSE: same physics, different noise (another GPU/driver). OK for sweeps; note it in reports.\n');
else
    fprintf('[renderer check] DIFFERENT: do not run sweeps. Check the build (tree hash, flags) and renderer/SETUP_WINDOWS_GPU.md.\n');
end
end

function h = radianceHash(P)
md = java.security.MessageDigest.getInstance('SHA-256');
md.update(typecast(single(P(:)), 'uint8'));
h = lower(reshape(dec2hex(typecast(md.digest(), 'uint8'))', 1, []));
end
