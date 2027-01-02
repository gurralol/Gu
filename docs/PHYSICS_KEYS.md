# Physics keys (prototype)

A key type for the hips. Pose as usual, select the hip keys, press R and choose Physics. From a
Physics key to the next hip key, the weight of the body shapes the motion. The poses on the ground
stay exactly as keyed. In the air the pose is kept, but gravity and the timing decide the height.

- **Strength** is one value per key. Select the key and change it at the top of the side panel (N)
  in the Action Editor, Dope Sheet or Timeline. It is also in the redo panel after R, in the key
  menus and in the Active Keyframe panel of the Graph Editor. The sliders in the panels change all
  selected Physics keys, and all curves of the hips on that frame.
- The rig needs feet on inverse kinematics whose controls are not below the hips. Without them
  only smooth moves on the ground are calculated.
- Elastic, Bounce, Constant and other interpolation on the hips has no effect after a Physics key,
  the way to the next key is always smooth. With a strength of zero it plays as animated.
- A foot is on the ground between two of its keys with the same location.
- The result is one offset per frame, stored in `FCurve::physics_offsets` next to the keys and
  added in `evaluate_fcurve_ex`. Files without Physics keys have none and play as before.

## Parts

- `scripts/startup/physics_keys.py`: the calculation, when it runs, and the strength menu entry.
- `BEZT_KEYTYPE_PHYSICS`, `FCurve::physics_offsets` and their use in the curve, drawing and RNA code.
- `anim_key_settings.cc`: which keys the strength slider changes. The panel is in
  `action_buttons.cc`. A new key type with settings adds its own panel there.
- `RNA`: `FCurve.physics_offsets_set`, `Action.physics_keys_hash`, `Object.pose_matrices_over_time`.
- `tests/python/bl_animation_physics_keys.py` and `physics_keys_scene.py`, which also makes the
  example scene.

## Taking it out

Revert the commits that changed this file, newest first. Files with Physics keys still open, and play the animated
curves without the offsets.
