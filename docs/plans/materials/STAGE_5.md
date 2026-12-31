# Material Paint and Designer · Stage 5

Use `~/Projects/build_gu/bin/blender`. The examples and local packs are under
`~/Documents/ChatGPT/Gu/Materials`. Save a copy before experimenting.
You can open the examples without installing the library.

## Three ways to start

**Paint a prop.** On the factory cube, open **Material Properties → Material
Painting → Material Paint Workspace**. Choose **Resolution** and **UDIM Tiles**,
then **Start Painting**. Draw in the viewport or the UV editor. Check the
canvas name in both headers. See [layers, masks and inspection](STAGE_3.md).

For the example finish, use one tile and open **Material Library → All**.
Choose **Apply Weathered Painted Steel** before starting a layer or
**Insert Weathered Painted Steel** on a painted material. With a pack installed,
select its [steel asset](WORKFLOW.md) and choose **Use Paint Asset**.
Select Scratches and paint a mark. Adjust **Steel Settings → Wear** and
try **Rebake Material Maps**. Your scratches should stay in place.

**Build a material.** Choose **Material Designer Workspace** in the same
Material Painting panel or find it with F3. The graph has its own resolution.
**Repeats** affects the preview mesh only. Try a graph
from **Templates** or start with **New Material Graph**. Add Gradient Noise,
Gradient Map and Material Output with Shift A. Connect Height to Value, then
Color to Result. Name that output `color`. Connect Height to another Material
Output named `height`. Inspect the channels in 2D and preview on the mesh.
Use **Apply Material** to create an instance. Edit that layer's parameters
and choose **Regenerate** for subsequent changes. See the [graph walkthrough](STAGE_4.md),
[source and pattern nodes](DESIGNER_SOURCES.md), [filters and material operations](DESIGNER_FILTERS.md)
and [publishing and scripting](DESIGNER_EXCHANGE.md).

**Inspect a finished character.** Open `Stage5/Delivery/Character/Pip.blend`.
Check **Output → Texture Sets** on each painted object. Each material can keep its own
size and template. In **Output → Output Template**, review the selected map
routes. On a new stack choose **Output → Apply Preset → Separate PBR**
before the first delivery. If you have disabled every map, enable the ones
you want in **Output Template**. Choose **Export Textures** and check scope, filenames and
total size. With the original Pip selection and settings, expect 15 files
across four sets and five tiles. Use a fresh version. See [delivery](DELIVERY.md)
for custom shaders, normal orientation, ORM packing, padding and portable projects.

## Library and examples

In **Material Properties → Material Library**, open the gear, choose an install
folder and click **Queue Offline Packs**. Select the four archives under
`Stage5/Packs`. In **Downloads & Installs**, click **Install** beside each
pack you want, then choose the **Installed** filter in the browser. Add
`Stage4/Core.zip` separately with **Install Material Pack**. Install only
what you plan to use. For one test without installation, open
`Stage5/Examples/stylized.blend`, select Night elixir and toggle its Flare layer.

The [catalog guide](LAUNCH.md) lists the five archives, examples, thumbnails
and remaining search gaps. The local candidate set has 970 unique entries.
Distribution review is still open. Keep archives for repair. See
[browsing](LIBRARY.md), [offline installs](OFFLINE.md) and [online settings](ONLINE.md).
The hosted test used a loopback server. Public hosting and third-party feeds
are outside this local build.

## Choose a paint workflow

| Goal | Use | What stays editable |
| --- | --- | --- |
| Regular brush painting | Leave **Strokes** on Raster only | Pixels, masks and layers. Use normal undo. |
| Change individual marks later | **Strokes → Record Strokes** on an unlocked canvas, plain Draw in Mix or Erase Alpha, no textures, stencil or mirror | Each new recorded stroke after the last raster checkpoint. Ctrl erases. |
| Mix native tools with recorded Draw | Pause or use the indicated raster brush, paint, choose **Capture Raster Edits** and resume | The checkpoint preserves the full result at its recorded resolution. Earlier strokes are locked. |
| Add fitted trim or project an image | **N → Tool → Surface Tools** in the appropriate editor | Generated layer settings and supported surface handles. Keep manual fixes on a mask or separate layer. |

