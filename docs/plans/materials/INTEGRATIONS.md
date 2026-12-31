# Material inputs from other tools

Open the 3D View sidebar with N. In **Tool → Material Inputs**, choose a source for the active editable paint set. **Add Live Layer** places an independent coverage layer above the current layer. The source supplies coverage. Use the layer's color, opacity, material channels or a hand-painted mask to adjust its treatment. Gain multiplies the signal before clipping and Invert flips the result.

**Refresh** reads the source immediately. **Freeze** updates once, packs the result and releases the link. Undo restores the link. If an input disappears, the last valid pixels remain and the active layer shows the problem.

## Sculpt

Choose Sculpt Mask to follow the current mask or name a mesh sculpt layer with its own mask. Sculpt Relief reads the signed surface displacement along each vertex normal relative to the sculpt layer basis. Positive relief is visible. Wrinkle Shadows uses negative relief at a gain of 20 before the regular Gain setting. These controls read the base mesh. Changing color and opacity does not move vertices.

Mesh edits queue one refresh per object. Changed vertices select affected triangles, including UV overlaps. Only those regions are rasterized, though Blender receives a complete image buffer per changed tile. Replacing topology or the UV mapping invalidates the layout. Freeze before remeshing. For background workflows call `material_integrations.flush()` after the dependency graph has updated.

## Shared pattern

In Object Mode choose Shared Pattern, a procedural pattern, Master Size, Seed and Relief. **New Shared Pattern** creates a local Blender texture datablock and links it explicitly to one native sculpt pattern and one material pattern. A regular mesh is required. Placement is object-space, so object translation, rotation and unapplied scale affect both together. Start with Sculpt Scale and Paint Scale at 1. Adjust them separately to override the master size for each side.

Choose the master texture and **Apply to Linked Layers** to push the displayed size and seed. Each master retains its original pattern type. Existing local edits stay separate until the next explicit application. **Detach Paint** preserves the current settings and ignores future applications. **Relink Paint** opts the layer back into the next application. Use the existing native pattern controls for channel responses or sculpting overrides.

## Garments

Fit the garment and keep the original fitted mesh and its **Pattern** UV map. Pair sewing edges and enable stitching before linking a seam. Choose **Garment Panel ID** with an index starting at 1, **Grain Direction** in pattern UVs with rotation and pitch, **Seam Distance** or **Stitch Path** with width and pitch measured in the flat rest mesh. Grain repeats in UV space. Seam falloff follows edges to the closest seam vertex. Stitch phase follows the sewn run and crosses sewing springs at zero cost, so neighboring panels share stitch starts. This is a mesh-edge approximation, with detail limited by panel tessellation. Freeze before remeshing. Refit the panels to restore missing garment attributes.
