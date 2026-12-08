function sensor = ov9281Sensor(varargin)
% OV9281 (Arducam B0332) sensor model for ISETCam: measured values where we have them, mock otherwise.
%
%   sensor = s2r.ov9281Sensor('gain', 0, 'exposure', 1/500)
%
% MEASURED (sim2real, 2026-12-06):
%   resolution 1280 x 800, 8-bit output (YUY2 / MJPEG luma)
%   black level 22 DN at gain 0, rising ~0.845 DN per gain step (106 DN at gain 100)
%   temporal read noise 1.0 DN at gain 0 ... 2.7 DN at gain 100 (dark frames, 1/8192 s)
%   dark signal negligible up to 62.5 ms
% DATASHEET (OmniVision OV9281 product brief v1.4; Arducam OV9281 module datasheet rev 1.0):
%   1/4", pixel 3.0 um, 1280 x 800 (active 1296 x 816), global shutter, monochrome, 120 fps max,
%   10-bit ADC (8-bit over UVC); module lens EFL 2.8 mm f/2.8, no IR-cut filter.
%   Neither document publishes a QE curve (OmniVision says only "best-in-class NIR QE").
% MOCK (replace after the flat-frame photon-transfer capture):
%   full well, conversion gain, the camera's analog gain law, and the QE curve below
%   (APPROXIMATE, datasheet-shaped; see docs/sensor/SPEC_AUDIT.md)
%
% Gain law (mock): image mean rose ~2.8x from gain 0 to 100 in the probe, so the analog gain is
% taken as 1 + 1.8 * gain/100. The black-level rise with gain is modelled as an offset.

p = inputParser;
p.addParameter('gain', 0, @isnumeric);              % camera GAIN control, 0..100
p.addParameter('exposure', [], @isnumeric);         % seconds; [] = auto exposure
p.addParameter('fullwell', 10000, @isnumeric);      % electrons (MOCK)
p.addParameter('wave', 400:10:1000, @isnumeric);   % pass the scene's wave (31 or 61 bands)
p.parse(varargin{:});
g = p.Results.gain;

sensor = sensorCreate('monochrome');
sensor = sensorSet(sensor, 'name', 'OV9281 (B0332) measured+mock');
sensor = sensorSet(sensor, 'wave', p.Results.wave);
sensor = sensorSet(sensor, 'pixel size constant fill factor', [3e-6 3e-6]);
% Fill factor 1: the QE curve below is the pixel's EFFECTIVE QE (microlens included, as sensor
% makers quote it). ISETCam's default pixel has a 2.6 um photodiode (fill factor 0.75), which
% multiplied the signal by 0.75 a second time: frames sat at DN ~137 instead of the AE target 175
% (audit 2026-12-07, docs/sensor/VALIDATION.md).
pix = sensorGet(sensor, 'pixel');
pix = pixelSet(pix, 'pd width', 3e-6);
pix = pixelSet(pix, 'pd height', 3e-6);
sensor = sensorSet(sensor, 'pixel', pix);
sensor = sensorSet(sensor, 'size', [800 1280]);

% Electrical chain: 8-bit ADC spanning the voltage swing; full well fills the swing at gain 0.
% ISETCam's linear quantizer uses a step of vSwing / 2^nBits (analog2digital.m), so DN per volt is
% 256, not 255; the top code (256 at the swing) is clipped to 255 in s2r.twinRender.
vSwing = 1.0;                                        % volts (scale is arbitrary; ratios matter)
dnPerVolt = 2^8 / vSwing;
sensor = sensorSet(sensor, 'pixel voltage swing', vSwing);
sensor = sensorSet(sensor, 'pixel conversion gain', vSwing / p.Results.fullwell);   % V per electron (MOCK)
sensor = sensorSet(sensor, 'quantization method', '8 bit');
analogGain = 1 + 1.8 * g / 100;                     % MOCK gain law (see help)
blackDN = 22 + 0.845 * g;                            % MEASURED
readDN = 1.0 + 0.017 * g;                            % MEASURED (1.0 -> 2.7 DN)
% ISETCam: volts_out = (volts_in + offset) / analogGain, so express offset and noise at the pixel
sensor = sensorSet(sensor, 'analog gain', 1 / analogGain);
sensor = sensorSet(sensor, 'analog offset', blackDN / dnPerVolt / analogGain);
sensor = sensorSet(sensor, 'pixel read noise volts', readDN / dnPerVolt / analogGain);
sensor = sensorSet(sensor, 'pixel dark voltage', 0);           % MEASURED: negligible
sensor = sensorSet(sensor, 'dsnu level', 0);                    % from dark frames: TODO measure FPN
sensor = sensorSet(sensor, 'prnu level', 0.5);                  % percent (MOCK)

% Spectral QE of the mono OV9281, no IR-cut filter (the B0332 has none), 400-1000 nm: the
% datasheet-shaped curve used in dbvf_beacon_detect/detector/beacon/optics.py (APPROXIMATE until
% the flat frames / a monochromator measure it). It holds up into the NIR (0.42 at 800 nm, 0.27 at
% 900 nm), unlike ISETCam's generic cmosPhotodetectorQE (0.15 at 900 nm).
qeW = [400 500 600 700 800 850 900 940 1000];
qeV = [0.35 0.55 0.58 0.52 0.42 0.36 0.27 0.18 0.08];
qe = interp1(qeW, qeV, p.Results.wave, 'linear', 0);
sensor = sensorSet(sensor, 'pixel spectral qe', qe(:));
% sensorSet('wave') interpolates sensorCreate's 400-700 nm colour and IR filters with 0 outside,
% which would silently cut everything past 700 nm. The B0332 has no filter: set both to 1.
nw = numel(p.Results.wave);
sensor = sensorSet(sensor, 'filter spectra', ones(nw, 1));
sensor = sensorSet(sensor, 'ir filter', ones(nw, 1));

if isempty(p.Results.exposure)
    sensor = sensorSet(sensor, 'auto exposure', true);
else
    sensor = sensorSet(sensor, 'exp time', p.Results.exposure);
end
end