Recording is per canvas. The custom Draw renderer shows a guide while dragging
and commits on release. Esc cancels. Its brush response can differ from native
Draw. Select a numbered stroke to edit size, strength or angle. The eye toggles
the stroke and X deletes it. A 3D mark can only shrink within the surface area
captured at draw time. Textured tips, clone, smudge, mirrored painting and
sampling tools retain their raster result through checkpoints. They cannot be
rerun as fully parameterized strokes.

Each canvas supports up to 2,048 entries, eight checkpoints and 1 GiB of
history payload excluding the original. **Compact Stroke History** replaces
the editable sequence with its current result. Keep an earlier copy if you
might revisit those strokes. See [surface tools](SURFACE_TOOLS.md) for
fills, stitches, ribbons, decals, stencils, clone, stamps and particle trails.
[Integration examples](INTEGRATIONS.md) cover sculpt, sewing, pose, recorded
simulation fields and painterly effects.

## Resize or transfer

- Click the **pixel size** beside the UV name in Material Painting. Check
  the CPU estimate, then use **Resize Set**. Cancel in the dialog before
  committing. Replayable strokes rebuild. Raster originals and checkpoints
  retain their source detail. Allow extra time for baking. For a stale
  projection restore the high mesh, tile list and projection settings or
  rebake at the original size first.
- For a new unwrap, give the destination an active UV map and occupied
  material slot. Use the same tile list. In Object Mode select the destination
  first, then Shift-select the painted source. Choose **Transfer to Selected
  Mesh**. **Same Topology** needs matching vertex and face order. Otherwise
  align the base meshes in world space, choose **Closest Surface** and set
  **Max Distance**. Apply topology-changing modifiers on copies first.
- **Preview Transfer** selects the destination. Open an Image Editor beside
  the viewport. **Inspect Hits** shows green
  hits, red misses, amber ambiguities and blue backfaces. Fix holes on the
  preview, then **Accept**, or **Discard** to restore the previous material.
  Transferred brushwork is rasterized. The source retains its editable history.

## Mesh map reference

Use **Mesh Maps → Bake Mesh Maps → Check Meshes** before baking. Pick the
texture sets, UV tiles and maps. Projection controls the high mesh, cage and
rays. Choose **Only Changed Maps** for incremental updates. Use the Image
Editor to inspect a result and restore the previous canvas before painting.

| Maps | When to use them |
| --- | --- |
| Tangent, Object and World Normal | Tangent for shading, object for local direction, world for orientation relative to the scene. Check the target green-channel convention. |
| Position, UV Coverage | Position gradients and the painted UV footprint. Coverage is distinct from surface opacity. |
| Material ID, Object ID, Named Attribute | Select assigned parts or drive masks from mesh data. Use the matching ID pass for polygon fill. |
| Curvature, Cavity | Highlight convex edges and recesses. Check UV seams before increasing contrast. |
| Ambient Occlusion, Bent Normal, Thickness | Shadowing, open directions and shell depth. Check occluders, distance and thin surfaces. |
| Signed Height, Displacement | Project relief. Use a signed EXR route to retain negative values. Inspect automatic ray errors when rays miss. |
| Sculpt Layer Mask, Sculpt Relief, Sculpt Color | Capture the selected sculpt layer. Refresh after changing the source. |

## Existing projects and recovery

Classic painting remains available. To migrate, save a new project file and
choose **Convert a Copy to Editable Stack**. Verify the original shader,
linked inputs, UV layout, layer order and export channels before adopting it.
Make a local copy before editing linked materials. Recheck stale sculpt maps
after reopening. Never overwrite the only original file.

If recording refuses to resume, capture the raster changes on that canvas.
If an export has an empty list, apply an output preset per material or copy
one to the checked sets. For collisions include `{set}` and `{udim}`. If a
collected project loses an image, use **Relink by Hash**. After interruption
use **File → Recover → Auto Save** and save the recovered project separately.
Inspect the layer and its checkpoints before continuing. Undo cannot replace
a saved backup across sessions.

See [local qualification results](PRODUCTION_RESULTS.md) for performance,
recovery, hardware coverage and outstanding release checks.
