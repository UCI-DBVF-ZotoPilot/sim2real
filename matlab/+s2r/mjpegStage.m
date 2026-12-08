function mjpegStage(dnPng)
% s2r.mjpegStage - the camera's MJPEG compression (python -m s2r.camera.mjpeg) on a sensor DN frame.
%
%   s2r.mjpegStage(fullfile(outDir, '2_sensor_dn.png'));   % writes 3_mjpeg.jpg / 3_mjpeg.png beside it
%
% A failure is a warning, not an error, so a long sweep keeps going.

[st, msg] = system(sprintf('"%s" -m s2r.camera.mjpeg "%s"', s2r.config().python, dnPng));
if st ~= 0, warning('s2r:mjpeg', 'mjpeg stage failed: %s', msg); end
end
