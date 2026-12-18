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

wref = fullfile(sceneDir, meta.white_reference);
[~, refName] = fileparts(wref);
if nargin < 4 || isempty(outName), outName = refName; end
R = piRead(wref, 'exporter', 'Copy');
R.set('outputfile', fullfile(piRootPath, 'local', outName, [outName '.pbrt']));
R.lights = lights;
piWrite(R); piLightWrite(R);
refScene = s2r.readRadianceEXR(s2r.renderLocal(R), R);
Lw = sceneGet(refScene, 'mean luminance');
radianceScale = (meta.illuminance_lux / pi) / Lw;
end
