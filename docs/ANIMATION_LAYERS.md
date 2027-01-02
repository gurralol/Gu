# Animation layers

## Try the walk

1. Open **Walk-Layers.blend** in Gu and select **Walker**. Switch a Dope
   Sheet to **Action Editor**. Press **N**, then open **Action → Layers**.
   The top row evaluates last. **Keying** identifies the shared target in
   the Action Editor, Graph Editor and Timeline. Use Ctrl-Alt-Up/Down to
   change it. Lock a layer to protect it from key insertion.
2. Play frames 1–25. **Walk** moves the root and swings both arms and legs.
   **Breathing** adds a chest rotation relative to frame 1. Mute it at frame
   13 to see just the chest settle. **Foot clearance** adds a vertical
   correction at the high points of the stride.
3. Select **Wave**. Its bone mask includes Arm.L and excludes an intentionally
   keyed Leg.L. At frame 13 change **Timing** to offset 10 and speed 1.
   The arm moves to an earlier part of the wave while the stride stays put.
   Restore offset 2 and speed 1.2. The Graph Editor shows raw local keys.
   After NLA mapping, local time is (Action time − offset) × speed.
4. To create another gesture, add a layer with **+**, enter Pose Mode,
   select its bones and use **Bones** to set mask weights. Key the pose.
   **Key Weight** records a linearly interpolated influence in Action time.
   **Ghost Lower Pose** snapshots the lower stack in the viewport. Toggle
   it off and on to refresh after a change.
   Posing and keying work on every layer, rotations included, and the pose
   you see stays where you put it. An **Add** layer adds nothing at its
   reference frame (0 unless set) and grows from there. A key is refused
   when another **Override** layer at full weight hides the one you are
   keying, at the reference frame of an Add layer, or when the layer's
   weight is too low to reach the pose.
5. For export, unmute Breathing and choose **Layer Tools → Bake New Action**.
   Use frames 1–25 and four samples per frame. Assign the new Action on a
   copy of the rig. The original stack remains editable. Mute NLA tracks and
   leave tweak mode before sampling. Use the flattened file for readers that
   assume a single layer. Between samples, the baked curves interpolate linearly.

## Reproduce the comparison

Run the following from the checkout. The optional final argument is an
existing output directory. Omit the separator and directory for a temporary run.

```sh
../build_gu/bin/blender -b --factory-startup -noaudio -t 4 --python-exit-code 1 \
  --python tests/python/bl_animation_layers_demo.py -- /tmp
```

The test reopens both files and compares all five world-space bone matrices
at 97 quarter-frame times. The maximum absolute difference was zero. It also
checks independent wave timing and breathing mute after reopening.

The CPU microbenchmark measures scene frame changes on one object with three
two-key location curves per layer, including Python and dependency graph
overhead. Each row uses 50 warmup frames and 500 measured frames with four
threads. Viewport drawing and physics are excluded.

| Layers | Median µs | 95th percentile µs |
| ---: | ---: | ---: |
| 1 | 6.95 | 9.77 |
| 8 | 11.96 | 15.94 |
| 32 | 28.79 | 34.92 |

## Physics evaluation order

Key transforms, attachment strength and other modifier inputs on the object's
Action. Put a key for the resting value on the base, then add a layer for the
release. The Action (including any NLA time mapping) supplies the input to
the modifier stack. Changes to layer settings on simulated objects invalidate
live group caches and flag downstream groups for replay. Rewind to the
simulation start and play forward after editing. A baked take stays frozen.

For an output correction, animate a Geometry Nodes transform **after** Strand
or Cloth. The solver sees geometry at its own position in the stack. A layer
called "Correction" has no special ordering power. Animating the object
transform or putting the node before the simulation changes the solver input.

## Physics takes

Open **Action Editor → Sidebar → Action → Physics Takes**.

* **Capture Editable Keys** samples the active object's visual transforms,
  pose bones and scalar numeric custom properties at each whole frame of
  the scene range. The new Action has a fake user. The live Action stays
  assigned. Disable live constraints or drivers on a playback copy to avoid
  applying their effects twice.
* For Strand, Cloth and tetrahedral bodies, **Capture Geometry** bakes the
  entire simulation group over its physics range into a fresh point-cache
  slot. Give each take a unique name. Choose its button to play it, or
  **Return to Live** for an unbaked slot. Rewind before resimulating.
* Take selection checks source object names, guide offsets or mesh connectivity.
  Keep upstream topology fixed. Renaming objects or cache slots can prevent
  recall. Use the panel to switch takes so the checks run. Blending cached
  positions can introduce intersections. The panel switches complete takes.
