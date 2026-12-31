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
4. Use **More Options** only when needed. Texture Paint's **Layers**
   popover also gives access to setup outside the new workspace.
5. On a fresh material, choose Designer to start graph work directly.
   The graph has its own working resolution and preview size. **Repeats**
   on the preview mesh changes how often the pattern appears. Applying a
   graph to an existing paint set uses that set's canvas and tiles.

| Control | Where to find it |
| --- | --- |
| Resolution and UDIM Tiles | In Paint before creating the first layer. For an existing editable set, click the pixel size to resize. |
| UDIM List | More Options. Enter e.g. `1001, 1002, 1011`. The list replaces the count until cleared. |
| Set Up Editable Stack | Start Painting creates this type of layer by default. |
| Set Up Classic Stack | More Options with consecutive tiles. Existing classic files keep their original workflow. |
| Texture Sets | More Options before setup and beside the layer controls afterwards. |
| Material Assets | More Options in Texture Paint before setup, then above the layer list. |
| Weathered Painted Steel | More Options for a single tile, or Layer Operations on an existing compatible stack. |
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

## Next walkthrough notes

- Try the first layer on the user's own mesh. Record where the user looks
  for a fill, a mesh map and a mask, then agree on the next change.
- Discuss whether **Apply Material** in Designer should offer paint canvas
  settings when it creates a new set. This pass leaves that action's
  existing defaults in place. To choose the canvas first, start in Paint
  and then apply the graph to the prepared set.
