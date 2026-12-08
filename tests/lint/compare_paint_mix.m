% compare_paint_mix.m - GPU vs CPU for scene/lint_tests/paint_mix (nested paint mix materials)
d = fullfile(fileparts(mfilename('fullpath')), 'paint_mix');
info = exrinfo(fullfile(d, 'out_cpu.exr'));
ch = info.ChannelInfo.Properties.RowNames;
ch = ch(startsWith(ch, 'Radiance.C'));
c = exrread(fullfile(d, 'out_cpu.exr'), Channels = ch);
g = exrread(fullfile(d, 'out_gpu.exr'), Channels = ch);
fprintf('bands %d; CPU mean %.4f, GPU mean %.4f, rel diff %.2f%%\n', numel(ch), mean(c(:)), mean(g(:)), ...
    100 * (mean(g(:)) - mean(c(:))) / mean(c(:)));
% strips (rows) x painted band (centre columns) vs unpainted (edge columns), band 31 (~700 nm) and 46 (~850 nm)
rows = {70:85, 49:63, 28:42, 8:20};   % strip z = 0, 3, 6, 12 cm (image y is flipped vs world y)
for b = [16 46]
    for i = 1:4
        r = rows{i};
        fprintf('band %2d strip %d: centre CPU %.4f GPU %.4f | edge CPU %.4f GPU %.4f\n', b, i, ...
            mean(c(r, 44:52, b), 'all'), mean(g(r, 44:52, b), 'all'), mean(c(r, 15:25, b), 'all'), mean(g(r, 15:25, b), 'all'));
    end
end
fprintf('max abs pixel diff (band-mean image): %.4f\n', max(abs(mean(c, 3) - mean(g, 3)), [], 'all'));
