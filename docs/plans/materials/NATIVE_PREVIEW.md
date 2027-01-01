# Native texture paint in Gu (Beta)

**Start a new project.** Native painting is the default for new single-tile materials. Keep an
untouched master and its external files. Opening and saving a native project in
a build without these DNA fields can lose the stack. Legacy project conversion is unsupported.

## First project

1. Use a local material on a UV-unwrapped mesh. Open **Material Properties →
   Material Painting**, choose a resolution, leave the tile count at one and
   click **Start Painting (Beta)**. Developer Extras are unnecessary. Custom
   or multiple tile setup still creates a legacy stack.
2. Select a paint layer and its color canvas. Paint in Texture Paint mode. Add a
   mask, select it, paint a second stroke, then switch back to color. The panel
   shows the active image. Leave a layer hidden to check its contents later.
3. Save under a new name. Reopen in this Gu build. Check the visible result,
   reveal the hidden layer, inspect its mask, and try a fresh stroke and undo.
   Undo history starts over when the file opens.
4. On a material with a single Principled shader, use **Live** for incremental
   color, roughness and metallic updates while brushing or editing layers.
   Unlock a height channel before connecting to include signed height. A Bump
   node applies the painted height over your existing normal input. Click
   **Live** again if you unlock height after the first connection. Use
   **Publish** for a fixed snapshot. **Disconnect** restores the original links
   on an intact adapter. Edited or shared output images suspend live refresh.
   For unlinked color, roughness or metallic inputs, disconnect preserves edits
   to either the original socket or the Paint Coverage base. If both changed
   differently, set them to the same desired value before disconnecting.
   Older connections may also require matching the values manually.
   Check the output after scripting direct pixel edits or changing dependencies.
   For animated shader inputs, connect an animated source node before publishing.
   Direct animation on an unlinked input blocks publication. Move any animation
   you added to paint output nodes before disconnecting. Live paint follows keyframed
   channel values on main-thread frame changes. Background Cycles and EEVEE
   sequences are covered. Check threaded interactive rendering separately.
   Shared materials and collection instances sample the render UV of each
   mesh. Check that the painting UV and render UV match before painting.
   A new Publish replaces the connected output images. Live edits refresh
   those images in place.
5. **Merge to Copy** and **Flatten to Copy** create separate materials. Assign
   the result explicitly to inspect it. Merge keeps hidden copies of the sources.
   Flatten keeps the baked canvases. Both support standard channels and sparse
   tiles with available sources. Check the original before discarding any copy.

## Recorded strokes

On a color canvas or mask choose **Record Strokes**. Use Texture Paint in
the 3D Viewport or open the same image in the Image Editor in Paint mode. Use a simple Draw brush such as Paint Hard,
drag to paint and release to apply. Ctrl erases. Escape cancels the gesture
before any pixels change. The recorder uses circular dabs with brush radius,
spacing, strength and pressure. Choose Line to join the press and release
positions using the starting pressure. Space and Dots follow the drag.
For a Paint Curve, edit the path first and press Enter to record it.
The stored dabs use the current spacing and full pressure. Editing the path
later leaves the recorded stroke unchanged.
There is no brush preview during the drag.
Both editors accept still image mask tips with View Plane mapping,
fixed rotation and no mask pressure mapping. Choose Anchored and drag to
set the stamp radius. For color decals, use a still image on an sRGB byte
color canvas. The recorder saves the tinted RGB and alpha at release.
These strokes use the same history version as Clone.

In the Image Editor, select Clone and choose a clone image and offset.
Use single-tile byte color images with matching size and color space.
The offset rounds to a whole pixel. Cloning captures the sampled color
and opacity at release, so later changes to the source cannot alter replay.
Clone records use history version 2. Earlier builds cannot edit that history.
In the viewport, Ctrl-click to position the clone cursor and paint on an sRGB
byte canvas. Source colors are sampled before any destinations change.
For layer cloning, enable the checkbox in the viewport **Clone**
panel. Choose a separate single-tile sRGB byte image and a source UV map.
The source is sampled through that map instead of the cursor. Recording
rejects mask canvases and erasing with Clone. Switching the brush, texture
or clone image during a recorded drag cancels the gesture.

Viewport strokes and textured UV strokes store coverage per texel at release. Changing
the view, object or brush afterward does not move the stroke. For a gesture
across materials, turn on recording for each participating canvas first.
Each material needs a separate image. One undo restores every canvas. After
reopening, the histories can also be edited separately. Stay within 1,048,576
affected texels per gesture across all participating materials. Strength edits
are available on either type of stroke. Radius edits require untextured Image Editor Draw dabs.

