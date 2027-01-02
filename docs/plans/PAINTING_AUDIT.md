# Painting feature check (B1)

Checked on 2027-01-01 against the installed build of 665bd7fe5e2 plus the layer
tree (480a65ac58f). Plan checkmarks were not accepted as evidence.

## Summary

| Status | First check | Corrected | Now | Meaning |
| --- | --- | --- | --- | --- |
| Works | 21 | 20 | 49 | Reachable in the interface, with a check |
| Engine only | 10 | 10 | 0 | The native engine has it, but no panel, menu or tool does |
| Partly works | 7 | 9 | 1 | Usable with important pieces missing |
| Removed | 20 | 20 | 8 | Worked in the old backend, has no native replacement |
| Never done | 3 | 3 | 3 | Reviews and hardware checks that were never run |
| **Total** | **61** | **61** | **61** | Related plan steps are grouped into one feature |

### Recheck from the real buttons (B2.12)

On 2027-01-02 all 21 features of the "Works" table were started in a window with simulated
clicks on their own buttons, menus and brushes. Large groups (optional channels, filters,
procedural masks, pattern layers) were sampled with one or two entries. Two did not fully work:

- **Live preview:** after **Disconnect from Shader**, **Show on Model** and **Reconnect Live
  Preview** disconnected again, because the button kept the options of the last command. Fixed
  for every paint command.
- **Painting in 2D:** an Image Editor opened beside the model stayed empty. It now shows the
  current layer in Paint mode.

Two worked but were hard to understand, and were improved: **Start Painting**, **Create Paint
UVs** and **Continue Painting** work from every mode, and choosing a surface pattern puts it on
the paint brush at once. The undo fault fixed in B2.11 also affected features in this table.
All buttons, menus and shortcuts of the painting panels refer to commands that exist. Record
Strokes was the only shortcut that lived in a file of the old layer system. `native_buttons`
covers these faults. Double-click to rename cannot be simulated and was checked with F2.

Everyday painting works. The largest gaps are:

1. **The library, smart material creation, mesh baking and Designer are gone.**
   Their old source is kept in `tools/painting/phase_b` as reference.

Some steps ticked in the [native plan](NATIVE_LAYER_BACKENDS_PLAN.md) therefore
describe engine work only. This applies to 16.4o–16.4aa and most of 18.2b–18.2y.

## Recommended order

1. **B2.1 and B2.2:** right-click palette, then multi-channel strokes.
2. **B3.1, pulled forward:** smart masks and the five smart materials. The
   commands work and `native_recipe` in `material_native.py` already makes the
   five maps they need on single-tile materials.
3. **B2.3 and B2.4:** polygon fill, then decals, stamps, clone and paths. The
   engine is ready; the work is the viewport tools.
4. **B2.7 to B2.11:** the rest of the layer tools.
5. **B4.1:** mesh baking, before custom smart materials. B4.2, sculpt inputs, is optional and comes last.
6. **B5.1 and B5.2:** inspection and export formats.
7. **B3.2 to B3.6:** packs, shelf and custom smart materials.
8. **B4.3 and B4.4:** Designer. This is the largest piece and is now a later project of its own.
   B4.6, the painting styles, comes before delivery. B4.5 and B4.7 are later ideas.
9. **B5.3 to B5.5:** delivery, portable projects and scripting.

The numbered tasks are in [Painting next steps](PAINTING_RESUME.md).

## Evidence

Plan references: P is [Painting](PAINTING_PLAN.md), M [Materials](MATERIALS_PLAN.md),
L [Material library](MATERIAL_LIBRARY_PLAN.md), S [Surface patterns](SURFACE_PATTERNS_PLAN.md).
Bare numbers are the native plan. Names such as `native_layer` are tests in
`tests/python/sculpt_paint/`. Background tests ran on this build on the same day: 55 of
56 painting and surface pattern tests passed, all but the ledger test. The window
tests `native_artist_live`, `native_ui` and `native_tree_live` also passed that
day. "Ran" means a one-off check for this audit.

### Works

