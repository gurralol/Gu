# BlendPhys consolidation

**Complete.** All 14 accepted steps are checked off. Mask transfer was skipped
and the optional workspace template was removed after review.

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
- **8. Workspaces — removed after review.** Keep Blender’s default workspaces
  and the original Layout. The optional BlendPhys template was removed.

## Second pass

For each checkbox, show the current and proposed
menus before implementation. Then test the change, show the result and stop
for review. Keep the default workspaces, existing data and solver behavior.

### 9. Character creation

- [x] **9.1 Inputs and generation** — Open Tools → Add Tool → Character Setup.
  Assign Body Sculpt, Skeleton and Muscles under Anatomy. Missing inputs are
  highlighted, and Generate Body stays visible while the setup is incomplete.
  Fascia Settings, Fat Settings and Advanced hold the detailed controls.
  Select an existing rig’s original sculpt to reopen it. Character Setup has
  moved out of the 3D Viewport sidebar.
- [x] **9.2 Generated layers and binding** — Generated Layers shows Fascia,
  Fat and Skin with attachment and binding status. The arrows reveal each
  object and open Physics or Modifiers. Statistics holds the mesh counts.
  Verified a working rig, unbound skin, incorrect fat target, missing bone
  target and deleted skin.
- [x] **9.3 Editing and rebuilding** — Editing & Rebuilding shows the active
  version. Edit Body Sculpt and Return to Skin switch views. Regenerate Body
  applies sculpt changes and lists edits at risk before replacement. Verified
  that cancelling preserves the meshes, binding, shape keys and painted weights.

### 10. Material painting

- [x] **10.1 Everyday painting** — Material Painting and viewport Layers share
  the layer list, inline opacity and visibility, canvas and target readout,
  Layer Settings, Mask and Layer Operations. Transfer stays in the viewport.
  **Review** — Verified that strokes change only the indicated mask or color
  image and that selecting a coverage layer updates both panels.
- [x] **10.2 Styles and output** — Stylization, Mesh Maps, Output and Maintenance
  have separate sections. Output groups export, merge, flatten and packing,
  and warns when a style preview still needs refinement.
  **Review** — Verified a single-tile style preview, a curvature bake and
  two-tile UDIM export. All 18 focused paint and sculpt tests passed.

### 11. Physics

- [x] **11.1 Strand** — Use Cloth’s preset selector and simulation group footer.
  Material holds density, radius, stretch and bending compliance, and damping.
  Advanced holds iterations, rods, clumping and diagnostics. Verified Cord
  and Hair presets, per-object labels and Custom after a density edit.
- [x] **11.2 Jiggle** — The bone constraint groups Motion, Limits and
  Collisions. Local simulation shows Substeps. Shared Simulation shows
  Attachments, Diagnostics and the simulation group. Verified both modes.
- [x] **11.3 Rigid Body** — Motion, Attachments, Collisions and Advanced
  share the body panel layout with a simulation group footer. Active bodies
  retain mass, dynamics, damping and deactivation. Verified a moving prop,
  a passive collider and attachment controls for both Rigid Body and Jiggle.

**Shutdown fix** — Window cleanup skips callbacks for UI handlers already
marked for removal. With guarded memory enabled, both Jiggle layouts now
exit cleanly with the pointer over a newly expanded section, including
after adding and removing attachments.
