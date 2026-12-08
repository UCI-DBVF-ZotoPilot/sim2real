function V = cameraVariants()
% s2r.cameraVariants - the camera-setting extremes used for tolerance sweeps (docs/sensor/VALIDATION.md 4-5).
%
%   V = s2r.cameraVariants();   % N x 2 cell: name, name-value options for s2r.twinRender
%
%   ae_*     the camera's AE target (power mean of output DN, measured 126 indoors): 50 = ~1.5 stops
%            under, 240 = blown out
%   gain_*   electrons -> output scale x k: analog gain (gain 100 ~ x10.5) or a conversion-gain error;
%            AE then shortens the exposure, so shot noise rises
%   gamma_*  UVC GAMMA 72 / 500 (approximate power law on the default curve)
%   linear   the pre-2026-12-07 linear model with the 60%-of-well AE
% Sweeps seed the RNG with the variant's row number, so keep the order when adding rows (append).

V = { ...
    'base',            {};
    'ae_050',          {'aeTarget', 50};
    'ae_080',          {'aeTarget', 80};
    'ae_180',          {'aeTarget', 180};
    'ae_220',          {'aeTarget', 220};
    'ae_240',          {'aeTarget', 240};
    'gain_x4',         {'sGain', 4};
    'gain_x10',        {'sGain', 10.5};
    'gain_x30',        {'sGain', 30};
    'gamma_072',       {'gamma', 72};
    'gamma_500',       {'gamma', 500};
    'gain_x10_ae_050', {'sGain', 10.5, 'aeTarget', 50};
    'gain_x10_g500',   {'sGain', 10.5, 'gamma', 500};
    'linear',          {'toneCurve', false}};
end
