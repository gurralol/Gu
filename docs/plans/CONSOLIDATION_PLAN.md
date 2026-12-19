# BlendPhys consolidation

The goal is to switch between Sculpt and Texture Paint without relearning common
actions. Each numbered item is an independent stopping point.

## Review process

Use the same UV-mapped mesh, material, viewport and panel width throughout.
Capture before and after screenshots with Sculpt and Texture Paint side by side.
Try the task below, run the relevant regression tests and record the result.
Stop for review. Choose **keep**, **revise** or **stop**. Tick a step only when
accepted and commit it separately. Start the next step only on request.

Keep existing shortcuts, brush behavior, file formats and data ownership.
Share controls where the actions match. Keep meaningful differences visible.

## First pass

- [x] **1. Brush basics** — In the 3D Viewport Brush Settings panel, align
  Size, Strength and their pressure toggles for Sculpt Draw and Texture Paint
  Draw. Reuse `brush_shared_settings` in `scripts/startup/bl_ui/properties_paint_common.py`.
  Leave headers, shelves, presets and other modes alone.
  **Review** — Switch modes, adjust both values and draw a stroke. Can you do
  it in the same place without scrolling or losing access to paint color?

- [x] **2. Brush details** — Give related tip, stroke, falloff and dynamics
  settings the same labels and section order wherever both modes support them.
  Keep mixing in Paint and deformation in Sculpt.
  **Review** — Find spacing and falloff on both Draw brushes, then try Grab
  and Smear. Check that irrelevant controls stay hidden.

- [x] **3. Layers** — Give both modes a Layers panel in the same viewport
  location. Reuse the material stack controls from `properties_material.py`
  and the sculpt panel in `space_view3d_toolbar.py`. Align visibility, active
  row, add, duplicate, move and remove. Retain Material Properties access.
  Keep Influence and Opacity beside each layer name, with no duplicate controls below.
  **Review** — Create two layers in each mode, reorder, hide, undo and reopen.
  Can you predict which layer the next stroke will change?

- [x] **4. Masks** — Show the current target and whether marked areas are
  protected or revealed. Distinguish the Sculpt surface mask, paint layer
  mask and brush stencil. Align equivalent preview, invert and clear actions.
  **Review** — Protect one cheek in Sculpt and reveal it on a paint layer.
  Predict the affected side before each stroke, then undo.

- **5. Mask transfer — skipped by decision.** Keep sculpt masks on geometry
  and texture masks on images. Each system retains its own resolution.

For steps 1–2 check `bl_sculpt_families`, `bl_stylized_paint_ui` and
`bl_stylized_paint_settings`. For steps 3–4 check `bl_sculpt_native`,
`bl_sculpt_advanced`, `bl_sculpt_mask`, `bl_paint_stack_material` and
`bl_paint_stack_udim`. Add focused UI coverage for changed controls.

## Optional follow-ups

Choose one after reviewing the first pass. Give each its own preview and decision.

- [x] **6. Geometry** — Use Add Modifier → Generate → Remesh or the Sculpt
  Remesh popover. Quads, Uniform Triangles, Voxels and Tetrahedra add native
  modifiers directly. Edit settings in the stack. Quads require Update in
  Object Mode.
  **Review** — Check the four menu presets with `modifier_remesh_chooser` and
  verify adding and undoing Uniform Triangles from the Properties editor.
- [x] **7. Physics** — Lead Tetrahedral Soft Body and Cloth with presets and
  material settings. Keep solver controls in Advanced and show the group below.
  Scene → Simulation offers Preview, Medium (Standard), High and Custom.
  Cache follows the active physics group.
  **Review** — Selected Flesh and Cotton, checked Custom after density edits,
  and verified scene quality, group overrides and cache access. Nine focused
  physics tests passed.
- [x] **8. Workspaces** — File → New → BlendPhys opens the original Layout
  first, followed by Model, Sculpt, Paint, Animate, Simulate and Render.
  General remains the default. Use + → General for additional workspaces.
  **Review** — Compared Layout with General at the same window size and
  verified that only the tab strip changed. Took Suzanne through all seven
  workspaces, rendered a frame and returned to General. The template round-trip
  test `bl_blendphys_template` passed.
