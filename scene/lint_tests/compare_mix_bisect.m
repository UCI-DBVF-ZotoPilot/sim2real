% compare_mix_bisect.m - CPU vs GPU mean radiance at 550 nm (band 16) and 850 nm (band 46)
d = fullfile(fileparts(mfilename('fullpath')), 'mix_bisect');
for t = ["t1" "t2" "t8" "t9"]
    f = fullfile(d, t + "_cpu.exr");
    info = exrinfo(f); ch = info.ChannelInfo.Properties.RowNames; ch = ch(startsWith(ch, 'Radiance.C'));
    c = exrread(f, Channels = ch); g = exrread(fullfile(d, t + "_gpu.exr"), Channels = ch);
    fprintf('%s  550nm CPU %.4f GPU %.4f (%+.1f%%)   850nm CPU %.4f GPU %.4f (%+.1f%%)\n', t, ...
        mean(c(:, :, 16), 'all'), mean(g(:, :, 16), 'all'), 100 * (mean(g(:, :, 16), 'all') / mean(c(:, :, 16), 'all') - 1), ...
        mean(c(:, :, 46), 'all'), mean(g(:, :, 46), 'all'), 100 * (mean(g(:, :, 46), 'all') / mean(c(:, :, 46), 'all') - 1));
end
