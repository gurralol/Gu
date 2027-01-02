# Native painting — finish the artist workflow first

**Phase A, the B1 check, B2, B3.1 to B3.5, B4.1, B4.6 and B5.1 to B5.5 are complete.** Open: B5.6 (baking the
finished look), the optional B3.6 and B4.2, and Designer (B4.3 and B4.4), which is a later project. Saving brushes
moved to the brush library plan.
See the [feature check](PAINTING_AUDIT.md) for what works and what is missing.
See the [artist guide](materials/NATIVE_PREVIEW.md) and [implementation checks](NATIVE_LAYER_BACKENDS_PLAN.md).
Use the numbered steps and commit rules in Part I. Keep Phase A usable through
the remaining work. No legacy fallback, old project conversion or changes to
the artist's existing files.

## A — Finish everyday painting and remove the old backend

A1–A5 passed with factory settings and Developer Extras off. The local
build uses native painting exclusively. Existing Gu layer projects from the
old system are unsupported.

| Order | Work | What the artist must be able to do |
| --- | --- | --- |
| A1 | First stroke and preview · 18.3p | From a new mesh, create or choose a material, choose resolution and start painting in the current workspace. Show missing UVs with a direct way to fix them. Select the first canvas and brush, enter paint mode and see the stroke immediately in 3D and 2D. Connect a standard new material for live preview without overwriting custom shader links. |
| A2 | One layer interface · 18.3p | Keep the layer list, active material, channel, mask and brush target clear and synchronized across the workspace, Properties, viewport and Image Editor. Add, rename, select, duplicate, group, reorder, hide, lock and delete layers. Adjust opacity, blend and clipping. Paint and erase a mask, switch back to color and undo or redo each edit. Respect pinned images. |
| A3 | Finish a material · 18.2aa and 18.3p | Paint color, roughness, metallic and height. Add fills, filters and a stock material. Switch materials and return to the correct canvas. Inspect channels, preview the composite, render and export textures from the same revision. Show actionable errors for unavailable targets and failed output. |
| A4 | Remove the old Gu painting backend · 19.4a–b | Every available painting action uses the native stack. No legacy setup, hidden fallback or old evaluator remains in the build. |
| A5 | Save and continue · 19.1t subset | Save a copy with hidden paint and a partly erased mask, quit and reopen in a fresh process. Compare pixels and layer settings, reveal the layer, paint again, undo, redo and export. Verify the previous save remains usable after a failed write. |

### A4 removal checklist

1. Trace menus, search, shortcuts, texture sets, garment painting, shelf drops,
   workspace switching and scripting. Route supported actions to native commands.
   Remove unsupported actions and registrations, including custom UDIM setup
   if it still needs the old backend. Do not silently create a single tile.
2. Remove the old stack implementation, generated per-layer shader construction,
   Python compositing, duplicate state and runtime imports. Keep ordinary Blender
   image painting and the native output adapter. Never discard saved native
   content just because a control is unavailable.
3. Check a clean install for startup errors and stale operators. Run A1–A3
   again in that build, then A5. Verify the active workflow needs no old modules.

### Handoff to Phase B

The [source inventory and historical test registrations](../../tools/painting/phase_b/README.md)
are outside the runtime. These are required work for B1. The original source
at 76f46a16d5a provides the workflow reference. Do not copy the old evaluator
back into Gu.

| Deferred in A | Original steps | Restore in |
| --- | --- | --- |
| Custom UDIM creation and tile selection, full texture set operations, projection controls, recorded paths, stamps, clones and editing tools | 16, 18.3p | B2 |
| Shelf, library, catalog, browser, custom recipes, smart masks, asset updates and remote workflows | 18.2z, 18.2aa | B3 |
| Designer editing, complex mesh baking, sculpt transfer and simultaneous coverage, pattern controls, remaining procedural and style tools | 17.3aw, 18.2aa | B4 |
| Delivery templates, batch exports, portable packaging, advanced inspection, history, scripting and other integrations | 18.2aa, 18.3p | B5 |

The active checks cover Phase A and the native commands. The 92 earlier registrations,
now reviewed (two run again), include
historical migration cases and tests that require removed APIs. Review each
during B1 and restore functional coverage for each planned native workflow.
The complete suite, endurance runs and hardware checks remain Phase C work.

## B — Complete every planned painting feature

