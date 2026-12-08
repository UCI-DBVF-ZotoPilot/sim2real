function [sunSpd, skySpd, w] = sunSkySpectra()
% sunSkySpectra - relative spectra of direct sun and clear-sky diffuse light, 395-1005 nm.
%
%   [sunSpd, skySpd, w] = sunSkySpectra()   % (wave, value) pairs for piLightCreate 'spd'
%
% Both scenes (render_field.m, render_payload.m) use these. The OV9281 in the B0332 has no IR-cut
% filter, so the 700-1000 nm shape matters as much as the visible one.
%   Sun: ASTM G173-03 direct-normal spectrum (SMARTS 2.9.2, AM1.5, US standard atmosphere,
%     1.42 cm precipitable water), box-averaged to 5 nm. The venue's sun at ~47 deg elevation is
%     AM ~1.45, close to G173's 1.5. Data: assets/spectra/astm_g173/ASTMG173.csv (pvlib-python's copy of
%     the ASTM table; nrel.gov was unreachable 2026-12-07). Replaced a hand-tabulated shape that
%     was 44% high at 400 nm (QE-weighted NIR/visible only 3% off): sensor/VALIDATION.md.
%   Sky: the diffuse sky is scattered sunlight, so sky = sun x a scattering falloff:
%     Rayleigh (lambda^-4) mixed with aerosol scattering (Angstrom exponent ~1.3), 60/40 at 550 nm.
%     BOUNDED: G173 has no clean diffuse-horizontal spectrum; its global-minus-direct (which also
%     holds ground reflection) caps the sky's NIR at ~2.4x this shape, i.e. at most +8% on the
%     total NIR signal from grass (the sky is ~18% of the light). scene/field/compare_sun_g173.py.
% Absolute levels come from the white-reference calibration (render_field.m) or meanLuminance;
% pbrt normalises each light photometrically. piLightSet needs evenly spaced wavelengths.

here = fileparts(mfilename('fullpath'));
d = readmatrix(fullfile(here, '..', 'assets', 'spectra', 'astm_g173', 'ASTMG173.csv'), 'NumHeaderLines', 2);
wl = d(:, 1); direct = d(:, 4);
w = 395:5:1005;
sun = zeros(size(w));
for k = 1:numel(w)
    sel = wl >= w(k) - 2.5 & wl < w(k) + 2.5;
    sun(k) = mean(direct(sel));
end
x = w / 550;
sky = sun .* (0.6 * x .^ -4 + 0.4 * x .^ -1.3);
sunSpd = reshape([w; sun], 1, []);
skySpd = reshape([w; sky], 1, []);
end
