function dncmp(tags)
% dncmp - push each grass EXR (grass/gpu_<tag>.exr) through s2r.twinRender's camera stage with the
% f0009 pose's radiance scale and exposure fixed and the same sensor-noise seed, write
% grass/dn_<tag>/2_sensor_dn.png and 3_mjpeg.png, and compare DN against ref (noise floor: ref2).
% tags: cellstr, first two must be 'ref' and 'ref2'.
k = fileparts(mfilename('fullpath'));
pose = jsondecode(fileread([getenv('USERPROFILE') '/projects/dbvf_studies/tracking_tests/frame_following/renders/descent_A7/f0009/pose.json']));
s2r.isetInit();
% the engine's unpadded scene (as renderPayloadPoses reads it): twinRender derives the overscan from
% its fov; the frozen copy in scene/ already carries the overscan film, so only the EXRs come from it
sceneFile = [getenv('USERPROFILE') '/projects/dbvf_studies/sim2real/work/scenes/payload_grass/payload_grass.pbrt'];
dn = cell(size(tags));
for i = 1:numel(tags)
    thisR = piRead(sceneFile, 'exporter', 'Copy');
    out = fullfile(k, 'grass', ['dn_' tags{i}]);
    rng(1);                                               % same sensor noise realisation for every tag
    T = s2r.twinRender(thisR, out, 'W', 1280, 'H', 800, 'spp', 128, ...
        'distance_m', pose.height_m - pose.ring_z_m - pose.lift_m, 'meanLuminance', -1, ...
        'radianceScale', pose.radiance_scale, 'exposure_s', pose.exposure_s, ...
        'exr', fullfile(k, 'grass', ['gpu_' tags{i} '.exr']));
    s2r.mjpegStage(fullfile(out, '2_sensor_dn.png'));
    dn{i} = double(T.dn);
end
r = dn{1}; floorRms = rms(dn{2}(:) - r(:));
fprintf('\n%-8s %10s %12s %12s %10s\n', 'tag', 'mean DN', 'mean diff', 'rms diff', 'x floor');
for i = 1:numel(tags)
    dd = dn{i}(:) - r(:);
    fprintf('%-8s %10.2f %+12.3f %12.3f %10.2f\n', tags{i}, mean(dn{i}(:)), mean(dd), rms(dd), rms(dd) / floorRms);
end
end
