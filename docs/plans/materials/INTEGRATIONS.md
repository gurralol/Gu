# Material inputs from other tools

Open the 3D View sidebar with N. In **Tool → Material Inputs**, choose a source for the active editable paint set. **Add Live Layer** places an independent coverage layer above the current layer. The source supplies coverage. Use the layer's color, opacity, material channels or a hand-painted mask to adjust its treatment. Gain multiplies the signal before clipping and Invert flips the result.

**Refresh** reads the source immediately. **Freeze** updates once, packs the result and releases the link. Undo restores the link. If an input disappears, the last valid pixels remain and the active layer shows the problem.

## Sculpt

Choose Sculpt Mask to follow the current mask or name a mesh sculpt layer with its own mask. Sculpt Relief reads the signed surface displacement along each vertex normal relative to the sculpt layer basis. Positive relief is visible. Wrinkle Shadows uses negative relief at a gain of 20 before the regular Gain setting. These controls read the base mesh. Changing color and opacity does not move vertices.

Mesh edits queue one refresh per object. Changed vertices select affected triangles, including UV overlaps. Only those regions are rasterized, though Blender receives a complete image buffer per changed tile. Replacing topology or the UV mapping invalidates the layout. Freeze before remeshing. For background workflows call `material_integrations.flush()` after the dependency graph has updated.
