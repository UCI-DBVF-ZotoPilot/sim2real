# assets/drone: the airframe that casts the drone's own shadow

The renderer places the airframe on each frame's camera pose (hard mount), using
`python -m s2r.scene.drone frames <trajectory.csv> <folder>` and
`s2r.renderPayloadPoses(..., 'Drone', <folder>)`. Every part sits above the camera, so the
down-looking camera never sees the airframe. It only blocks the sun and sky.

## The placeholder (current default)

`placeholder.json` describes a PLACEHOLDER X-quad:
- 0.70 m motor to motor;
- a 20 × 20 × 6 cm body, whose bottom is 3 cm above the camera;
- 3 × 2 cm arms;
- 3.5 cm motors;
- 10 in 2-blade props, with a 2.5 cm chord.

The props are frozen: their phase is random per frame, seeded. At the camera's 0.05 ms exposure a prop
turns about 2°, so the blade shadows come out sharp. Each value is a field in the JSON, so you can
correct one without touching any code.

## Switching to the real airframe (CAD/STEP)

1. Export the airframe as a STEP file. Leave the camera, landing gear and anything below the camera out,
   or list them in `exclude_parts` in step 3.
2. Mesh it with the same tool used for the payload:
   ```powershell
   .venv\Scripts\python.exe -m s2r.scene.step_mesh drone.step --out assets\drone\meshes --up y
   ```
   Use `--up y` or `--up z`, whichever is the CAD's up axis. The output is in metres, Z up, with the
   origin at the centre of the assembly's bottom face. `manifest.json` lists each part.
3. Write `assets/drone/model.json`:
   ```json
   {"type": "step_mesh", "mesh_dir": "assets/drone/meshes",
    "camera_in_mesh_m": [0.0, 0.0, 0.05], "forward_in_mesh": [0, 1, 0],
    "material": "pl_black", "exclude_parts": []}
   ```
   - `camera_in_mesh_m` is the camera's optical centre, in the mesh frame from step 2.
   - `forward_in_mesh` is the nose direction, which is the image's up direction.
4. Check that the whole model sits above the camera. The command refuses otherwise:
   ```powershell
   .venv\Scripts\python.exe -m s2r.scene.drone check --model assets\drone\model.json
   ```
5. Render with it:
   - `python -m s2r.scene.drone frames <csv> <folder> --model assets/drone/model.json`;
   - then `s2r.renderPayloadPoses(..., 'Drone', <folder>, 'DroneModel', 'assets/drone/model.json')`.
     The model's PLY parts are copied into the scene.
