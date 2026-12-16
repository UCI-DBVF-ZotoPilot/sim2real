function monoae()
% Auto-exposure path (exposure_s empty) with mono off and on: solved exposure and DN must agree.
k = fileparts(mfilename('fullpath'));
pose = jsondecode(fileread([getenv('USERPROFILE') '/projects/dbvf_studies/tracking_tests/frame_following/renders/descent_A7/f0009/pose.json']));
s2r.isetInit();
sceneFile = [getenv('USERPROFILE') '/projects/dbvf_studies/sim2real/work/scenes/payload_grass/payload_grass.pbrt'];
e = zeros(1, 2); dn = cell(1, 2);
for m = 0:1
    thisR = piRead(sceneFile, 'exporter', 'Copy');
    rng(1);
    T = s2r.twinRender(thisR, fullfile(k, 'grass', sprintf('ae_mono%d', m)), 'W', 1280, 'H', 800, ...
        'spp', 128, 'distance_m', pose.height_m - pose.ring_z_m - pose.lift_m, 'meanLuminance', -1, ...
        'radianceScale', pose.radiance_scale, 'mono', logical(m), 'exr', fullfile(k, 'grass', 'gpu_ref.exr'));
    e(m + 1) = T.exposure_s; dn{m + 1} = double(T.dn);
end
fprintf('AE exposure: 61-band %.4f ms (pose.json %.4f), mono %.4f ms, ratio %.5f; DN mean %.2f vs %.2f\n', ...
    e * 1e3, pose.exposure_s * 1e3, e(2) / e(1), mean(dn{1}(:)), mean(dn{2}(:)));
end
