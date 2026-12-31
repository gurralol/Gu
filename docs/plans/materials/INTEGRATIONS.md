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

## Recorded wear

Choose **Contact Wear**, **Sliding Wear** or **Strain Wear**. Supply an evaluated Float point attribute from the simulation or a field-processing modifier that preserves mesh topology. The defaults are `contact`, `sliding_distance` and `strain`. Enter a different attribute name in Field if needed. The underlying physics solver does not automatically publish these three fields.

At each desired frame, click **Record Frame**. The button changes to **Replace Frame** when a sample already exists. The recording is stored on the object in original vertex order. A solver or cache reader can also call `bl_operators.material_wear_inputs.record(obj, 'SLIDING', frame, values)` directly with a one-dimensional array. Supported keys are CONTACT, SLIDING and STRAIN. Allow about four bytes per vertex per field per recorded frame, plus datablock overhead.

Set Start and End to an inclusive recorded range. Contact uses the mean recorded weight, Sliding adds the per-frame distances and Strain keeps the peak absolute strain. Raise Gain to see small distances or strains. **Through Current Frame** starts at zero before the range and reads up to the displayed frame. Otherwise the mask summarizes the entire range. Missing samples block creation. Add Live Layer, refresh, scrubbing and export read only the recordings. They never ask the simulation to step or visit other frames. Blender itself can evaluate active physics modifiers when you change time. Bake or disable those modifiers separately for a fully static scene.

## Poses

Choose **Pose Wrinkles** for compression, or **Pose Stretch** for extension. Choose Original Mesh for undeformed rest lengths, or display a reference pose and select Current Pose. **Add Live Layer** captures those lengths once. Set Full Strength to the edge length change that should fully reveal the layer at unit gain. The strongest change along connected edges controls each vertex. A rigid motion alone produces no change. Zero-length rest edges are ignored.

Use topology-preserving deformation such as armatures or shape keys. Keep subdivision out of the evaluated stack while the link is live. If render and viewport topology differ, freeze at the desired frame first. Freeze packs a single texture and drops the rest reference. Undo restores it. Painted corrections on a separate mask survive a refresh.

Live animation costs a pass over vertices and edges, then a coverage image update per changed tile and layer. A shared UV lookup uses 12 bytes per texel, capped at 64 MiB total. Larger layouts stream triangles instead. Each changed tile still needs a float image buffer, about 16 MiB at 1K or 64 MiB at 2K. In the 64 × 48 grid fixture, 512 × 512 frame updates took 26–31 ms with a warm UV lookup. The first rasterization is slower. These timings include the scene frame change and exclude the render. Use a smaller paint resolution for motion tests, lock the interface during animation renders and freeze for routine export.

## Painterly filters

Select a visible painted base layer and open Material Designer. In **Templates → Painterly Filters** choose Gouache, Bristle Oil, Cel Shading, Pastel, Blue Ink or Parchment. The graph starts with Source Image and uses the same treatments as Paint Style. Use the object button beside Templates to preview it on the active unwrapped mesh. Choose **Use in Paint → Apply Filter** to add it above the base. Refresh after changing the original paint or the graph. Use **Filter Graph** to publish it.

Add or replace individual treatments from **Add → Painterly**.

| Node | What to adjust |
| --- | --- |
| Simplify Tones | Contrast around middle gray, smoothing strength and tone bands |
| Bristle Marks | Stroke size, direction on flat areas and seed. Connect Original to follow edges before smoothing. |
| Restore Detail | Connect the unfiltered Original and raise Protect to recover thin contours. |
| Three-Tone Palette | Set shadows, midtones and lights or connect color maps to those inputs. |
| Paper and Canvas | Independent paper grain and weave |
| Baked Highlights | Connect the Color outputs of Lighting and Curvature mesh maps. Edit tint, highlight threshold, edge light and cavity darkening. |
| Directional Grain | Angle in degrees, fiber pitch in pixels, strength and seed |

For **Lit Gouache**, use a single tile. Bake Object Normal, Ambient Occlusion and Curvature. In Material Properties → Material Painting → Mesh Maps choose Lighting, set the light direction and click **Bake Mesh Map**. Apply the filter and add correction layers above it. Changing the graph and refreshing the filter preserves those strokes.

The Lit Gouache character example uses the Stage 3 Jade Newt, a 1K light map and the Core Tapered Ink brush. The test replays authored cheek and smile paths through Blender's 2D Texture Paint operator with simulated pressure, reopens the saved project, refreshes the filter and checks the correction pixels before rendering in Cycles and Eevee.
