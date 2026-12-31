# Paint backend boundaries at 13.4

Run `python3 tests/python/sculpt_paint/materials/backend_inventory.py` from the checkout.
The TSV columns give the replacement, regression script relative to tests/python/sculpt_paint,
module, line and dependency. The audit includes ordinary node operations on Designer
inputs and output shaders to keep those boundaries visible. It detects direct attribute
and literal key accesses. Check dynamic aliases during each port.

| Current path | Replacement and verification |
| --- | --- |
| `paint_image_ops_paint.cc` dispatches Image Editor work to `paint_2d_new_stroke` in `paint_image_2d.cc`. That captures the editor image and ImageUser. | Resolve the stack target when following the active material, preserve a pinned or ordinary image and its tile. Run stylized/strokes.py, udim_test.py and input_test.py. |
| Projected entry checks `ED_paint_proj_mesh_data_check` before `paint_proj_new_stroke`. In `paint_image_proj.cc` both the check and per-face helpers depend on material slots, including separate clone slots. | Use the same native resolver for eligibility, face material, UV layer, clone source and destination. Keep the existing single-image path. Run stylized/multi_test.py and seam_test.py. |
| `paint_image.cc` refreshes slots and syncs the editor on mode entry. `paint_image_3d.cc` uses BKE_paint_canvas_image_get. `blenkernel/intern/paint_canvas.cc` reads the cached slot built from nodes in material.cc. | Resolve before slot fallback at all entry points. Test mode switch, locked masks and ordinary paint in materials/paint_start_live.py and texture_paint_brushes_test.py. |
| `paint_stack.select_canvas` picks the active node and matching slot. material_channel_paint creates images, gates and links. material_history checks the slot. material_strokes describes inputs without selecting nodes. | Use stable layer/channel/image IDs for selection and replay. Check channels_test.py, history_recovery.py and stack_stress.py with the output adapter detached. |
| material_eval looks up a tagged group by layer and role even on the CPU. paint_stack.CompositeCache separately reads and hashes image buffers. | Compile authored parameters and Designer sources to a single native operation list. Compare evaluation_test.py, evaluation_pattern_test.py and runtime_test.py with both caches disabled. |
| Packing, validation, flattening, publishing and shader repair inspect generated nodes. | Enumerate owned data directly. Keep graph inspection in the legacy reader and output adapter. Run version_one.py, pack_dependencies.py, library_publish.py and output_test.py. |

Never infer image ownership from an active slot. Test an artist-linked image node,
a deleted adapter, two users of one material and an unrelated pinned editor separately.