| Feature | Plan | Evidence |
| --- | --- | --- |
| Start painting, unwrap, new material, paint in 3D and 2D | 18.3p1, 18.3p4 | `native_default`, `native_artist_live` |
| 20 stylized brushes with previews; flow, pressure, jitter, tilt, grain, taper | P1–P4 | `bl_stylized_paint_*` (assets, deposition, settings, ui, strokes) |
| Smudge, pickup and mixer brushes, seam continuity | P5 | `bl_stylized_paint_smear`, `_seam` |
| Stock Smear, Blur, Fill and Erase brushes on native canvases | P2 | Ran all in 3D and 2D on a color canvas: pixels changed |
| Surface pattern brushes | S1–S3 | `surface_patterns_strokes`, `_settings` |
| Layers, fills, groups, tree, rename, lock, hide, clip, delete, undo | P7.1–7.7, 18.3p5 | `native_layer`, `native_organize`, `native_move`, `native_tree_live` |
| Layer mask, Ctrl erase, invert, extra painted masks, mask folders | P7.4, P13.1 | `native_artist_live`, `native_ui`, `native_groups` |
| Color, roughness, metallic and height canvases, painted one at a time | P13.3 | `native_scalar`, `native_finish` |
| 31 optional shader channels | P13.3, M5.6 | `native_reach`, `native_custom` |
| Fill, levels, color, curve, blur and sharpen filters | P7.6, M5.4 | `native_reach`, `native_normals` |
| Eight procedural masks | 18.3d | `native_reach` |
| Follow another layer (anchors), breakup | M3.2, M5.5 | `native_ui`: adds and draws them. Pixel results are only covered by switched-off tests |
| Pattern layers and channel patterns, UV, object and triplanar | P12.1, P12.4–12.6, 18.3h–o | `native_reach` |
| Stylization layer with manual controls | P9.1–9.10 | `native_ui` and the pixel comparison in `native_style` |
| Weathered Painted Steel with its own maps | M3.3 | `native_finish` |
| Live preview, snapshot and disconnect; Cycles and EEVEE | 18.1 | `native_publish`, `native_live`, `native_independent` |
| Merge visible and flatten to a new material | P7.9, M5.8 | `native_flatten` |
| One stroke across several materials | P10.6 | `bl_paint_stack_multi_*` |
| Save, autosave, backup, recovery, source check | P7.10, P13.4, 19.1 | `native_save`, `native_recovery`, `native_sources` |
| Save Material Asset, update, reset and disconnect settings | P10.7, 18.2g–h | `native_asset` |
| EXR export with both normal conventions | P10.1, P10.2, 18.2a | `native_export`, `native_finish` |

### Engine only

`native_reach.py` is new. It runs these commands directly, without a window.

| Feature | Plan | Evidence | Task |
| --- | --- | --- | --- |
| Polygon Fill by face, element, UV island, material or baked ID | M12.1, 16.4o–q | Done: Polygon Fill tool, all five regions. `native_surface` and a window check | B2.3 |
| Ribbon and stitch paths | M12.2, M12.3, 16.4r–u | Done: tools with editable points. `native_surface`, ribbon in a window | B2.4 |
| Decals, projected images and stencils | M12.4, M12.5, 16.4v–w | Done: tools with editable placement, stencil and inverted stencil. `native_surface`, projection in a window | B2.4 |
| Material stamps: bolts, scars, seams, panels | M12.7, 16.4x | Done: Material Stamp tool, all four marks. `native_surface`, bolt in a window | B2.4 |
| Aligned clone across channels | M12.6, 16.4y | Done: Aligned Clone tool. `native_surface` | B2.4 |
| Rain, drip, crack and impact trails | M12.8, 16.4t | Done: Trails tool, all four patterns. `native_surface` | B2.4 |
| UDIM canvases: painting, layers, live output and export. Start Painting uses the tiles of the UVs or a typed list, and tiles can be added later | P10.5, M13.1 | `native_tiles`, `native_sparse`, `bl_paint_stack_multi_udim`. Start, paint, add a tile and undo in a window | B2.5 |
| 18 smart masks such as edge wear, dirt, dust and runoff | P8.5, P8.7, M7.2–7.5, 18.2x | Done: Smart Mask menu, maps made and reused automatically on one tile. `native_smart` and a window check | B3.1 |
| Five core smart materials: brass, leather, stone, pottery, wood | M7.5, 18.2y | Done: Smart Material menu. `native_smart` and a window check | B3.1 |
| Image textures as fills, channel values, masks or patterns, placed by UV, from above or box | M5.7, 17.2e, 17.3r | Done: Image in the layer, channel, mask and pattern menus. `native_images`, layer, mask and box placement in a window | B2.6 |

### Partly works

