# Muscle activation

## Open the example

Use **Activation.blend** for editing and **Activation-Baked.blend** for playback.
Select **Biceps** in the Outliner and open **Physics Properties → Tetrahedral
Soft Body → Activation**. The illustrated character is a small upper-body test
rig. The near arm is simulated, the other arm is decorative and the captured
groom is static. Enable viewport overlays to see the bones. Play from frame 1
at 60 fps. The elbow starts bending at 12 and holds from 30 to 36.

In **Action Editor → Sidebar → Action → Layers**, mute **Muscle Activation**,
rewind and replay. The forearm follows the same bend while the extra contraction
fades out of the result. Unmute and edit the weight keys or the layer timing to
change the accent. The armature and the muscle have separate Actions. Select
**Elbow** to edit the pose itself.

## Set up another muscle

1. Give the rest mesh a Tetrahedralize modifier. Apply it before volume painting.
   Add a Tetrahedral Soft Body modifier. Pin the two ends to their respective
   bones in the rest pose. Keep skin deformation downstream. In this example,
   fascia contacts the biceps, fat attaches to fascia, and **Deform Points**
   transfers fat motion to skin. The sleeve uses a separate group with skin
   as its collider. Applying the same armature deformation to that skin again
   would double the motion.
2. Enable **Activation**. **Passive Stiffness** resists stretch along the fiber
   even at zero activation. Zero stiffness disables the axial force.
   **Maximum Shortening** uses the existing contraction fraction. Disabling
   activation restores the original direct contraction behavior, so set
   **Activation** to zero to relax a muscle while keeping this mode enabled.
3. Set the direction in object-local rest coordinates. **Show Axes** displays
   the field. In Object Mode at rest, choose **Paint Fiber Direction**, set
   size in object units, strength and falloff, then drag over the muscle in the viewport. Hold
   Shift to smooth. Enter commits and Esc cancels. Opposite directions describe
   the same axis. Unpainted cells use the modifier direction. After a topology
   change, inspect weights and clear and repaint stale axes.
4. With no regions, the whole body receives the drive. Add a named region
   with **+** and click its paint icon. Check the active group, Volume falloff
   and X-Ray before painting. F adjusts brush size. Alt-Z toggles X-Ray.
   Once regions exist, unpainted points stay passive. The group selector can
   reuse existing weights. Removing a region preserves its vertex group.
5. For each point, sum each region's weight times its activation and divide by
   the larger of one and the sum of its weights. Average the four point values
   per tetrahedron. Multiply that result by the global activation and maximum
   shortening. For example, 20% maximum at half drive and half coverage requests
   5% shortening. Attachments, stiffness and contact can limit measured motion.
   **Show Activation** uses blue for passive and red for full drive.
   **Response** compares the requested target before timing with measured
   shortening and volume change, averaged by rest volume. Measurements assume
   applied rest topology and local coordinates. Apply nonuniform scale first.
6. Key the global or regional sliders, or use **Drive Activation**. Choose a
   numeric armature property or local bone twist axis and set relaxed and flexed
   angles. Reverse the endpoints for an opposing muscle. The Drivers editor
   exposes the response curve. Keep rig inputs upstream of simulation. The
   operator checks object parent, constraint and driver links. Avoid indirect
   cycles through geometry nodes or other evaluated data.
7. **Rise Time** and **Release Time** are exponential time constants in
   simulation seconds. A constant target reaches about 63% of a step after
   one time constant. Zero gives direct control. **Add Activation Layer**
   adds a pulse masked to activation, with editable start, duration and peak.
   Use regional rig drivers when the global channel is needed for animation.
8. Rewind and play forward after editing. Bake the body group before the
   garment. Free a bake to edit its controls again. If playback differs, check
   the selected Action slot, muted layers, drive and paint weights, then inspect
   **Response** on the muscle itself. Large shortening on poor cells can invert
   tetrahedra. Inspect diagnostics before increasing the maximum.

## Reproduce

From the checkout, pass an output directory to keep the scenes and render
frames 1, 26 and 36. Without the separator and directory the test uses
temporary files and skips rendering.

```sh
../build_gu/bin/blender -b --factory-startup -noaudio -t 4 --python-exit-code 1 \
  -P tests/python/modeling/modifiers/muscle_character.py -- /tmp/arm-example
```

## Measured limits

Gu 5.3.1 on Ryzen 9 3900X with four threads and GeForce RTX 4070.
Timings below are scene evaluation, in milliseconds per frame, median / 95th
percentile over frames 3–36. The 108-cell arm has a painted belly, a 15%
maximum and an 18 ms rise and 35 ms release. The coupled case includes
fascia, fat and bound skin. Viewport redraw and rendering are excluded.

| Scene | CPU | CUDA | Largest coordinate difference |
| --- | ---: | ---: | ---: |
| Weighted muscle alone | 1.17 / 1.20 | 8.07 / 8.28 | 0 mm |
| Weighted arm with contact | 42.08 / 46.27 | 42.80 / 47.95 | 0.0491 mm |

CPU is a good starting choice for this small example. For a larger six-muscle
benchmark with three moving colliders, the full-scene medians were 361 ms on
CPU and 124 ms on CUDA. Workload and build activity affect these timings.
Peak process RSS was 495,992 KiB for the weighted comparison. Each substep
uploaded 864 bytes of target data in 4.64 / 5.36 µs in a separate synchronized
profile. Set `XPBD_ACTIVATION_PROFILE=1` and run `muscle_activation.py -- CUDA`
to measure transfers. Plasticity, shared pressure, embedded coupling and patch
attachments can require a host solve. CUDA does not guarantee bit-identical
contact results. The solver test uses a 2 µm isolated tolerance. After the
coupled case exceeded that tolerance it was checked against the M1 contact
limit of 0.1 mm. Neither test establishes a limit for other meshes.

The linked example is deliberately coarse. A 1,246-cell trial exhibited
inversions even at rest. Evaluate rest stability and volume error on new
meshes. The viewport comparison uses applied tetrahedra and the final mesh
with the same topology. Avoid downstream topology changes on the muscle
itself and recheck weights after remeshing.

## UI checks

The foreground test exercises region switching, the Volume brush, X-Ray,
stroke cancellation and acceptance, overlays and baked controls. Supply
`-- DIRECTORY` to `muscle_activation_ui.py` in a foreground session with
`--enable-event-simulate` and a tall window for side-by-side captures.
The temporary comparison draws the live Material, Advanced and Activation
layouts at equal widths. Both normal and narrow layouts keep settings on
the left, values on the right and keyframe controls at the edge. Weight
painting uses the native brush. Direction painting edits an axial vector
in Object Mode with its own Size, Strength, pressure and falloff controls.
The simulated mouse was tested. Physical tablet pressure was unavailable.
