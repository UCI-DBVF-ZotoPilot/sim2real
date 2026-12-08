function p = paths()
% s2r.paths - where things live in sim2real (the MATLAB twin of python/s2r/paths.py).
%
%   p = s2r.paths();
%   p.root      sim2real folder
%   p.assets    versioned inputs (assets/README.md); p.camera = assets/camera
%   p.work      generated, not versioned; p.scenes, p.renders under it
%   p.stopFile  create it to stop a sweep between renders

p.root = fileparts(fileparts(fileparts(mfilename('fullpath'))));
p.assets = fullfile(p.root, 'assets');
p.camera = fullfile(p.assets, 'camera');
p.spectra = fullfile(p.assets, 'spectra');
p.payloadGeometry = fullfile(p.assets, 'payload', 'geometry.json');   % read with s2r.payloadGeometry
p.intrinsics = fullfile(p.camera, 'calibration', 'combined', 'intrinsics.json');
p.work = fullfile(p.root, 'work');
p.scenes = fullfile(p.work, 'scenes');
p.renders = fullfile(p.work, 'renders');
p.stopFile = fullfile(p.work, 'STOP_SWEEP');
end