The full feature scope comes from [Painting](PAINTING_PLAN.md) sections 1–13,
[Materials](MATERIALS_PLAN.md) and [Native layer backends](NATIVE_LAYER_BACKENDS_PLAN.md)
Part I. Artist feedback can change the order. Every planned painting feature
must work natively by the end of B. Keep the old backend removed.

1. **B1 — Done 2027-01-01.** Results are in the [feature check](PAINTING_AUDIT.md).
   Original goal: **Reconcile the original plans.** Check each feature against the
   installed Phase A build, including previously completed steps that depended
   on the old backend. For each, record the native entry point and passing
   check or open a numbered implementation task. Include all A4 omissions.
   The groups below organize the work without limiting its scope.
2. **B2 — Painting and texture sets.** Finish brush controls, dynamics, mixing,
   previews, multichannel painting, masks, layers, projection and reprojection.
   Complete consecutive and custom UDIMs, cross-tile strokes, multi-material
   editing and batch setup. Verify 2D and 3D workflows and shortcuts (18.3p).
3. **B3 — Materials and libraries.** Finish custom smart materials and masks,
   asset creation, shelf and browser workflows, independent instances, local
   overrides, update, replace, reset, disconnect and offline reopen (18.2z,
   18.2aa). Keep recipe handling independent of old project conversion.
4. **B4 — Procedural authoring.** Complete Designer, mesh maps, generators,
   filters, anchors, surface patterns, sculpt-driven masks and stylization.
   Verify editing, deformation, regeneration and rebaking (17.3aw).
5. **B5 — Integration and delivery.** Finish every remaining UI and scripting
   entry point, preview, inspection, merge, flatten, baking, rendering, export,
   portable project and delivery workflow (18.2aa, 18.3p). Check that output
   matches the saved revision and editable sources survive reopening.

### Tasks from the B1 check

Build in this order: B2.1, B2.2, B3.1, B2.3, B2.4, the rest of B2, B4.1,
B5.1, B5.2, the rest of B3, B4.6, B5.3, B5.4, B5.5.
B4.5 and B4.7 are later ideas. B4.2 is optional. Each other task needs a
control an artist can reach and a passing check.

**B2 — Painting**

- [x] B2.1 Right-click palette with brushes and recent and saved colors, in both editors. Show the sliders the active brush uses.
- [x] B2.2 Multi-channel strokes: one brush stroke paints color, roughness, metallic and height together. Restore material presets for it.
- [x] B2.3 Polygon Fill tool for face, element, UV island, material and baked ID.
- [x] B2.4 Viewport tools for stamps, decals, projection and stencils, aligned clone, ribbons, stitches and trails, with editable handles.
- [x] B2.5 Choose UDIM tiles at Start Painting, including gaps, and add tiles later.
- [x] B2.6 Add images as fills, masks and grayscale patterns with their mapping controls.
- [x] B2.7 Duplicate groups, select several layers, isolate a layer and show thumbnails.
- [x] B2.8 Edit, re-aim and delete recorded strokes and paths in the panel.
- [x] B2.9 Show status, resolution and lock for every texture set on the object.
- [x] B2.10 Limit brushes by a mesh map. Verify the Clone and Mask brushes on native canvases.
- [x] B2.11 Change resolution and transfer paint to new UVs or topology on a copy.
- [x] B2.12 Recheck every feature that the [feature check](PAINTING_AUDIT.md) lists as working from code or direct
      calls. Start each from its real button, shortcut or menu in a window, look for other shortcuts that were lost
      with the old layer system, add a task for anything broken and correct the counts.

**B3 — Materials and libraries**

- [x] B3.1 Menus for the 18 smart masks and five core smart materials, with automatic maps.
- [x] B3.2 Restore pack validation, install and repair. This also fixes `bl_material_library_ledger` and the library tools.
- [x] B3.3 Material shelf with search, favorites, preview and drag and drop.
- [x] B3.4 Create smart materials and masks from layers, with independent instances, replace, update and reset.
- [x] B3.5 Publish materials and masks to a local library, and share it as one file. The item types for Designer
      graphs stay free. Saving brushes is part of the brush library plan, see below.
- [ ] B3.6 Optional online libraries.

