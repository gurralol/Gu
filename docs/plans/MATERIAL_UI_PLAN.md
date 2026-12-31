# Material Paint and Designer UI adjustments

Keep a record of each walkthrough, the change agreed with the artist and the
test that proves it works. Follow the [UI review standard](MATERIALS_PLAN.md#usability-standard-for-every-ui-change).
Each checked item represents one tested change.

## 01 · Starting with a new material

**Observed on the default cube.** With UVs and a basic material ready, the
Material Painting panel offered ten choices together. The artist had to
guess whether to open a workspace, prepare a stack, select a texture set
or apply a sample. Opening Paint alone left the cube without a first layer.

- [x] **UI.1** Separate the choice of workspace from the first paint canvas.

### Walkthrough

1. On a new material, open **Material Properties → Material Painting**.
   Choose **Material Paint Workspace** or **Material Designer Workspace**.
   Both are also available through F3. Layout stays available.
2. In Paint, set **Resolution** in pixels per side of each tile. Leave
   **UDIM Tiles** at one for a single image. Entering this workspace
   makes no paint images or layers.
3. Click **Start Painting**. An editable layer appears above the existing
   material. Both editors name the same target, initially **Paint 1 · Coverage**.
   Returning to a painted material resumes the existing stack.
4. For nonconsecutive tile numbers, turn on **Custom** beside **UDIM Tiles**
   before pressing Start Painting. Texture Paint's **Layers** popover also
   provides canvas setup outside the new workspace.
5. On a fresh material, choose Designer to start graph work directly.
   The graph has its own working resolution and preview size. **Repeats**
   on the preview mesh changes how often the pattern appears. Applying a
   graph to an existing paint set uses that set's canvas and tiles.

| Control | Where to find it |
| --- | --- |
| Resolution and UDIM Tiles | In Paint before creating the first layer. For an existing editable set, click the pixel size to resize. |
| UDIM List | Turn on Custom and enter `1001, 1002, 1011` for a gap. Turn it off to clear the list and restore the previous count. |
| Set Up Editable Stack | Start Painting creates this type of layer by default. |
| Set Up Classic Stack | F3 search on an unpainted material with consecutive tiles. Existing classic files keep their original workflow. |
| Texture Sets | Below the slots in Paint when the mesh uses multiple materials. Also available in Output on editable sets. |
| Material Assets | Browse Material Library before setup or use the shelf above the layer list after setup. |
| Weathered Painted Steel | Material Library → All. Use Apply before setup or Insert on an existing layer. A registered preset takes precedence. |
| Surface Patterns | Available with the layer controls once a layer exists. |

### Results

- **Default cube, installed Release build.** Clicked both workspace buttons in
  separate factory sessions. The Paint panel opened with the two settings
  and a collapsed More Options section. Start Painting created one layer
  at the chosen resolution. Designer opened without initializing paint.
- **Automated coverage.** All 67 tests selected by
  `ctest --test-dir ../build_gu -R '^bl_(stylized_paint_ui|paint_stack|material_paint_|material_designer_|surface_patterns|texture_paint)'`
  passed. The UI test also passed with shared and linked materials, missing
  UVs, no material, a disconnected shader, duplicate tiles and a valid
  nonconsecutive list. Opening the panel alone creates no stack.
- **Foreground coverage.** Run each of `paint_start_live.py`,
  `workspace_live.py` and `designer_workspace_live.py` from
  `tests/python/sculpt_paint/materials/` with the installed Gu executable,
  `--factory-startup --enable-event-simulate -P SCRIPT -- OUTPUT_DIRECTORY`
  and a fresh user profile. The stroke test compares actual pixels after
  undo, redo, save, reopen and returning from Designer. The other tests
  exercise masks, switching material slots, UDIMs, workspace layouts and
  Designer previews. Checked both standard and 125% UI scale.
- **Stability note.** One test session crashed in Blender's GPU resource
  cleanup during a UI scale change while the background suite ran. The
  next five runs passed, including pixel comparisons. The cause remains
  unconfirmed. Keep this case in future reviews. No renderer changes were made.
- **Review images.** See `~/Documents/ChatGPT/Gu/Materials/UI/01/` for the
  workspace choices, setup, advanced options, first layer, stroke and Designer.

## 02 · Keeping canvas setup focused

**Observed during the second cube walkthrough.** More Options still suggested
that the artist needed to understand asset selection, texture sets, legacy stacks
and a sample preset to start painting. Only resolution and tile numbering
determine the canvas for this task.

- [x] **UI.2** End the first canvas panel at Start Painting. Put custom numbers
  beside the tile count and group other commands with their targets.

### Results

- Clicked through the factory General cube with **1024** and **one tile**.
  The panel shows three rows. The last row creates one editable layer.
  The count has enough room for the full UDIM Tiles label in the narrow panel.
- Checked **Custom** with duplicate input and then `1001, 1002, 1011`.
  Invalid numbers block creation. The valid list created exactly those three
  tiles. Switching back to a count clears the list. Existing lists and
  scripts use the same stored values.
- Added a second material and opened Texture Sets from below the slots.
  Duplicate slots for one material share a single set. Chose **Set Up Classic
  Stack** from F3 on a fresh material and checked the classic layer.
- The Material Library and Material Assets controls share the built-in steel
  preset when the matching library item is unavailable. An installed copy
  replaces the shortcut in the library. Filtering and tile checks still apply.
  Clicked Insert through Material Assets in a clean profile. It added six
  layers on a copy and preserved the original paint layer.
- All 58 selected tests passed on the installed build with
  `ctest --test-dir ../build_gu -R '^bl_(stylized_paint_ui|paint_stack|material_paint_|material_library_shelf|material_library_browser|material_library_views|surface_patterns|texture_paint)'`.
  Repeated the foreground `paint_start_live.py` check at standard and 125%
  scale. The 757 painted pixels survived redo, reopening and a Designer round
  trip. Undo restored the blank canvas. Review images are in
  `~/Documents/ChatGPT/Gu/Materials/UI/02/`. These checks used Linux and the
  factory layout. Custom layouts and other platforms remain untested.

## 03 · Crevices and edge wear

**Observed on a cube with a recessed top.** An orange Fine Grain layer with
Height linked to Base Color covered the floor of the recess. The manual
Cavity bake left diagonal cuts across the walls. Curvature Breakup covered
the flat exterior even with Breakup at zero. The artist wanted to adjust
the reach of each mask and see its source directly on the object.

- [x] **UI.3** Generate continuous cavity and curvature bands on demand,
  expose Radius at the generator, and inspect its raw input in the viewport.

### Walkthrough

1. Select the orange layer. In **Mask & Effects → Generator**, choose
   **Recess Depth** for inside corners or **Edge Band** for exposed edges.
   The effect controls the whole layer, including the linked Height.
   No separate painted mask or manual bake is required.
2. Set **Radius** in texture pixels to control the reach. The default is
   six. Each generator has its own radius. Use **Threshold** and
   **Transition** to tune the falloff inside the band.
3. Use the **eye** beside Radius to see the raw Cavity or Curvature map
   on the mesh. Click it again to return to the material. The workspace
   header's **Inspect → Mask** shows the combined mask after effects.
   **Mesh Maps → Inspect** opens the shared bake in the Image Editor.
4. Choose **Curvature Breakup** for irregular wear. At zero Breakup the
   generator adds no noise. The layer's own Fine Grain remains visible
   where the mask reveals it.
5. If a valid manual map exists, turn off **Use Baked Cavity** or
   **Use Baked Curvature** to use a local radius. This keeps the original
   image for other consumers. Turn the option back on to use that bake.
   To update an older manual map, bake it again with **Curvature From**
   set to **Geometry**.

### Results

- Compared the raw automatic and manual maps at the same radius on a
  1024-pixel tray. Both gave the same profile across each wall. Connected
  flat faces share the falloff, including the two triangles of a skewed
  UV quad. Disconnected geometry stays separate. The shader pads empty
  texels at the UV cuts to keep the middle of the band continuous.
- Checked a missing bound UV, reversing the fold after adding the
  generator, zero Breakup with different seeds, inverted masks, a wide
  transition, independent radii, duplicate and reset, preserving a stale
  manual bake, and saving and reopening a local override.
- In the factory Material Paint workspace, added Recess Depth, undid and
  redid it, changed the radius with the source visible and removed an
  inspected Curvature Breakup effect. The Image Editor kept the paint
  canvas. Tested clicks in a 326-pixel Properties area at normal and
  125% UI scale. Repeat with `tests/python/sculpt_paint/materials/crease_live.py`
  using the same launch options as UI.1.
- All 77 selected tests passed on the installed build with
  `ctest --test-dir ../build_gu -R '^bl_(texture_paint|stylized_paint|paint_stack|material_paint_|material_library_(views|shelf|browser)|surface_patterns|material_designer_)' --output-on-failure`.
  The one-material example and review images are in
  `~/Documents/ChatGPT/Gu/Materials/UI/03/`. Reopened `Recessed Tray.blend`
  and confirmed that changing Radius from 18 to 6 reduced coverage and that
  the orange color and linked Height had identical coverage.
- This walkthrough covers editable single-tile materials on Linux.
  The classic stack retains its earlier map behavior. A new radius can
  take seconds on dense geometry. Repeated radii use a bounded cache.
  Other platforms and very large production meshes remain untested.

## 04 · Wide Recess Depth on shallow walls

- [x] **UI.4** Measure inward creases independently of the outward rim.

On the artist's recessed cube, a wide radius reached across the floor but
stopped halfway up the wall. The strongest signed bend switched from the
inside corner to the outside lip. Cavity now keeps the strongest inward
response separately. Curvature still reports the signed bend.

### Results

- The previous baker returned zero near the rim on a 16-texel wall at
  radius 24. With equal UV scale, the new profile matches the corresponding
  floor samples all the way up the wall. The top surface stays clear.
  The generator also passed a 64-pixel radius test on a 32-texel wall.
- In the installed workspace, checked the raw map at radius 64 and 6 on
  the 1024-pixel tray, including undo, redo and returning to the canvas.
  Review images are in `~/Documents/ChatGPT/Gu/Materials/UI/04/`.
- All 77 tests from the UI.3 selection passed on the installed build.
- The radius is in texture pixels. Unequal UV scale can still produce
  different physical distances. Switch off **Use Baked Cavity** or rebake
  a manually saved map to replace its old profile. The thin viewport
  outline, adjustable bleed and surface blur remain separate follow-ups.

## 05 · One eye for both editors

- [x] **UI.5** Make the Mesh Maps eye and the generator eye use the same
  preview toggle in Material Paint.

1. Click either eye to see its source in the 3D Viewport and Image Editor
   together. Mesh Maps shows the selected bake. The generator shows the
   map it actually uses, including its local radius. Keep both views in sync.
2. Highlight the active eye and name the map in both editors. Switching
   sources keeps the original return state. Clicking the active eye again
   restores the material view, previous image, editor mode and paint target.
   Remove the separate restore button where the toggle replaces it.
3. Check split and maximized layouts, pinned images, missing maps, material
   changes, effect removal and save/reopen. Verify that the next stroke
   still goes to the original canvas and never changes the bake.

## 06 · Layer masks that work like paint layers

- [x] **UI.6** Give each paint layer a mask stack with the same list,
  add controls and folder behavior as the main layer stack.

1. Keep **Add Layer Mask** available after the first mask. Add a new
   independent mask above the selection and select it. Use familiar rows
   with thumbnails, names, visibility, opacity, duplicate, reorder and remove.
2. Offer painted masks, generators, patterns and mesh maps from the same
   add menu. For a baked Cavity map, select the existing paint layer,
   choose **Add Layer Mask → Cavity** and use its grayscale pixels directly
   across all layer channels. List available bakes by name with thumbnails.
   Preserve intermediate grays without applying a threshold, remapping the
   values, creating a fill layer or requiring a generator or another bake.
   Show settings for the selected item. Keep the parent paint
   layer visible and identify the current stroke target in both editors.
3. Allow collapsible folders, group visibility and reordering. Make the
   combine mode explicit. For example, multiply noise over Recess Depth
   to break up coverage only inside crevices. Preview individual masks
   and the combined result using the synchronized eye behavior.
4. Preserve existing masks, effect order and painted pixels. Verify two
   painted masks can be edited independently, then grouped with a generator.
   Check undo/redo, save/reopen, deletion, narrow panels and larger UI scale.
   Check disclosure arrow contrast in the artist's theme.

### Using the mask stack

- Select an editable single-tile layer. Under **Mask & Effects**, choose
  **Add Layer Mask → Cavity**. The map appears when a current Cavity
  image is available. The mask reads the current map by role, so rebaking
  Cavity updates its source. Existing Recess Depth effects remain in the
  stack. Disable them first to see the baked mask on its own.
- Choose **Add Layer Mask → Pattern → Noise** to multiply noise over
  the selected mask. The row eye shows a single mask. The eye next to
  **Add Layer Mask** shows the combined result. Click the same eye to
  resume painting. Pinned images stay put.
- Select a mask and choose **Add Layer Mask → Mask Folder** to wrap it.
  Add more masks with the folder selected. The folder icon on a mask
  moves it into the nearest folder. The parent icon moves it back out.
  Folders have one level. Removing a folder keeps its children.
- A painted mask starts white. Use Erase Alpha to hide areas and Draw
  to reveal them. Select its row to paint it, or toggle **Paint This Mask**
  off to return to the layer canvas. Previously saved painted layer masks
  keep their original controls and combine with this stack.

### Verification for UI.5 and UI.6

- All 77 tests in the painting and material selection passed. A grayscale
  ramp retained its values across color, height, roughness and metallic.
- In a separate factory workspace on the installed build, the 1024 px
  tray passed paired preview, pinned editor, mask undo/redo, two painted
  targets, solo and combined preview, and saving during inspection.
  Reopening restored the painted mask. Checked the default theme at
  standard scale and 125%. Custom theme contrast remains unverified.

## Next walkthrough notes

- Discuss whether **Apply Material** in Designer should offer paint canvas
  settings when it creates a new set. This pass leaves that action's
  existing defaults in place. To choose the canvas first, start in Paint
  and then apply the graph to the prepared set.

## 07 · Mesh map walkthrough notes

- [x] **UI.7a** Preserve manual bake settings on **Rebake Material Maps**.
  The first tray screenshot shows Cavity baked at 64 texels. Pressing
  Rebake alone produces the much narrower band in the second screenshot.
  The command forces the automatic Curvature, Cavity and AO pass, which
  uses 6 texels for creases. Repeat the last successful settings for each
  map, preserve unrelated maps, and check that the Cavity pixels match
  before and after rebaking an unchanged tray, including after reopening.
- [x] **UI.7b** Investigate thin light outlines in the 3D Cavity preview.
  Both screenshots show lines across the black rim at coplanar joins
  and along exterior edges. Compare raw texels, UV borders, the combined
  mask and viewport sampling before attributing the lines to the bake.
  In the combined preview with only Cavity at full opacity, the lines
  across the flat rim disappear. The outer silhouette still has a thin
  outline and the floor-to-wall join has a dotted dark seam. Compare
  the raw preview's checkerboard alpha blend against the opaque combined
  preview, and test UV padding at the inner seam separately.
  Switching back to **Mesh Maps → Inspect → Cavity** with the same
  layer mask still enabled brings back the bright rim joins and exterior
  face boundaries. Use these two eyes as a repeatable comparison.
  In Recess Depth, the artist also sees the white lines with **Use Baked
  Cavity** enabled and reports that they disappear with it disabled.
  Compare manual and automatic sources at matching radii in the same
  preview, especially coverage alpha and padding around UV islands.
- [x] **UI.7c** Make Polygon Fill recognize the selected painted mask
  in the new stack. The header shows **Paint 1 · Mask 1**, but Surface
  Tools asks for a paint mask because region_image rejects edit_effect.
  Test Add, Subtract, Replace and undo with two painted masks, keeping
  other masks, baked maps and layer coverage intact.
- [x] **UI.7d** Investigate low viewport FPS after restart with Vulkan
  selected in both Eevee and Workbench. Compare orbiting the same tray
  in Texture Paint and Object Mode with the same shading and previews
  off. Separate navigation from stroke latency before attributing a cause.
  Reported setup is one fill layer with Fine Grain on Base Color,
  Recess Depth and a painted mask. Reproduce with that minimal stack.
  Orbiting the same mesh in Object Mode felt only slightly smoother.
  Compare Material Paint and Layout on that scene with identical shading
  before changing graphics backends.
  Deleting the painted cube restored responsiveness. Compare hiding
  the restored cube with deleting it to distinguish visible drawing
  from work that continues while the object stays in the scene.
  Hiding the restored cube with H did not restore performance. Check
  for repeated updates with no paint input and compare against a plain
  material on the same mesh.
  Switching to Layout with the cube visible did not improve orbiting.
  Test the same object with the material temporarily unlinked.
  Unlinking the material with X restored smooth orbiting on the same
  cube. Profile the attached material with and without Recess Depth,
  painted mask and Fine Grain independently. Check idle refresh counts.
  Disabling Recess Depth alone may have helped slightly. Geometry
  notifications can still queue disabled crease generators. Measure actual
  work before attributing the slowdown to a particular mask.
  Key reproduction: unchecking both masks leaves lag. Removing just
  Recess Depth with X restores smooth orbiting with the material still
  attached. Compare enabled, disabled and removed states. Check for
  geometry notifications triggered by publishing the derived mask,
  including whether the refresh queue settles after a single change.
  Acceptance requires responsive painting with both masks enabled. Test
  long strokes, quick dabs and erasing on the painted mask over Fine Grain
  and Recess Depth. Compare input-to-visible feedback and worst frame
  stalls against the same scene without the generator. Reuse unchanged
  geometry maps during strokes. Verify final mask accuracy, undo and save.
- [x] **UI.7e** Keep the entire Base Color swatch visible. The lower
  edge appears partly hidden behind Mix and Fine Grain in the supplied
  screenshot. Check visual spacing and click targets at narrow and wide
  panel widths and multiple UI scales, including Use Pattern as Mask.
  Keep scalar fields compact beside their labels and wrap controls
  cleanly when space is limited.
  The wider panel screenshot shows Roughness, Metallic and Height
  spanning the panel, with numbers at the far right. At this width
  try one row per channel with label, compact value, Mix, Pattern and
  lock. Keep Link Pattern From on its own row. Check that dragging the
  value and opening either menu have separate hit areas.
- [x] **UI.7f** Investigate the triangular gap in the orange band at
  the rear inside corner of the upper rim. Reproduce with Curvature Breakup
  and compare the raw source with the final material at the junction.
  Close-up shows a symmetric notch centered on the vertical inward
  crease where it meets the outward rim. Test whether strongest absolute
  signed curvature suppresses the outward band near the junction.

### UI.7 verification

- The installed build passed the 77 painting and material tests. The
  foreground tray also passed on Vulkan, including idle refresh checks,
  undo, redo, previews and reopening with the correct paint canvas.
- Before the fix, two-second samples recorded 28 mask publications with
  Recess Depth enabled and 46 with it disabled. The same test recorded
  zero in both states after the fix. Simple full-opacity Multiply masks
  now use the painted texture directly. Groups, filters and other blend
  modes retain ordered evaluation.
- New manual Cavity, Curvature and AO bakes store their own settings.
  Older bakes without a snapshot use the current dialog on first replay.
  Rebake an older Curvature map to regenerate the corrected corner profile.
- Polygon Fill changed 19,902 texels on a second painted mask in the
  foreground test. Undo and redo preserved the sibling mask.
- Checked 326 and 546 pixel Properties panels and 125% UI scale. Separate
  clicks opened the color picker and blend menu. One isolated test window
  crashed in GPU resource cleanup. The repeat and installed Vulkan
  walkthrough completed without that crash.