Use **Surface Tools → Polygon Fill** to pick a face, connected element, UV
island or material slot. Hidden faces stop the flood. Across Texture Sets
requires independent, unlocked canvases. Replace clears visible coverage
on affected sets before applying the fill. The clear and fill are separate
recordings and undo together. Shared UV texels receive strength once.
Solid fills store up to 1,048,576 horizontal runs per operation. A full
2K Replace uses 4,096 runs. These version 3 histories require a build with
row replay support. Keep the original file when moving between builds.
For **Baked ID**, each participating set needs a packed float map with
the selected role (Material ID or Object ID). Multiple effects may share
one map. Picks outside coverage or ambiguous sources cancel the fill.

For **Ribbon** and **Stitches**, place points on the active set, drag to move
a point or Shift-drag its tangent. Backspace removes the last point. Enter
records coverage on the active canvas, Escape cancels. The record preserves
the resolved appearance when geometry or settings change. **Edit Points**
restores handles on the deformed surface. To adjust a saved path, choose
**Load**, change settings, then **Apply Settings** on the same row. Later
strokes replay in order. Restore hidden faces or changed topology first.

**Particle Trails** records rain, drips, cracks and impact scatter. Place
emitters, choose a world field and seed, then press Enter. Native trails
use Blender’s random generator, so a legacy seed can produce a different
pattern. The overlay marks the emitters. Reseeding and applying settings
replaces just that trail. A stroke can take at most 8,192 particle steps.

Expand **Recorded Strokes** to toggle individual gestures. The replay check
compares the canvas against the packed original with its prior strokes applied.
If other edits changed those pixels, further replay is refused. Use a separate
layer for ordinary strokes if you want to keep editing the history. Recorded
edits replace the image assigned to the native target. A separate reference
to an earlier image still shows that earlier revision.

## Filters and anchors

Use the texture icon next to a channel blend mode to add a pattern. Pick
**Low to High** to vary the channel value or **Use as Mask** to vary its
coverage. Choose a Link entry on another channel to share the same signal.
Each link keeps its own strength, inversion and low values. Enter a size
of at least 0.0001 and a whole seed from 0 to 16777215 for surface patterns.
New patterns use the active UVs. Remove dependent links before removing a
source. **Recalculate Original** bypasses the preserved migration signal.

In the selected layer, **Add Filter** offers a column for the layer mask and
each channel. Choose Fill, Levels, Color, Curve, Blur or Sharpen. Filters run in list
order. Use whole pixels from 1 to 512 for the radius, positive gamma and
exposures from −16 to 16. The experimental controls expose raw values.
An invalid setting stops evaluation until corrected.
For a Curve, adjust each input and output and click the handle name to cycle
through Auto, Vector and Clamped. Add Point splits the widest interval.
Keep at least two points with distinct inputs.

**Add Paint Mask Effect** creates a white mask at the current position in the
effect list. Use **Paint Mask** to target its alpha. Set Combine and Mix to
control how it interacts with earlier effects. A converted frozen reference
has its own packed mask image. Its threshold, edge width, mix, strength and
inversion remain editable. Its original pixels start locked.

Use **Add Mask Folder** to combine masks before mixing them into the layer.
Choose **Move to** on each mask in the order you want them applied. **Move
Out of Folder** appends the mask to the layer. Empty a folder before removing it.

Use **Add Procedural Mask** for noise, scratches, skin variation, pores,
veins, scale ridges, fabric weave or wood grain. Frequency controls the
spacing in UV space. Use a positive number up to 4096. Change the seed for
another pattern or adjust rotation in radians where available. To convert
these masks from a legacy material, pass the longest object dimension as
`reference_size` to `convert_copy`. Resizing the model later keeps the same
UV spacing. Slope and Directional Falloff use packed object-space normals.
Set a nonzero direction with the three axis controls.
Dust and snow also use normals. Mud and moss need both normals and position.
These four masks use ambient occlusion when present. Refresh stale tiles
before conversion. For elevation, mud and moss, pass `bounds=(dx, dy, dz)`
to `convert_copy` using the local bounding box extents along each axis.
Directional streaks use packed positions. Runoff also needs packed normals
and uses occlusion if available. Directions default to local object space.
For world-space generators, pass `world_matrix=obj.matrix_world.copy()` to
`convert_copy`. Direction remains editable in world space at binding. The
matrix stays fixed across later object transforms and shared instances.
Rebind when changing the reference pose. A zero scale axis prevents conversion.

