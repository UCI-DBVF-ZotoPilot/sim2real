% startup_sim2real - put sim2real on the MATLAB path and check its dependencies.
%
%   run('<path to>\sim2real\startup_sim2real.m')     % or cd to sim2real and type startup_sim2real
%
% Adds matlab/ (the s2r package: s2r.twinRender, s2r.renderLocal, ...) and experiments/ (one
% function per study: renderField, payloadGrassSweep, ...). Checks ISETCam, ISET3d, pbrt (from
% config/sim2real.local.json) and the Python venv with the s2r package. See README.md.

addpath(fullfile(fileparts(mfilename('fullpath')), 'matlab'), ...
        fullfile(fileparts(mfilename('fullpath')), 'experiments'));
s2rCfg_ = s2r.config();
s2rOk_ = struct('ISETCam', exist('ieInitSession', 'file') == 2, 'ISET3d', exist('piRead', 'file') == 2, ...
    'pbrt', any(arrayfun(@(c) isfile(c.exe), s2rCfg_.pbrt)), 'python', isfile(s2rCfg_.python));
if s2rOk_.python
    s2rOk_.python = system(sprintf('"%s" -c "import s2r.paths" >nul 2>&1', s2rCfg_.python)) == 0;
end
fprintf('sim2real at %s\n', s2rCfg_.root);
s2rLabel_ = ["MISSING" "ok"];
for s2rK_ = fieldnames(s2rOk_)'
    fprintf('  %-8s %s\n', s2rK_{1}, s2rLabel_(s2rOk_.(s2rK_{1}) + 1));
end
if ~s2rOk_.ISETCam || ~s2rOk_.ISET3d
    fprintf('  -> add ISETCam and ISET3d to the path (their own install steps)\n');
end
if ~s2rOk_.pbrt
    fprintf('  -> no pbrt.exe found: list yours in config/sim2real.local.json (see the .example); else Docker\n');
end
if ~s2rOk_.python
    fprintf('  -> create the venv: py -m venv .venv; .venv\\Scripts\\python -m pip install -e .[mesh]\n');
end
fprintf('Studies: help renderField, payloadGrassSweep, payloadIdExtremes, nirAblation, ... (experiments/)\n');
clear s2rCfg_ s2rOk_ s2rK_ s2rLabel_
