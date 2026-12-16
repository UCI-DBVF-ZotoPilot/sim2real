function monocmp(tags)
% monocmp - camera stage on grass/gpu_<tag>.exr with mono=false and mono=true (same exposure, radiance
% scale and noise seed): time per path and the DN difference (mean, rms, max), plus the noise-free
% difference (sensor noise off is not exposed by twinRender, so compare against the ref/ref2 floor).
k = fileparts(mfilename('fullpath'));
pose = jsondecode(fileread([getenv('USERPROFILE') '/projects/dbvf_studies/tracking_tests/frame_following/renders/descent_A7/f0009/pose.json']));
s2r.isetInit();
sceneFile = [getenv('USERPROFILE') '/projects/dbvf_studies/sim2real/work/scenes/payload_grass/payload_grass.pbrt'];
fprintf('\n%-6s %8s %8s %10s %10s %8s\n', 'tag', 't61 s', 'tmono s', 'mean diff', 'rms diff', 'max');
for i = 1:numel(tags)
    dn = cell(1, 2); tt = zeros(1, 2);
    for m = 0:1
        thisR = piRead(sceneFile, 'exporter', 'Copy');
        out = fullfile(k, 'grass', sprintf('mono%d_%s', m, tags{i}));
        rng(1);
        t = tic;
        T = s2r.twinRender(thisR, out, 'W', 1280, 'H', 800, 'spp', 128, ...
            'distance_m', pose.height_m - pose.ring_z_m - pose.lift_m, 'meanLuminance', -1, ...
            'radianceScale', pose.radiance_scale, 'exposure_s', pose.exposure_s, 'mono', logical(m), ...
            'exr', fullfile(k, 'grass', ['gpu_' tags{i} '.exr']));
        tt(m + 1) = toc(t);
        s2r.mjpegStage(fullfile(out, '2_sensor_dn.png'));
        dn{m + 1} = double(T.dn);
    end
    d = dn{2}(:) - dn{1}(:);
    fprintf('%-6s %8.1f %8.1f %+10.3f %10.3f %8.0f\n', tags{i}, tt(1), tt(2), mean(d), rms(d), max(abs(d)));
end
end