For alternate UV, object and triplanar fills, conversion binds the mesh to
packed coordinates at the current resolution. The source texture remains
separate. Adjust tiling, rotation, addressing, offset, size and triplanar
sharpness in the layer. Reconvert from the original mesh after a topology
or UV change. A source change refreshes the entire projected tile because
one texel can appear on many disconnected islands.

Use **Add Breakup** on an anchor or threshold mask to vary the signal before
thresholding. Scale must be at least 0.01. Seed must be a whole number from
0 to 16,777,215. Set Breakup to zero to disable the noise.

Conversion can copy current packed mesh maps, including sparse tiles. Native
effects use the red channel for the signal and alpha for valid UV coverage.
These maps are snapshots of the original bake. Recheck them when the model
or UV layout changes. Stale or missing bakes block conversion.

Edge Band, Convex Wear, Recess Depth, Cavity Dirt, Thickness and Material ID
can use saved mesh maps. Threshold, transition width, breakup, strength and
inversion remain editable. Enter a whole number for Material ID. Creases
that need a new geometry calculation at a particular radius still require the
original project. The native copy uses the saved bake until it is replaced.

Choose **Add Anchor** on an upper layer to use a lower layer's coverage or
channel contribution as a mask. Color uses luminance. Adjust the threshold,
transition width and strength. Edge is an outer band from 0 to 32 pixels.
Mix ranges from 0 to 1. The eye temporarily disables an effect and the X
removes it. Each command keeps the current brush target selected.

For scripted changes to source pixels, update the image and run
`bpy.ops.paint.native_schedule(live=True, tile=1001)` in a window with Live
enabled. This refreshes all connected shader outputs for that tile. A later source
edit, a shared output or a disconnected adapter can discard the pending job.
Use a synchronous export for a standalone deliverable.

Use **Save Material Asset** for an independent material library file. Pack
all source tiles first. The writer snapshots dirty paint, including hidden
canvases, and checks recorded originals before publishing a new directory.
External shader images and delivery overrides must be packed and saved.
Append the asset for a local editable copy.
Give successive exports from the same source increasing revision numbers.
Append a newer asset, select the earlier local version and choose **Update
Asset Settings**. This compares each stored component to its previous
baseline. Local changes win conflicts. Updates preserve images, histories,
names, extra layers and the active canvas. Keep the same managed order,
identities and resolution. A changed layout requires a separate append.
**Reset Settings** restores the latest stored settings offline. **Disconnect
Asset** removes the baseline. Both operations support undo.

Use **Portable Project** to collect an offline copy including hidden native
layers. Collection checks the stored images of inactive materials too.
Pack all tiles of a partially packed image before collecting. Verify the
copy with the original library unavailable before moving your working file.

Use **Inspect Channel** in Material Properties to evaluate a channel and tile at
full resolution. Select the new image by name in the Image Editor. Each inspection
suggests an unused name. Use **Export EXR** with a new absolute directory to
write all maps without replacing an earlier delivery.

Use **Output Template** to apply a preset or route individual channels to RGBA.
**Export Textures** writes a new version folder with a manifest and decoded
file checks. Choose **Include in Batch** per material for object and selection
exports. Paint Only uses the native resolution and the available UDIM numbers.
Choose **Material Channels** to composite over constant Principled inputs,
including Value and RGB nodes. The coverage route still reports paint coverage.
Use a shader bake for procedural inputs or linked normals.
For **Bake Shader**, select the source UV map and use a material with one
Principled shader. Apply **Unlit** for an RGBA output. Cycles uses a temporary
copy with freshly evaluated native paint, even if the original shader is
disconnected from the stack or still shows an older published image.
Use **Add Map Override** in Output Template for a delivery-only replacement.
Regular images repeat per tile. Tiled images need every requested tile.
Pack overrides before migration. Bake Shader reads the actual shader and
ignores template overrides.
Route a custom channel by its identifier. Use linear EXR for signed values.
The export pauses between files for cancellation. Keep the scene and frame
unchanged until it finishes.

The shader can be disconnected throughout painting and export. To inspect the
active material in Gu's Python console, supply a new image name and an unused
absolute directory. Export writes EXR maps including height and derived normals.

```python
import bpy
bpy.ops.paint.native_evaluate(channel="roughness", tile=1001, output="Roughness check")
bpy.ops.paint.native_export(directory="/tmp/gu-paint-test-01")
```

## Older files

