# Material Paint · Stage 3 review

Use the Release build in `~/Projects/build_gu/bin/blender`. The two editable files,
renders, exported maps and inspection screenshots are under
`~/Documents/ChatGPT/BlendPhys/Materials/Stage3`. The projects open without the
library. Add the library to browse and reuse the individual assets.

## Start with the helmet

1. Open `Projects/Racing Helmet.blend`. Select the painted mesh. In **Material Properties → Material Painting**, choose **Material Paint Workspace**. You can also find the command with F3. It copies an existing workspace the first time and leaves the original tabs in place.
2. Select **Scratches**. Look for **Scratches · Coverage** in the headers. Draw on the teal enamel with a Draw brush. The exposed steel and its rim should follow the new stroke. Try Undo, then paint in the other editor. Use **3D** or **UV** to maximize an editor and **Split** to return. Pin an Image Editor to keep its image fixed while selecting layers.
3. Select **Scratch edges**, expand **Mask & Effects** and find the reference to Scratches. **Inspect** solos its source channel. **Back to Reference** restores the previous solo and selects the consumer again. **Go to Source** is a plain selection jump.
4. Open **Mesh Maps → Bake Mesh Maps**. Use **Texture Sets** to check the resolution, UVs and scope. **Projection** has the source matching, cage and ray settings. Choose outputs in **Maps**. Run **Check Meshes** before committing. Change a radius and rebake with **Only Changed Maps**. Escape cancels a running queue. Inspect a result in an unpinned Image Editor and choose **Restore Previous Image** before painting again.
5. In the 3D header, **Inspect** can show the current channel, mask, tinted overlay or checker. **Neutral Lighting** exposes environment rotation. **Restore View** restores the previous shading and overlay state. The inspection texture uses at most 1024 pixels per side. Export and final evaluation use the texture set resolution.
6. For a character example, open `Projects/Jade Newt.blend`. Adjust **Soft mottling**, then toggle **Gold flecks** and **Smile** to separate the procedural variation from the brushwork. The matching subfolders beside both projects contain 16-bit PNG and float EXR outputs.

## On a new object

Start with a UV-unwrapped mesh and a material connected to a Principled BSDF.
Open **Material Properties → Material Painting → Material Paint Workspace**.
Choose **Resolution** per tile and **UDIM Tiles**. Leave the count at one for a
single image. To use nonconsecutive tiles, turn on **Custom** beside
**UDIM Tiles** and enter a list such as `1001, 1002, 1011`. Turning Custom
off clears that list and restores the previous count.
Choose **Start Painting** to create and select the first editable layer.
For older workflows with consecutive tiles, use **F3 → Set Up Classic Stack**
before starting a layer. Existing classic materials open as usual. Convert an
old stack on a copy.
The current live effects and reusable smart assets need a single tile. Sparse tiles
are available for canvas selection, mesh maps and evaluation.

To load the [114-item core](CORE.md), use **Material Properties → Material Library**.
Select the folder containing `Stage3/Core/pack.json`. Initial inspection takes longer
than a search. Use **Preview on Object** to try a compatible asset. Escape cancels it.
For drag insertion, use the **Material Assets** shelf in Texture Paint. Dropping
a regular Blender material from the generic Asset Browser uses Blender's regular
assignment behavior. See [browsing and offline storage](LIBRARY.md).

## Layer order and masks

- New layers appear above the selected layer. Drag the grip at the left of the row and read the destination in the status bar. Escape cancels the move. For a group, enable multiple selection and use the move arrows. A clipped pair or an anchor cannot be moved into an invalid order.
- The eye hides a layer. The lock protects its paint images. Solo isolates a layer. Search includes folder names. Select the folder button to include its children in a batch.
- **Add Layer Mask** gives a final painted mask. **Add Effect → Paint** creates another, independent editable mask inside the ordered effects. Choose **Paint This Effect** to target it and press again to return. Erase Alpha hides and Draw reveals. Neither target is the brush stencil.
- The bottom effect runs first. Mask effects combine into one field. Layer effects adjust a selected channel before compositing. Each row has bypass, opacity, duplicate, reset, reorder and remove actions. Reset keeps brush pixels. A mask source higher in the stack can multiply, replace, add, subtract or lighten the previous result.
- **Fill** can supply a uniform value or project an image using UV, object or triplanar coordinates. Object projection uses the local XY plane. Use negative tiling to flip the image and **Show Gizmo** for placement in 3D. A checker indicates unassigned image input. Where UVs overlap, the last mesh triangle supplies the projected value.
- **Generator** binds maps to the target. For a named source, select the lower layer and choose **Name Anchor**. On the higher layer choose **Add Reference** and a channel. References continue working after renaming. Removing a referenced layer offers cancellation, freezing or relinking.

## Saving and updating smart assets

Select a member of the folder and choose **Layer Operations → Create Smart Material**.
For a mask, choose **Mask & Effects → Create Smart Mask**. Review the included inputs,
maps to bind and local content. **Exclude Paint** leaves blank canvases, while
**Freeze Paint** captures local pixels and external references in the original UV
layout. Frozen pixels do not follow a different unwrap. Already rasterized layers,
baked coverage and live surface-pattern layers need conversion before publication.

Each insert has independent editable layers. **Reset** reapplies the stored recipe
and keeps hand paint. **Make Local** disconnects the instance. Use **Publish Next
Revision** to create another pack, then **Update** and choose its `asset.blend`
to review the changes. **Replace** accepts a different compatible recipe. If the
layer or effect layout conflicts, insert separately and compare. Opening a project
does not fetch updates.

## Output and timing

Use **Material Channels → Add Output Channel** for material opacity, emission, AO,
a tangent normal or a named scalar. Surface opacity is independent of painted layer
coverage. Choose the normal convention for authored input and export. Verify the
extra outputs with **Inspect** or **Output → Preview Export**. The live Principled
shader keeps its original connections. **Output → Merge & Flatten** performs each
operation on a copy. Inspect the reference-loss list before confirming.

The [runtime report](RUNTIME.md) distinguishes initial preview from full refinement.
A large final bake, full-quality 4K update or rasterized copy can still pause the UI.
The recorded pressure tests use scripted events. Physical pen feel, display latency
and drag feel on a tablet still need hands-on review.
