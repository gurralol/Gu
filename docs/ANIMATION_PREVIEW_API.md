# Gu animation preview API 1.0

Use the main Blender thread with an object in the current view layer. No
active editor, selection, pose mode or editor context override is required.
The module ships in Gu's scripts/modules. Check for it instead of checking
the Blender version.

```python
try:
    import animation_preview_api as gu
except ModuleNotFoundError as exc:
    if exc.name != "animation_preview_api":
        raise
    gu = None

has_flight = gu is not None and gu.API_VERSION[0] == 1
```

## Measure without editing

```python
import bpy
import animation_preview_api as gu

rig = bpy.data.objects["Hopper rig"]
shot = gu.sample_flight(rig, 0, 36, whole_body=True, frames=[0, 12.5, 18, 36])
print(shot.takeoff, shot.landing, shot.gravity)
for point in shot.samples:
    print(point.seconds, point.measured, point.target, point.velocity, point.residual)
```

Takeoff and landing are the last and first supporting contact times in **scene
frames**, including subframes. Keep them in increasing order. The optional
frames iterable may be unordered. The default sampling interval is at most
one frame, including both endpoints. Inputs are in the same time base as
the current scene. The displayed pose is evaluated at each sample. Sampling
restores the playhead, also on errors. Blender frame handlers still run.

- Seconds are relative to takeoff using fps divided by fps_base.
- Positions are world XYZ in metres. Residual is the Euclidean distance
  to the ideal arc in metres. Velocity is the **ideal** velocity in m/s.
- Gravity is the acceleration vector in m/s², zero if scene gravity is off.
  With no unit system one Blender unit counts as one metre.
- The default measurement uses the object's origin. With control="Flight"
  it uses that bone's head. For a mapped FK control, measure the anatomical
  pelvis if that is the desired target. Whole Body measures the normalized
  weighted segment midpoints, regardless of the control used to move them.
- To interrupt a sampling loop pass a zero-argument cancelled callback.
  A true result stops sampling and returns None. Rebuilds are synchronous.

## Preview, restore or bake

```python
source = rig.animation_data.action
preview = gu.preview_flight(rig, 0, 36, control="Flight", whole_body=True)
try:
    shot = gu.sample_flight(rig, 0, 36, whole_body=True)
    if max(p.residual for p in shot.samples) > .001:
        raise ValueError("Check rig constraints")
except Exception:
    gu.cancel(rig)
    raise
baked = gu.bake(rig)
assert baked != source
```

Use a directly keyed Action with one strip, full influence and no contributing
NLA layers. Without a control, the whole object translates, including all
its independent rig roots. With a control, choose a common movable parent
for all mass-bearing segments and their airborne IK targets. For a mapped
humanoid control-only jump select the pelvis or its configured control.
Use grounded=True with a pose control to read the rig's support mappings,
preparation, recovery and per-foot contact offsets. Use the existing sidebar
to set up these controls. Flight does not simulate collisions or spin.

Preview returns the displayed disposable Action. Repeating the operation
rebuilds from the original. It sets the preview options on the object but
does not overwrite the sidebar's saved Repeat Flight interval. The sidebar
remembers one interval per source Action slot. Do not edit the temporary
Action or manually change Action slots between preview and cancel or bake.

- gu.cancel(obj) returns to the original, restores unkeyed components and
  releases the disposable preview. It does not undo unrelated scene edits.
- gu.bake(obj) assigns and returns a separate Action with editable keyframes.
  The original remains in the file. The underlying rig and any of its
  pre-existing constraints still need to accompany the animation.
- Invalid controls, unsupported curves and stale Action slots raise errors.
  Scripts should handle exceptions. Calls do not push editor undo steps.

See [the flight tests](../tests/python/bl_animation_preview_api.py) and
[the animator trials](plans/ANIMATION_PHYSICS_PLAN.md).