| Feature | Plan | Evidence | Task |
| --- | --- | --- | --- |
| Right-click palette | Requested | Done: favorites, recent and saved colors, values and the sliders of the brush. `native_palette` and a window check | B2.1 |
| Layer management | P7.3, M5.3 | Done: duplicate groups, select several, group, isolate and thumbnails. `native_select` and a window check. Mask buttons have no thumbnail | B2.7 |
| Stroke recording | M11.1–11.5, 16.4 | Done: strength, size, hide, delete and handles in the panel. `native_strokes` and a window check. **Correction:** this row said that recording worked. Record Strokes did nothing, because its mouse shortcut was in a file of the old layer system. Only direct calls had been checked | B2.8 |
| Several texture sets at once | M13.2, B2 | Done: start all materials together, with resolution, tiles, problems and a lock in the material list. Strokes cross materials and skip locked ones. `native_sets` and a window check | B2.9 |
| Mesh maps | P8.1–8.4, M6 | Done: Mesh Maps section with Multires, high-poly, collection and cage sources, progress, missed areas and out of date hints. `native_bake` and a window check | B4.1 |
| Channel inspection | P6.6, M5.9 | Done: Show menu with each channel, the selected layer, its mask, a UV checker and the mesh maps, plus a neutral light. Drawn over the viewport only. `native_view` and a window check | B5.1 |
| Export formats and presets | P10.3, P10.4, M13.3, M13.4 | Done: Export Textures writes PNG, 16-bit PNG, TGA and EXR, with packed presets for glTF, Unreal and Unity and a list of the file names first. `native_delivery` and a window check. Not opened in the other programs | B5.2 |

### Removed with the old backend

Evidence names an operator, panel or module that existed at 76f46a16d5a and is
absent from the installed build. All were removed in 5e55fee3af3 or 5a4ca1641ff.

| Feature | Plan | Evidence | Task |
| --- | --- | --- | --- |
| Multi-channel strokes with one brush | P6.3 | Done in 3D and 2D, with erase, fill, undo and recording off. `native_channels` and a window check | B2.2 |
| Six material brush presets | P6.8 | Done: Material Presets in the panel and palette. `native_channels` | B2.2 |
| Six style presets and Convert to Paint | P9.11, P9.12 | Done. Add Layer > Painting Style has the six looks, which stay adjustable. Convert to Paint makes a normal layer. `native_styles`, the restored pixel checks in `native_style` and a window check | B4.6 |
| Limit brushes by mesh map | P8.6 | Done: Limit Brush To, per material and UV tile, in 3D and 2D, with stripes in the view. `native_limit` and a window check | B2.10 |
| Flow, scale and density brushes on paint patterns. They remain in Sculpt Mode | S4.2, S4.3 | `paint.pattern_control` refuses outside Sculpt Mode (`surface_patterns.py:386`) | B4.5 |
| Pattern baking and pattern thumbnails for layers | P12.2, P12.3, S5.2 | `pattern_bake`, `channel_pattern_bake` | B4.5 |
| Change resolution, UV transfer and reprojection | M11.7–11.9 | Done: Change Resolution and Transfer Paint, always on a copy. `native_transfer` and a window check | B2.11 |
| Material shelf, search, favorites, drag and drop | L2–L4, M5.1 | Done for 714 of the 970 items: materials, smart materials, stamps, decals, surface textures, brushes and lights. `native_library` and a window check. Another 216 items are Designer graphs (B4.3), and 40 are old versions of masks, filters and patterns that Gu has built in | B3.3 |
| Material packs: validate, install, repair | L1, L5.4, L5.5 | Done: Material Library section with Add Materials, Check Files, Repair and remove. `native_packs`, three `bl_material_pack` cases and a window check | B3.2 |
| Create smart materials and masks; instances, replace, update | M3.1, M7.6, M7.7 | Done. Layers, groups and masks are saved to My Library and used on any model, with swap, update and reset. The 44 ready-made recipes work too. `native_own` and a window check | B3.4 |
| Publish graphs, brushes and materials to a library | L5.1–5.3, M8.10 | Done for materials and masks, with sharing as one file. `native_own`. Brushes moved to the brush library plan, and graphs belong to Designer (B4.3) | B3.5 |
| Online libraries | L6 | `hosted_library`, `browser_enqueue` | B3.6 |
| Material Designer editor, previews and parameters | M8 | `designer_new`, `SCENE_PT_designer`. C++ kernels remain | B4.3 |
| Designer node library | M9 | `material_nodes`, `material_graph` | B4.3 |
| Designer templates, groups, exchange and batch tools | M10 | `designer_template`, `graph_extract` | B4.4 |
| Sculpt masks, relief, strokes and color driving paint | M6.7, M15.1, 15.4p | `paint_sculpt_transfer` | B4.2, optional |
| Garment, recorded wear, pose and shared-pattern inputs | M15.2–15.5 | `input_layer`, `record_wear`, `shared_pattern` | B4.7 |
| Delivery templates, baked shader output and versioned folders | M13.5, M13.6 | Partly. Batch export, custom files, saved settings and version folders work, with checks in `native_delivery` and in a window. Baked shader output is missing (B5.6) | B5.3, B5.6 |
| Portable project collection and relink | M13.7 | Done in a simple version: File > Save Copy for Another Computer. `native_portable` and a window check. Relinking by content was left out | B5.4 |
| Scripting for bake, validate, publish and batch export | M10.4 | Done with the normal operators. `native_script` runs the script from the guide | B5.5 |

