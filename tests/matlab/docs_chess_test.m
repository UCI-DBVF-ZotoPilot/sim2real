% docs_chess_test.m - ISET3d docs/setting-up-iset3d.md, Steps 2 and 4, verbatim (local CPU).
ieInit;                                  % clears variables, so it goes first
here = fileparts(mfilename('fullpath'));
work = fullfile(here, '..', '..', 'work');                 % generated scenes + renders (not versioned)
addpath(fullfile(here, '..', '..', 'matlab'));
outDir = fullfile(work, 'renders', 'chessset');
if ~isfolder(outDir), mkdir(outDir); end

setpref('ISETDocker','device','cpu');
setpref('ISETDocker','deviceID','');
setpref('ISETDocker','dockerImage','digitalprodev/pbrt-v4-cpu:test');   % :latest = Illegal instruction (no AVX-512), per docs Step 1
setpref('ISETDocker','remoteHost','');
setpref('ISETDocker','remoteUser','');
setpref('ISETDocker','renderContext','default');
setpref('ISETDocker','workDir',fullfile(piRootPath,'local'));
if ispref('ISETDocker','PBRTResources')
    rmpref('ISETDocker','PBRTResources');
end
disp(getpref('ISETDocker'))

if ~piDockerExists
    piDockerConfig;
end
piDockerDiagnose('render',false);

thisR = piRecipeDefault('scene name','chessset');
thisR.set('film resolution',[160 160]);
thisR.set('rays per pixel',32);
thisR.set('n bounces',2);
thisR.set('render type',{'radiance','depth'});

% piWRS = piWrite + piRender + piEXR2ISET. piRender's local docker step fails on native Windows
% (Windows paths inside the Linux container), so that one step goes through s2r.renderLocal.
piWrite(thisR);
exr = s2r.renderLocal(thisR);
scene = piEXR2ISET(exr, 'recipe', thisR, 'label', {'radiance','depth'});
if iscell(scene), scene = scene{1}; end
imwrite(sceneGet(scene,'rgb'), fullfile(work, 'renders', 'chessset', 'chessset_160.png'));
fprintf('chess-set OK: %d x %d, mean luminance %.1f\n', sceneGet(scene,'cols'), sceneGet(scene,'rows'), sceneGet(scene,'mean luminance'));

