function lights = sunSkyLights(sunDir, skyScale)
% s2r.sunSkyLights - the sun (distant light) and a uniform sky (infinite light), 395-1005 nm.
%
%   lights = s2r.sunSkyLights(sunDir, skyScale);   thisR.lights = lights;
%
% sunDir    vector toward the sun in scene coordinates (x east, y north, z up)
% skyScale  sky spectrum scale: (sky / direct horizontal irradiance) * sin(elevation) / pi
% Spectra from s2r.sunSkySpectra. With the 'Copy' exporter, piWrite includes <name>_lights.pbrt
% after WorldBegin when thisR.lights is set, and piLightWrite (called by s2r.twinRender) writes it.

[sunSpd, skySpd] = s2r.sunSkySpectra();
lights = {piLightCreate('sun', 'type', 'distant', 'spd', sunSpd, 'specscale', 1, ...
              'cameracoordinate', false, 'from', sunDir, 'to', [0 0 0]), ...
          piLightCreate('sky', 'type', 'infinite', 'spd', skySpd, 'specscale', skyScale)};
end
