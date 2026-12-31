# Material Designer · Stage 4 review

Use the local Gu build at `~/Projects/build_gu/bin/blender`. The graph types and
the preview workspace are registered by this build. The examples, offline pack
and screenshots live under `~/Documents/ChatGPT/Gu/Materials/Stage4`.
The example projects include their inputs and work without installing the pack.

## Three projects to try

| Open | First edit | What to look for |
| --- | --- | --- |
| `Showcase/Brick.blend` | Select **Height** in the image header. Change **Brick Size** and **Chip Depth** under Parameters. | The pinned height view and lit cube respond. Set **Repeats** to 3 to check the joints in the preview. This leaves the paint tiles unchanged. Switch to Layout for the painted panel. |
| `Showcase/Smart.blend` | Change **Edge Wear** and **Dust Amount** on Cobalt and bronze. | The helmet uses curvature and ambient occlusion baked with the fittings present. Its racing stripes are separate paint layers. |
| `Clay/Glazed Clay.blend` | Inspect the **Gold inlay** mask in Material Paint, then switch to Material Designer and change **Glaze** or **Crack Density**. | The painted mask stays on the project layer. `Clay/Glaze` contains the published source and frozen maps. `Clay/Painted` contains the final exports. |

Designer previews the current graph. A layer in Paint has its **own parameter
values**. To update the existing layer, select it in Material Paint, edit its
controls and press **Regenerate**. Use **Apply Material** to insert a new
instance. This distinction keeps other uses of the same graph predictable.
The layer's graph-name button opens its definition.

## Start a graph

1. From Layout, use **F3 → Material Designer Workspace** or right-click a
   workspace tab and choose that command. The first visit copies an existing
   workspace with a node editor and viewport. The original workspace remains
   available. You can also choose Material Designer as an editor type directly.
2. Use **Templates** in the node editor header. Start with **Tileable Material**
   or one of the three examples. To start empty, use **F3 → New Material Graph**.
   The graph is an independent data-block. Save it with the project.
3. Press **Shift A** in the graph and use **Search**. Try Gradient Noise,
   a Gradient Map and a Material Output. Link Height to Value, then Color to
   Result. Name the output `color`. Add another Material Output and connect
   the same Height result to a channel named `height`. Use **Home** to frame
   the graph and **Ctrl Space** to maximize the editor.
4. Choose a channel in the Image Editor header to pin its pixels. The pin
   alongside the graph name instead keeps the editor on that graph. Use
   the scopes button for a histogram or the Image Editor sample tool for
   pixel values. Unpin to follow the selected Material Output again.
5. The 3D header offers plane, sphere, cylinder, cube and the selected UV
   mesh. **Preview on Object** next to Templates uses that mesh without
   changing its material. The studio shows approximate lighting. Use Material
   Preview or a render in Layout to judge the scene.
6. In the workspace's Properties column, open **Graph** for seed, tile width,
   repeat mode, preview size and working resolution. In a separate node
   editor use **N → Designer**. A fixed-size graph resamples to its caller's
   dimensions. A relative step doubles or halves both dimensions. ID maps
   use nearest sampling. Colors are linear, heights are signed and normals
   are encoded tangent vectors. Numeric values can drive grayscale color
   or masks. Use an explicit split or conversion for other types.
7. Select an operation and press **+** beside a parameter. Set its name,
   range, group, units and optional visibility condition. Save a preset to
   recall the exposed values. For a reusable fragment, select connected
   operation nodes and choose **Node → Make Material Group**. Leave output
   nodes and reroutes outside the selection. Click the group name to edit
   its contents. Use the parent arrow to return. **Add → Material Group**
   lists reusable graphs.

For worked examples of the 90 registered operations, see the guides to
[sources and patterns](DESIGNER_SOURCES.md) and [filters and material operations](DESIGNER_FILTERS.md).

## Use with paint

Select an editable UV mesh. The **Use in Paint** section offers actions for the
connected outputs. A single-channel fill affects only that channel. A generated
mask multiplies the active layer and keeps a separate painted mask. Filters read
the composited color through the selected layer. Brush alphas create a packed
tip for a Draw brush in Texture Paint. To inspect a mesh-aware graph, first
bake the required maps on the mesh in Material Paint. Applying an instance
can generate the basic curvature, cavity, AO, position, normal and coverage maps.

The current graph-to-paint workflow uses one UV tile and explicitly regenerates
packed images. Regenerate after changing its controls, rebaking inputs or
changing the paint beneath a filter. A brush tip remains a snapshot. The
preview pause button cancels pending refreshes. An operation already running on
the CPU finishes before the next UI event. Use a smaller preview or reduce
working resolution for large whole-image filters. The working-memory setting
limits individual passes. It does not bound the entire Blender process.

## Reuse and publish

- The [offline pack guide](OFFLINE.md) covers the 120 assets, installation,
  removal and counts. Use either `Core.zip` or the unpacked `Core` folder.
  This collection includes the Stage 3 core. Avoid registering both copies.
- **Publish** writes an editable local asset with its inputs, presets and a
  preview. The [author kit](AUTHOR_KIT.md) covers validation and revisions.
  Imported graphs default to independent copies. Tracking revisions is optional.
- **Publish Graph with Maps** includes editable source and full-precision
  EXRs. **Import Frozen Material** builds a packed Principled material.
  See [exchange and batch evaluation](DESIGNER_EXCHANGE.md) for automation.

The graph format belongs to Gu. Use exported textures to share a result
with another renderer. No Adobe application or online connection is required.
