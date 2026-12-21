# A1 · Animation layer baseline

Gu 5.3.1, revision `73dde4313985`. The current Action has one time axis and separate channel sets for each animated ID. A slot identifies the target. A channelbag holds that slot's curves within one keyframe strip. Two slots can already use the same Action at different times in one scene evaluation.

## Reproduce the walk

Run from the checkout with the Gu build.

```sh
../build_gu/bin/blender -b --factory-startup -noaudio -t 4 --python-exit-code 1 \
  --python tests/python/bl_animation_layers.py
```

[The fixture](../../tests/python/bl_animation_layers.py) uses two triangular feet. The Object slot animates root X, root Z and a Displace modifier's strength. The Key slot animates Stride, moving the feet in opposite directions. Public key insertion creates three curves and one curve respectively. All four use linear interpolation.

First both slots play directly. Then only the Object slot moves to an NLA strip spanning scene frames 4–28 at scale 2. At scene time S the Object samples Action time 1 + (S − 4) / 2. Stride stays at scene time and holds its final value after frame 13. Reopening the file must preserve the slot assignments, strip range and evaluated values. The test seeks backwards as well as forwards and compares against fixed samples within 0.000001.

| Direct frame | NLA scene frame | Root X | Root Z | Lift | Direct Stride | Stride with NLA | Left foot world X with NLA |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 4 | 0 | 0 | 0 | 0 | 0.5 | 0 |
| 1.75 | 5.5 | 0.075 | 0.015 | 0.01 | 0.125 | 0.75 | 0.175 |
| 4 | 10 | 0.3 | 0.06 | 0.04 | 0.5 | 0.5 | 0.3 |
| 5.5 | 13 | 0.45 | 0.03 | 0.02 | 0.75 | 0 | 0.25 |
| 7 | 16 | 0.6 | 0 | 0 | 1 | 0 | 0.4 |
| 9.25 | 20.5 | 0.825 | 0.045 | 0.03 | 0.625 | 0 | 0.625 |
| 10 | 22 | 0.9 | 0.06 | 0.04 | 0.5 | 0 | 0.7 |
| 12.25 | 26.5 | 1.125 | 0.015 | 0.01 | 0.125 | 0 | 0.925 |
| 13 | 28 | 1.2 | 0 | 0 | 0 | 0 | 1 |

Both feet have world Z equal to root Z plus Lift. Their X offsets from the root are ±(0.4 × Stride − 0.2). Scene frame 5.5 is a useful diagnostic. Applying NLA time to both slots would yield Stride 0.125 instead of 0.75.

## Single-layer assumptions

Paths below are relative to `source/blender/` unless they start with `scripts/` at the checkout root.

| Area | Current behavior | Check before enabling a second layer |
| --- | --- | --- |
| Action structure | `animrig/ANIM_action.hh` and `animrig/intern/action.cc` document and assert the Baklava phase 1 invariants. Nonempty Actions have one layer, and nonempty layers have one infinite keyframe strip with zero offset. `move_slot` transfers data through layer 0 and strip 0. | Audit slot moves and curve attachment as well as creation. Keep one strip per layer for the prototype. |
| Direct evaluation | `animrig/intern/evaluation.cc` already visits layers in order, skips nonpositive influence and takes the first contributing result at full strength. Later Replace scales the incoming value without interpolating from the lower value. `evaluate_layer` chooses the first strong strip result, retaining an end-frame fallback. | Test partial weight, channels absent below, rotation components and boundary frames separately. Existing scalar mixing does not implement the planned override contract. |
| Channel iteration | `animrig/intern/action_iterators.cc` walks layers and strips. Its editable iterator lacks a layer lock check. In `action.cc`, plural `channelbags_for_action_slot` deduplicates shared bags. Singular `channelbag_for_action_slot` asserts phase 1 and returns the first matching bag. `fcurves_for_action_slot` uses that singular lookup. | Distinguish all-channel traversal from active-layer edits. Review `editors/animation/anim_filter.cc`, `anim_channels_edit.cc`, `keyframes_edit.cc` and `keyframes_keylist.cc` for curves with identical paths and indices on different layers. |
| Keying and baking | `animrig/intern/keyframing.cc` ensures a strip, calls `get_layer_for_keyframing` (layer 0), then `insert_key_layer` selects strip 0. Deletion uses the singular curve span. NLA value remapping already occurs before insertion. `scripts/modules/bpy_extras/anim_utils.py` reads the first matching bag and ensures a bake destination on the first strip. | Route writes and deletes through one explicit editable target. Keep the existing NLA inverse mapping separate from solving a layer's contribution. |
| RNA | `makesrna/intern/rna_action.cc` rejects a second layer in `rna_Action_layers_new` and a second strip in `rna_ActionStrips_new`. A strip rejects duplicate bags for the same slot. | Keep public creation guarded while prototyping. The bag uniqueness check belongs to each strip. |
| Undo and file IO | `editors/undo/memfile_undo.cc` encodes global undo through a memfile. `blenkernel/intern/action.cc` writes native strip data, layers and slots for both undo and disk. Only ordinary saves build legacy curves and groups from the first slot and assert phase 1. Reading reconstructs arrays and clears the compatibility lists. | Successful undo alone cannot establish disk compatibility. Test both and resolve active references again after ID replacement. |
| Versioning | `blenloader/intern/versioning_404.cc` calls `animrig/intern/versioning.cc` to convert old Actions into one default layer, strip, slot and bag and repair assignments. `versioning_common.cc` also handles assignments across library loads. | Preserve legacy playback, slot handles and linked data. Decide what older readers receive before changing the compatibility writer. |
| NLA | `blenkernel/intern/anim_sys.cc` routes through `animsys_calculate_nla` first. Only if it contributes nothing does direct evaluation run. `nlasnapshot_from_action` applies time modifiers and reads a single curve span. `nla_eval_domain_action` uses that same limited view. An active Action can also participate in the NLA stack. | Check channel discovery, strip timing and tweak mode alongside the snapshot result. Evaluate once per target at its mapped time. |
| Export | glTF's `scripts/addons_core/io_scene_gltf2/blender/com/data_path.py` returns from the first strip in `get_channelbag_for_slot`. Direct curve export consumes that bag. Its sampled path steps integer frames. FBX's `scripts/addons_core/io_scene_fbx/export_fbx_bin.py` scans bags for a compatible slot and samples scene time including subframes. USD's `io/usd/intern/usd_capi_export.cc` updates the dependency graph per frame. | Compare direct curve export with evaluated sampling and a flattened copy. Slot discovery alone cannot verify the composed pose. Export round trips remain A13 work. |

## Baseline checks

The new test and the existing Action, keyframing, NLA strip, bake and driver suites ran 90 tests with one existing expected failure (`test_adjacent` in the NLA suite). No unexpected failures. The inventory covers undo and exporters by source inspection. This fixture exercises native save/reopen.

On a Ryzen 9 3900X with four threads, one warm traversal and 20 measured traversals of the nine sorted samples, median / p95 wall time for `scene.frame_set` was 22.54 / 43.23 µs direct and 25.88 / 37.14 µs with NLA. Peak process RSS was 314,848 KiB including startup and saving. These figures describe a six-vertex fixture with four curves. A2 still needs to compare storage and evaluation strategies before exposing controls.
