function cfg = config()
% s2r.config - machine settings: config/sim2real.json overridden key by key by
% config/sim2real.local.json (not versioned). Relative paths come back absolute.
%
%   cfg = s2r.config();
%   cfg.root     sim2real folder
%   cfg.python   venv python used for the Python stages
%   cfg.pbrt     struct array of {exe, bands} candidates, in order (may be empty)

root = fileparts(fileparts(fileparts(mfilename('fullpath'))));
cfg = jsondecode(fileread(fullfile(root, 'config', 'sim2real.json')));
localFile = fullfile(root, 'config', 'sim2real.local.json');
if isfile(localFile)
    loc = jsondecode(fileread(localFile));
    for k = fieldnames(loc)'
        cfg.(k{1}) = loc.(k{1});
    end
end
f = fieldnames(cfg);
cfg = rmfield(cfg, f(startsWith(f, 'x_')));            % "_doc"-style notes (jsondecode prefixes an x)
cfg.root = root;
cfg.python = absolute(root, cfg.python);
for i = 1:numel(cfg.pbrt)
    cfg.pbrt(i).exe = absolute(root, cfg.pbrt(i).exe);
end
end

function p = absolute(root, p)
p = char(p);
if ~isempty(p) && ~startsWith(p, {'/', '\'}) && isempty(regexp(p, '^[A-Za-z]:', 'once'))
    p = fullfile(root, p);
end
p = strrep(p, '/', filesep);
end
