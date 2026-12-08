function scene = readRadianceEXR(exrFile, thisR)
% s2r.readRadianceEXR - ISETCam scene from a pbrt gbuffer EXR with any number of 10 nm bands.
%
% Same steps as ISET3d's piEXR2ISET for a pinhole camera with 'meanluminance' -1 (energy =
% Radiance.Cxx channels -> Energy2Quanta -> piSceneCreate, fov from the recipe), but the band
% count comes from the file: 31 bands = 400:10:700 (ISET's pbrt fork), 61 bands = 400:10:1000
% (the fork built with PBRT_NIR_1000, for the OV9281's no-IR-cut response). piEXR2ISET hard-codes
% 400:10:700, which is why this exists.

info = exrinfo(exrFile);
names = info.ChannelInfo.Properties.RowNames;
rad = sort(names(startsWith(names, 'Radiance.C')));
n = numel(rad);
if ~ismember(n, [31 61])
    error('s2r.readRadianceEXR: %d radiance channels in %s (expected 31 or 61)', n, exrFile);
end
energy = exrread(exrFile, Channels = string(rad'));
wave = 400:10:(400 + 10 * (n - 1));
% piSceneCreate's steps; calling it with 'wavelength' re-applies the wavelength AFTER the photons
% (its trailing varargin loop), which interpolates the illuminant against a mismatched cube.
photons = Energy2Quanta(wave, double(energy));
scene = sceneCreate('empty');
scene = sceneSet(scene, 'wavelength', wave);
scene = sceneSet(scene, 'photons', photons);
scene = sceneSet(scene, 'depth map', ones(size(photons, 1), size(photons, 2)));
[~, base] = fileparts(exrFile);
scene = sceneSet(scene, 'name', base);
if nargin > 1 && ~isempty(thisR)
    scene = sceneSet(scene, 'fov', thisR.get('fov'));
end
end