The developer importer in `tools/painting/native_import.py` is separate from
normal loading. In a disposable copy, add the checkout's `tools/painting`
directory to the Python path. Inspect the active material before conversion.

```python
import native_import
source = bpy.context.object.active_material
problems = tuple(native_import.issues(source))
print(problems)
if not problems:
    candidate = native_import.convert_copy(source)
    print(candidate.name)
```

The importer creates an unassigned material. It traces and detaches the managed
output chains on the copy, keeping the artist's original inputs. Compare all
channels and layer sources before using the candidate. A clean preflight cannot
guarantee equivalence for hand-edited graphs. Some procedural layers, animated
materials, custom outputs, nested effects and external references remain outside
the tested conversion set. Keep those projects on the existing workflow.
For an active material action, the importer copies the action and remaps
layer and group opacity, layer color, filter mix and generator strength
to stable native IDs. Drivers, NLA and unsupported paths block conversion.

For live procedural channel patterns, conversion binds the mesh coordinates,
normal and artist controls at import. Rebind from the original project after
geometry changes. The original signal preserves the exact Cycles margins at
the imported settings. Changing size, seed or rotation evaluates the native
pattern over the bound inputs. At UV island edges this can differ from a
fresh Cycles bake, which extends margins after shading. Returning to the
original settings restores the stored signal. Image-based patterns still
require the legacy workflow.

The reader can convert ordinary legacy Draw and erase histories. It copies
the original canvas and resolves each recorded gesture into per-tile coverage.
A native replay must reproduce the saved pixels exactly. Toggles and strength
edits remain available. Radius, scatter and angle are fixed during migration.
Keep the original project for these settings, animated histories and raster
checkpoints. Conversion can refuse large or damaged histories.

## When something goes wrong

- Run **Check Stored Paint Sources** on the active material. This reads the
  packed or external image behind every referenced tile, including masks and
  hidden layers. It checks decoding and resolution independently of cached
  pixels. It reports unsaved images separately. It cannot detect every wrong
  pixel in an otherwise readable file. Check other materials separately.
- If an image fails, preserve the project and any external files. Use **Save
  Copy** to keep edits on an intact tile. A damaged packed tile can still be
  present in that copy. Restore the affected source from a known good revision.
- If replacement fails, keep the recovery file named in the error. After an
  interruption also look for a sibling ending in `@` or `.1@`. On Linux an
  interrupted file swap can leave the previous version there. Copy candidates
  to distinct names ending in `.blend` and check each before resuming work.

- If saving reports a missing tile or an unsaved external image, keep the session
  open. Preserve the previous file. Restore the missing source or save the edited
  external image separately. Retry to a new path and check it in another process.
  Save Copy can include dirty external native sources while retaining the current
  session's pending edits. It does not collect every clean external dependency.
- Making a linked material local can leave its images linked. Make each
  source image and mask local as well, pack the images, and verify a new
  copy with the library offline before relying on it.
- Keep file versions enabled. After a bad save, copy the previous `.blend1` to a
  separate `.blend` file before reopening it. For an interrupted session use
  **File → Recover → Auto Save** and save the recovered project under a new name.
  Check the hidden layers and masks as well as the shader. A snapshot can be stale.
- If an adapter is damaged, preserve its wiring. Export from the stack and test
  reconnection on a separate material. Deleting artist nodes is unnecessary.

## Qualification

See [the implementation checklist](../NATIVE_LAYER_BACKENDS_PLAN.md) and
[baseline measurements](NATIVE_BASELINE.md). The background regression scripts
live in `tests/python/sculpt_paint/materials`. Long tests accept these arguments
after Blender's `--` separator and require unused output paths.

| Script | Arguments | Checks |
| --- | --- | --- |
| native_recovery.py | None | Five independent factory sessions, projected strokes across materials and UDIMs, mask erase, undo, redo, current file, backup, Cycles and EXR |
| native_short_write.py | `--faults` | Linux and strace, failed saves and interruption during replacement |
| native_endurance.py | `1800 session.jsonl` | Projection, evaluation, undo, redo, reload and resident memory |
| native_io.py | `io.json 2048` | Two sparse tiles with patch and dense saves, exact pixel checks |
| native_publish.py | `--eevee` | Cycles and EEVEE snapshots, link preservation and tile reload |
| native_import_test.py | Frozen corpus directory | Independent copies and rejection of altered inputs |

Run foreground tests only in isolated factory sessions with their own preferences
and temporary directories. The scripts close their test windows. For timed recovery
run `native_autosave.py` with `DIR --immediate` in the window and `DIR --verify`
in a separate background process using the same directory.
