function [radianceScale, Lw] = whiteReferenceScale(sceneDir, meta, lights, outName)
% s2r.whiteReferenceScale - absolute radiance scale of a field scene from its white reference.
%
%   radianceScale = s2r.whiteReferenceScale(sceneDir, meta, lights);
%
% Renders the scene's reflectance-1 plane (meta.white_reference, relative to sceneDir) under the
% same lights and returns the factor that gives that plane luminance E/pi, E = meta.illuminance_lux.
% Pass it to s2r.twinRender as 'radianceScale' (with 'meanLuminance', -1). Lw = the plane's
% rendered mean luminance, cd/m^2. outName (optional): the render's name and folder under ISET3d's
% local/ (concurrent workers need their own); default = the reference file's name.
%
% Reuse inside a sweep (opt-in, 2026-12-19). Every job of a sweep renders the same reference again
% (about 4 s with its gates). With the environment variable S2R_WREF_CACHE set to a folder, Lw is
% kept there under a key made from everything that feeds it:
%   - the reference scene exactly as piWrite wrote it for this call (every file of its folder but the
%     renderings; comment lines dropped, piWrite stamps the time into one), so geometry, material,
%     camera, sampler, film and the lights of this sun position;
%   - pbrt: PBRT_EXE and every exe of the configuration with size and date, the configuration itself,
%     and every PBRT_* and S2R_* environment variable (device, sample cap, seed, sampling switches);
%   - the code between the render and Lw (this file, s2r.renderLocal, s2r.readRadianceEXR), the commits
%     the ISETCam and ISET3d checkouts are at (the luminance comes from ISETCam's code and data; both
%     stay unmodified, so the commit names their contents), MATLAB's version and thread count
%     (sceneGet's mean rounds with it). If a commit cannot be read, nothing is reused.
% A later call with the same key takes the stored Lw (the same double, written as its 16 hex digits)
% and skips the render; radianceScale is then computed by the same expression. Every Nth use of an
% entry (S2R_WREF_RECHECK, default 8; 1 = always) the reference is rendered again and compared bit for
% bit: a difference is a warning, the fresh value is used and stored, and a file WREF_DIFFERS_<key>.txt
% is written into the folder. Jobs that reused the old value then carry a wrong radiance scale, so A
% SWEEP MUST END AS FAILED WHEN ITS FOLDER HOLDS A WREF_DIFFERS FILE (the sweep script tests for it after
% its last job). A sweep should give the variable a folder of its own, so nothing is carried from one
% sweep to the next. Unset (the default): render every time, as before.

wref = fullfile(sceneDir, meta.white_reference);
[~, refName] = fileparts(wref);
if nargin < 4 || isempty(outName), outName = refName; end
R = piRead(wref, 'exporter', 'Copy');
R.set('outputfile', fullfile(piRootPath, 'local', outName, [outName '.pbrt']));
R.lights = lights;
piWrite(R); piLightWrite(R);
cacheDir = getenv('S2R_WREF_CACHE');
if isempty(cacheDir)
    Lw = renderLw(R);
else
    Lw = cachedLw(R, cacheDir, meta.white_reference);
end
radianceScale = (meta.illuminance_lux / pi) / Lw;
end

function Lw = renderLw(R)
refScene = s2r.readRadianceEXR(s2r.renderLocal(R), R);
Lw = sceneGet(refScene, 'mean luminance');
end

function Lw = cachedLw(R, cacheDir, refRel)
every = str2double(getenv('S2R_WREF_RECHECK')); if ~(every >= 1), every = 8; end
key = wrefKey(R, refRel);
if isempty(key)
    fprintf('[whiteref] the commit of ISETCam or ISET3d cannot be read: rendering, nothing reused or stored\n');
    Lw = renderLw(R);
    return
end
f = fullfile(cacheDir, [key '.json']);
e = [];
if isfile(f)
    try
        e = jsondecode(fileread(f));
        Lw0 = hex2num(e.lw_hex);
        if ~strcmp(e.key, key) || ~isscalar(Lw0) || ~isfinite(Lw0) || ~(Lw0 > 0) || ~(e.uses >= 1), e = []; end
    catch
        e = [];                                           % unreadable or half-written: render
    end
end
if isempty(e)
    Lw = renderLw(R);
    store(f, key, Lw, 1, 1);
    fprintf('[whiteref] rendered and stored for this sweep: Lw %.17g cd/m2 (%s)\n', Lw, f);
    return
end
uses = e.uses + 1;
if mod(uses, every) ~= 0
    Lw = Lw0;
    store(f, key, Lw, uses, e.renders);
    fprintf('[whiteref] reused this sweep''s white reference: Lw %.17g cd/m2 (use %d; rendered again every %d)\n', Lw, uses, every);
    return
end
Lw = renderLw(R);
if isequal(Lw, Lw0)
    fprintf('[whiteref] rendered again at use %d: identical to the stored value (Lw %.17g cd/m2)\n', uses, Lw);
else
    warning('s2r:whiteReference', ['the white reference rendered again at use %d gives Lw %.17g cd/m2, the stored value was ', ...
        '%.17g (%s). Using and storing the new value. Jobs that reused the old one have a radiance scale off by %.3g.'], ...
        uses, Lw, Lw0, f, Lw0 / Lw - 1);
    fid = fopen(fullfile(cacheDir, ['WREF_DIFFERS_' key '.txt']), 'a');   % for the sweep script: a failed sweep
    fprintf(fid, '%s use %d: rendered again %.17g cd/m2, stored %.17g\n', ...
        char(datetime('now', 'Format', 'yyyy-MM-dd HH:mm:ss')), uses, Lw, Lw0);
    fclose(fid);
end
store(f, key, Lw, uses, e.renders + 1);
end

function store(f, key, Lw, uses, renders)
% whole file written beside its place, then moved: another worker never reads half of it
if ~isfolder(fileparts(f)), mkdir(fileparts(f)); end
tmp = sprintf('%s.%d.tmp', f, feature('getpid'));
fid = fopen(tmp, 'w');
fwrite(fid, jsonencode(struct('key', key, 'lw_hex', num2hex(Lw), 'lw', sprintf('%.17g', Lw), 'uses', uses, ...
    'renders', renders, 'written', char(datetime('now', 'Format', 'yyyy-MM-dd HH:mm:ss')))));
fclose(fid);
movefile(tmp, f, 'f');
end

function key = wrefKey(R, refRel)
% SHA-256 over everything that feeds Lw (the list in the header); '' when a commit cannot be read
key = '';
heads = {repoHead(isetRootPath), repoHead(piRootPath)};
if any(cellfun(@isempty, heads)), return; end
md = java.security.MessageDigest.getInstance('SHA-256');
add = @(x) md.update(uint8(x(:)));
add(unicode2native(sprintf('s2r white reference v2\n%s\nisetcam %s\niset3d %s\n', strrep(refRel, '\', '/'), heads{:}), 'UTF-8'));
root = R.get('output folder');
d = dir(fullfile(root, '**', '*'));
rootAbs = d(find(strcmp({d.name}, '.'), 1)).folder;      % the folder as dir spells it
d = d(~[d.isdir]);
rel = arrayfun(@(x) strrep(extractAfter(fullfile(x.folder, x.name), numel(rootAbs) + 1), '\', '/'), d, 'UniformOutput', false);
keep = ~startsWith(rel, 'renderings/');
rel = sort(rel(keep));
for k = 1:numel(rel)
    fid = fopen(fullfile(root, rel{k}), 'r'); b = fread(fid, Inf, '*uint8')'; fclose(fid);
    if endsWith(rel{k}, '.pbrt')                          % text: drop comment lines (piWrite's time stamp)
        lines = regexp(native2unicode(b, 'UTF-8'), '\r?\n', 'split');
        lines = lines(~startsWith(strtrim(lines), '#'));
        b = unicode2native(strjoin(lines, newline), 'UTF-8');
    end
    add(unicode2native(sprintf('\nfile %s %d\n', rel{k}, numel(b)), 'UTF-8')); add(b);
end
env = getenv(); names = sort(keys(env));
names = names((startsWith(names, 'PBRT_') | startsWith(names, 'S2R_')) & ~ismember(names, ["S2R_WREF_CACHE", "S2R_WREF_RECHECK"]));
for k = 1:numel(names)
    add(unicode2native(sprintf('\nenv %s=%s', names(k), env(names(k))), 'UTF-8'));
end
cfg = s2r.config();
exes = [{getenv('PBRT_EXE')}, arrayfun(@(c) char(c.exe), cfg.pbrt(:)', 'UniformOutput', false)];
for k = 1:numel(exes)
    x = dir(exes{k}); id = 'absent';
    if isscalar(x) && ~x.isdir, id = sprintf('%d %.10f', x.bytes, x.datenum); end
    add(unicode2native(sprintf('\nexe %s %s', exes{k}, id), 'UTF-8'));
end
add(unicode2native(sprintf('\nconfig %s', jsonencode(cfg)), 'UTF-8'));
here = fileparts(mfilename('fullpath'));
for c = {'whiteReferenceScale.m', 'renderLocal.m', 'readRadianceEXR.m'}
    fid = fopen(fullfile(here, c{1}), 'r'); b = fread(fid, Inf, '*uint8')'; fclose(fid);
    add(unicode2native(sprintf('\ncode %s %d\n', c{1}, numel(b)), 'UTF-8')); add(b);
end
add(unicode2native(sprintf('\nmatlab %s threads %d', version, maxNumCompThreads), 'UTF-8'));
key = sprintf('%02x', typecast(md.digest(), 'uint8'));
key = key(1:32);
end

function id = repoHead(root)
% the commit a git checkout is at, read from its .git folder ('' = cannot tell)
id = '';
try
    g = fullfile(root, '.git');
    if isfile(g)                                          % a worktree or submodule: "gitdir: <folder>"
        tk = regexp(strtrim(fileread(g)), '^gitdir: (.*)$', 'tokens', 'once');
        g = tk{1}; if ~isfolder(g), g = fullfile(root, tk{1}); end
    end
    h = strtrim(fileread(fullfile(g, 'HEAD')));
    tk = regexp(h, '^ref: (\S+)$', 'tokens', 'once');
    if isempty(tk)
        id = h;                                           % detached: the commit itself
    elseif isfile(fullfile(g, tk{1}))
        id = strtrim(fileread(fullfile(g, tk{1})));
    else
        p = regexp(fileread(fullfile(g, 'packed-refs')), ...
            ['(?m)^([0-9a-f]{40,64}) ' regexptranslate('escape', tk{1}) '\s*$'], 'tokens', 'once');
        id = p{1};
    end
    if isempty(regexp(id, '^[0-9a-f]{40,64}$', 'once')), id = ''; end
catch
    id = '';
end
end