### Never done

| Feature | Plan | Evidence | Task |
| --- | --- | --- | --- |
| Practical review with a physical pen and mouse | M12.9 | Open in the plan | C |
| Second operating system and GPU backends | M13.7b, M14.2 | Open in the plan | C |
| Timed artist exercises | M14.4 | Open in the plan | C |

Left out on purpose: converting old layer projects, and the separate painting
workspace that was dropped in 18.3p4. Performance work stays in phase C.

## Material library ledger test

Fixed in B3.2. `bl_material_library_ledger` failed because 5a4ca1641ff moved
`material_pack.py` out of Gu, so packs could not be validated, installed or
repaired. The module is back in `scripts/startup/bl_operators` and reads native
paint. All five existing packs (970 items) pass its full inspection.

## The 92 switched-off tests

All 92 were run against this build with a private home and temp folder. 90
stopped on a missing old module, type or function. Two passed unchanged and are
registered again: `bl_material_paint_scenes` and `bl_material_paint_background_stroke`.
The groups below are based on each test's name, description and imports.

| Group | Tests | Decision |
| --- | --- | --- |
| Old data and migration | 5 | Retire once B2 to B5 no longer need them as reference |
| Old evaluator and runtime | 6 | Replace with native pixel checks where missing |
| Layers, masks and filters | 12 | Port in B2 |
| Recording, paths and surface tools | 6 | Port in B2 |
| UDIM, multi-material and portable assets | 3 | Port in B2. Native variants of multi already run |
| Smart materials | 6 | Port in B3 |
| Library, packs and online | 20 | Port in B3 |
| Mesh maps, patterns and style | 7 | Port in B4 |
| Designer | 15 | Port in B4 |
| Inspection and delivery | 10 | Port in B5 |
| Passes unchanged | 2 | Registered again |

Full names by group:

- **Old data and migration:** `version_one`, `stack_v2`, `conversion`, `legacy_save_failure`, `native_history_import`
- **Old evaluator and runtime:** `validation`, `evaluation`, `output`, `evaluation_pattern`, `runtime`, `pack_failure`
- **Layers, masks and filters:** `anchor`, `layer_tree`, `effects`, `mapping`, `channels`, `flatten`, `native_anchor`, `native_filters`, `native_mask_images`, `native_breakup`, `native_raster`, `paint_stack_material`
- **Recording, paths and surface tools:** `native_paths`, `surface_tools`, `history`, `history_recovery`, `resolution`, `transfer`
- **UDIM, multi-material and portable assets:** `paint_stack_udim`, `paint_stack_multi`, `paint_stack_portable`
- **Smart materials:** `recipe`, `steel`, `recipe_reuse`, `generators`, `smart`, `native_asset_recovery`
- **Library, packs and online:** `library_inventory`, `library_pack_export`, `library_pack_dependencies`, `library_pack_install`, `library_shelf`, `library_shelf_apply`, `library_views`, `library_quality`, `library_core`, `library_browser`, `library_publish`, `library_graph`, `library_versions`, `library_editable`, `library_motifs`, `library_remote_metadata`, `library_remote_adapter`, `library_remote_download`, `library_remote_lifecycle`, `library_remote_install`
- **Mesh maps, patterns and style:** `bake`, `native_mesh_maps`, `native_patterns`, `native_surface_patterns`, `native_style`, `integrations`, `integrations_style`
- **Designer:** `designer_prototype`, `designer_editor`, `designer_sources`, `designer_filters`, `designer_filters_graph`, `designer_reopen`, `designer_paint`, `designer_exchange`, `designer_batch`, `designer_sources_examples`, `designer_groups`, `designer_templates`, `designer_load_ui`, `native_designer`, `native_designer_recovery`
- **Inspection and delivery:** `view`, `steel_delivery`, `delivery_tiles`, `delivery_sets`, `delivery_templates`, `delivery_presets`, `delivery_sources`, `delivery_publish`, `delivery_portable`, `delivery_character`
- **Passes unchanged:** `scenes`, `background_stroke`

The switched-off native tests are the main risk in the working list: anchors,
mask images, style and patterns have native code, but their detailed pixel
comparisons used the old backend as the reference.

## Uncertain

- The Clone and Mask brushes work in 3D once a source or stencil is set, and the
  panel now says so (`native_limit`). Stencils only cover the first UV tile. The
  Clone brush in the Image Editor needs a separate source image and was not checked.
- Engine-only tools were run on a small flat mesh at 64 pixels. Curved meshes,
  several tiles and real pointer input were not checked.
- A removed feature was not run in the old build, so "worked before" comes from
  its tests and plan notes.
- No physical pen, second computer or other GPU was used.
