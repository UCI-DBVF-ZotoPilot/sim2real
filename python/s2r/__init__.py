"""sim2real: digital twin of the Arducam B0332 (OV9281) looking down at the DBVF payload.

Subpackages (run any module with `python -m s2r.<sub>.<module> --help`):
  scene    write pbrt scenes: grass field (field, sward, paint), payload (payload_ground,
           payload_field), STEP to meshes (step_mesh), CPU look previews
  render   GPU-safety lint run before every pbrt launch
  camera   camera stages done in Python: MJPEG (mjpeg), lens distortion map (distortion)
  eval     scoring: payload detection (payload), ID decoding (decode_id), field rings (field),
           contact sheets, NIR comparison, hole visibility, sun spectrum check
  measure  camera characterisation tools: capture, calibration, dark/flat/tone/response, sharpness
The MATLAB side (pbrt launch, sensor model, sweeps) is in matlab/ and scene/.
"""
