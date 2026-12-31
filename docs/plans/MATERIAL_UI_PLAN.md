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

## Next walkthrough notes

- Try the first layer on the user's own mesh. Record where the user looks
  for a fill, a mesh map and a mask, then agree on the next change.
- Discuss whether **Apply Material** in Designer should offer paint canvas
  settings when it creates a new set. This pass leaves that action's
  existing defaults in place. To choose the canvas first, start in Paint
  and then apply the graph to the prepared set.