Notes for the brush library plan. Saving the current brush was finished with a passing background test, then set
aside. It is on the local branch `wip/painting-b3.5-save-brush` and was never opened in a window. It adds
`material.library_save_brush` and `brush_picture` to `paint_own.py`, a button to `paint_shelf.py` and the test
`brushes` to `native_own.py`. All of these are in `scripts/startup/bl_operators/` and
`tests/python/sculpt_paint/materials/`. Brush work can reuse:

- `paint_shelf.py`: the asset shelf popover, categories, search, favorites, recent items, click and drag, and
  `equip`, which puts a stamp, decal or surface texture on a copy of the current brush.
- `paint_packs.py` and `material_pack.py`: adding, checking and repairing packs. The installed packs contain
  100 brushes, which work in the shelf.
- `paint_own.py`: the personal library. `store` saves a data-block with versions, `put_away` keeps replaced items,
  `encode` and `set_preview` store pictures, `photograph` takes a picture of the model, and
  `material.library_share` writes the whole library to a ZIP file.

**B4 — Procedural authoring**

- [x] B4.1 Mesh map baking panel with high-poly sources, cages, tiles, progress and stale map warnings.
- [x] B4.6 Six style presets and Convert to Paint. Restore the style pixel checks.

**B5 — Integration and delivery**

- [x] B5.1 Channel solo, mask overlay, checker and neutral light in the viewport.
- [x] B5.2 PNG, TGA and EXR export with packed presets and filename preview.
- [x] B5.3 Export several materials at once, custom export files, saved export settings and versioned folders.
      Baked shader output is its own task, B5.6.
- [x] B5.4 Save a copy with everything inside for another computer, and list what is missing. This is a simple version
      on top of Blender's packing, as the artist asked. Relinking moved files by content was left out; use
      External Data > Find Missing Files.
- [x] B5.5 Python commands for bake, validate, publish and batch export. See [Painting from a script](materials/PAINTING_SCRIPTS.md).
- [ ] B5.6 Bake the finished look of a material, with its nodes and the light of the scene, into a texture. The C++
      packer already accepts such a bake (`bake_uid`). The old code is `bake` in `material_delivery_sources.py`.

**Optional, after all other steps**

- [ ] B4.2 Sculpt masks, relief and color as live paint inputs. Set aside because the artist does not expect to
      use it. Unfinished code is on the local branch `wip/painting-b4.2-sculpt-inputs`. It builds, but its tests
      do not pass yet.

**Later ideas**

- [ ] B4.5 Flow, scale and density brushes for paint patterns, pattern baking and thumbnails.
- [ ] B4.7 Garment, recorded wear, pose and shared-pattern inputs.

**Later project: Designer**

Postponed, not dropped. The artist wants it later for many custom materials. Keep `tools/painting/phase_b` and
the C++ kernels as its starting point. The library must be able to take Designer materials later.

- [ ] B4.3 Designer editor, node library and previews on the native kernels.
- [ ] B4.4 Designer templates, groups, exchange and batch tools, and publishing graphs to the library.

**Phase B is complete** when every feature in B1 has a working native path and
a passing functional check, with no deferred features left except the optional B4.2,
the later ideas and the Designer project. Run the full Part I
character walkthrough across materials and UDIMs, including offline reopen,
hidden masks, undo, rendering and export. Resolve any missing functionality
before moving to C.

## C — Polish and optimization

- Refine spacing, icons, tooltips, shortcuts and responsiveness using feedback
  from real projects. Fix data loss or painting blockers immediately in any phase.
- Finish 19.1t. Exercise backups, autosave, failed writes, interrupted sessions,
  missing assets, long edits and recovery. Repeat the broad suite on the final
  build. The previous 158/158 run predates later changes.
- Profile and optimize measured bottlenecks under 19.2i. Repeat the 2K, 4K,
  sparse 8K and multi-channel benchmarks against the [baseline](materials/NATIVE_BASELINE.md).
  Run long tests in an agreed idle window.
- Keep actual device loss (17.6e) and physical pen-to-display timing open until
  appropriate equipment is available. Never reset the GPU driving the desktop.
  Record synthetic results separately. These checks do not block A or B.
- Finish 19.4c release verification, document recovery and rerun the full suite
  with legacy evaluation unavailable. No automatic push or production promotion.
  Start Part II sculpt layer hardening after the painting release gate.

Use disposable files and isolated profiles for checks. Run focused tests with
each change. Keep the artist's open session and working projects untouched.
