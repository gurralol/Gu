# Material Paint and Material Designer

Work on `gu` in five stages. See [review points](#five-review-stages) and [results](#results).
The companion [asset library plan](MATERIAL_LIBRARY_PLAN.md) covers authoring, acquisition,
distribution and review. Both tracks start together. Keep [Painting](PAINTING_PLAN.md)
and [Surface Patterns](SURFACE_PATTERNS_PLAN.md) as the history of the existing tools.

## What success looks like

An artist drops Weathered Painted Steel on a new prop, bakes its shape once, adjusts wear
and paints a scratch. Exposed metal, roughness and grime follow the scratch. The artist
changes the paint color, saves a reusable material, applies it to a different shape and
exports maps without flattening either project. A technical artist can open the same
material's procedural graph, replace the scratch generator and expose one new control.
Both artists can reopen their files on a machine without the original library.

Use native Blender data, operators, node and asset editors. Keep the existing Shader
Editor for shading. Target original tools and assets, interoperable images and Blender
files. Reading Adobe project formats, executing SBSAR, reproducing Adobe content,
a marketplace and a new renderer are outside the first release.

## Usability standard for every UI change

Treat a predictable artist workflow as part of correctness from the first prototype.
Before placing a control, walk through the equivalent task in Painter or Designer
using the application or its documentation. Identify what the artist selects, what
changes, what stays put and how to recover. Use Blender's familiar interaction for
that task. Preserve the [Sculpt and Paint UI decisions](CONSOLIDATION_PLAN.md),
default Layout, keymap and existing editor access. New workspaces are optional.

Keep frequent actions beside their targets. Keep precise numeric entry, units,
per-channel overrides and advanced controls accessible in context. Use the same
names and ordering wherever the same settings appear. Avoid a new mode, wizard
or custom gesture when an existing Blender interaction handles the task.

| Artist task and reference | Expected behavior in BlendPhys |
| --- | --- |
| [Painter layer stack](https://experienceleague.adobe.com/en/docs/substance-3d-painter/using/interface/layer-stack/layer-stack) | Add above the selected layer and show the insertion point when reordering. Keep visibility and opacity beside the name. Make the scope of a blend or opacity edit clear before the edit, especially when it affects only one channel. |
| [Painter masks and effects](https://experienceleague.adobe.com/en/docs/substance-3d-painter/using/interface/layer-stack/masking-and-effects) | Distinguish layer content, mask and their effects in the row and properties. Show Mask must leave the stroke target unchanged. Paint Mask must identify the new target in both editors. Keep brush stencils and sculpt protection distinct. |
| [Designer graph editing](https://experienceleague.adobe.com/en/docs/substance-3d-designer/using/workspace/graph-view/the-graph-view) and [2D inspection](https://experienceleague.adobe.com/en/docs/substance-3d-designer/using/workspace/2d-view/2d-view) | Use Blender's node Add, Search, links, groups and active-node sidebar. Let the artist pin a named output in 2D and tune an upstream node while watching that result and the shaded material. Keep the output pin distinct from the editor's graph pin. |

**Before ticking a UI step**, run the actual task in a foreground build as well as
the relevant automated tests. Start from the user's normal editor, repeat with a
narrow panel or larger UI scale, then try a plausible mistake or missing prerequisite.
Check the result against what the UI indicated. For example, switch materials while
inspecting a mask and verify which image the next stroke changes. Explain blocked
actions where they occur and provide a direct way back. Check cancel and undo where
applicable. Fix misleading targets, silent failures and avoidable detours in that step.

Record the task, observed result and any untested cases under Results. Save a screenshot
when placement or visual state matters. Extend `tests/python/sculpt_paint/stylized/ui_test.py`
for control layout and use `tests/python/sculpt_paint/surface_patterns_live.py` as a
foreground interaction example. Later hands-on feedback should refine an already
tested workflow.

## Five review stages

One go-ahead covers the entire stage across both plans. Work through its internal
sections, checkboxes, tests and commits without asking for more routine approvals.
At the boundary, summarize what works, provide something to inspect, list limitations
and ask once before moving on. The initial go-ahead covers Stage 1. Keep the existing
numbers as permanent references for tests, commits and dependencies.

| Stage | Engineering | Library | Review together |
| --- | --- | --- | --- |
| 1 · Baseline and library inventory | 0 | L0 | Reopen the reference files, inspect the test models and review timings, image checks and catalog gaps |
| 2 · First editable material | 1–3 | L1–L2 | Apply steel to two props, paint a scratch, export in one action and reopen offline |
| 3 · Everyday painting and baking | 4–7 | L3–L4 | Paint a character and prop with the core assets and rebake without losing strokes |
| 4 · Procedural authoring | 8–10 | L5 | Author, publish and consume a tileable brick graph and a mesh-aware smart material |
| 5 · Production, release and expansion | 11–16 | L6–L9 | Replay and reproject strokes, deliver a multi-tile character, qualify the 970-item catalog and validate cross-tool integrations |

Keep the 7,600-item target as ongoing expansion within Stage 5. The launch check
in 14 and L8 comes before that expansion. Content work follows the corresponding
engineering stage. Run the production checks in 14 at every release for the features
present. External publication still needs separate authorization.

**Working agreement.** One buildable, tested commit per checkbox. Tick it in the same
commit and append evidence under Results with fixture, command, outcome and remaining
limitations. Prefix commits `Materials: 2.3 …` or `Material Library: L2.3 …`. If a step
needs multiple independently testable changes, split and number it before implementation.
Use the same rule for each node family and content batch. Never push automatically.
Keep generated benchmarks, caches, downloaded packs and large review renders outside Git.
All budgets and counts below are proposed targets. Revisit them with recorded evidence.

### Dependencies that cross milestones

| Work | Start when | Finish when |
| --- | --- | --- |
| First steel recipe | L1 can store the existing asset types and 2.5 supplies live map inputs | 3.3 and L2.3 use the same recipe fixture. Check 3.4 and 3.5 after local import works |
| Early smart materials | Use fixed native operations and named inputs from 2 and 3 | Adapt those operations to the graph interface in 8.8. Keep the original material fixture as a regression test |
| Offline collection | Inventory, rights review and original artwork can start in L0 | 9.13 and 10.3 enable the final graph assets for L5.5. Release only the verified subset earlier |
| Sparse UDIMs | Introduce the explicit tile list in 1.2 and use it in 6.8 | 13.1 removes remaining legacy assumptions across the workflow |
| Path and particle tools | Establish replay records and snapshots in 11 | Verify resolution changes and reprojection for each new source before enabling replay |
| Online content | Local archives, dependency resolution and repair pass L4 | Enable each provider only after L6 review. The launch catalog must remain installable from local packs |

## Source map and constraints

| Start here, relative to the checkout | Preserve or extend |
| --- | --- |
| `scripts/startup/bl_operators/paint_stack.py` | Material-owned RNA property groups, channel pattern links, layer operations, masks, compositing, Principled connections |
| `paint_maps.py`, `paint_style.py`, `paint_gpu.py`, `surface_patterns.py` in that directory | Mesh fingerprints, sculpt map refresh, stylization, GPU fallback, shared generators and mapping |
| `paint_export.py`, `paint_library.py` | PNG, EXR, separate maps, ORM, unlit, packed standalone material assets |
| `source/blender/editors/sculpt_paint/` | `paint_stroke.cc`, `mesh/paint_image_{2d,proj,ops_paint}.cc`, deposition, pickup, seams, undo |
| `scripts/startup/bl_ui/{properties_material,space_view3d_toolbar,space_tools}.py` | Existing layer, channel, sculpt and transfer workflows |
| `source/blender/editors/object/object_bake_api.cc`, `source/blender/render/intern/bake.cc` | Existing projection, cage and selected-to-active machinery |
| `source/blender/{nodes,compositor,gpu,editors/space_node}/` | Node registration, sockets, groups, image operations, compute dispatch, previews and editor context |
| `tests/python/sculpt_paint/stylized/`, `tests/python/sculpt_paint/surface_patterns_*.py` | Existing fixtures, replay, foreground tests, GPU checks and portable assets |

Current limits to reproduce in 0.1. The stack has color, roughness, metallic and signed
height. Export derives a tangent normal from height. The standard mesh-map bake polls for
one tile. Stack tiles are consecutive from 1001. Map-generated fill masks are written to
pixels. Some live surface patterns require a manual bake for image compositing. Existing
strokes edit images. Deterministic test input alone cannot reconstruct an old painting.
The current exporter writes the paint contribution. Preserve that option permanently.

## Shared architecture

One evaluation path supplies layer thumbnails, channel inspection, graph previews, final
maps and data for a Principled shader. Keep existing live shader paths available for old
materials. The new path initially feeds cached images into a small owned node group. Do
not replace custom shader links without an explicit user action and a reversible backup.

| Record | Persistent data | Runtime data |
| --- | --- | --- |
| Texture set | Material ID, stable set ID, UV name, explicit tile numbers and sizes, channel definitions, target object bindings | Visible tiles, mip levels, active edit target |
| Layer | Stable ID, parent/order, source, blend per channel, mask, effects, mapping, opacity, locks | Compiled operations, dirty bounds, thumbnail |
| Source | Image reference, constant, graph instance, baked map role, anchor or stroke stream | Resolved bindings and sampled buffers |
| Graph instance | Node tree ID, version, named input overrides keyed by stable socket ID, seed, scale | Compiled graph and dependency list |
| Bake set | Source and target references, cage, settings, per-map signatures and output images | Acceleration structures, progress, diagnostics |
| Stroke | Version, brush snapshot, samples, coordinate frame, seed, target, replay dependencies | Replay queue and optional checkpoints |
| Asset instance | Asset ID and version, local editable data, dependency hashes, overrides | Catalog location and available updates |

Keep user images, imported maps and irreplaceable paint in saved data. Caches are disposable.
Keep Python as the operator and UI layer. Prototype using the current property groups,
then pass immutable snapshots to native code. Avoid Python per pixel, per dab or per tile
in hot loops. Only the main thread may change Blender IDs, RNA or undo state. Respect GPU
context ownership. Discard results from jobs whose input generation changed.

## Stage 1 · Baseline and library inventory

### 0. Establish the baseline

- [x] **0.1** Save version 1 fixtures for hand paint, grouped fills, masks, linked and inverted patterns, style layers, sculpt maps, two materials, two tiles and a packed library asset. Capture expected errors as well as successful outputs.
- [x] **0.2** Create a beveled metal box with bolts, a curved helmet, a tiled wall, a cloth satchel and a sculpted creature with seams. Include mirrored and overlapping UVs, hard edges, nonuniform transforms and a missing UV case. Record generation scripts and fixed seeds.
- [x] **0.3** Extend the existing benchmark to time input through visible redraw, cold and warm composite, parameter change, undo, save, reopen, bake and export. Log build, device, driver, resolution, tile count, layers, RSS, GPU memory where available and cache hits.
- [x] **0.4** Build an image comparison utility for linear values, alpha, normal angular error and seam strips. Save difference images on failure. Prove that a flipped green channel and a one-pixel tile shift fail.
- [x] **0.5** Profile a representative material through current NumPy, compositor operations and a native tile prototype. Document which compositor algorithms can be reused headlessly, copying costs and module boundaries before adding a new library.

## Stage 2 · First editable material

### 1. Data and compatibility

- [x] **1.1** Add an opt-in version 2 stack and stable IDs for layers, groups, sockets and effects. Duplicate with an internal reference remap. Renaming and reordering must leave identities intact.
- [x] **1.2** Create an explicit texture set binding for active material, object, UV and tiles. Warn when shared materials have incompatible object maps. Offer a local copy. Test linked, overridden and read-only data.
- [x] **1.3** Define channel descriptors for type, default, precision, color interpretation, legal blending and export role. Start with the four current channels. Missing contributions preserve the incoming base.
- [x] **1.4** Add conversion on a copy. Preserve baked and live sources, images, channel links, clips, groups and original node wiring. Report unsupported features before committing. Undo, save, reopen and compare the old stack.
- [x] **1.5** Validate missing images, unknown node versions, dangling IDs and cycles on load. Preserve unresolved data and the last usable preview. Block affected final outputs with actionable errors. Do not silently substitute black.
- [x] **1.6** Define the evaluated snapshot and result API. Request set, channel, tile, mip, rectangle, quality and generation. Return typed pixels plus warnings and dependency IDs. Test cancellation on file load and material deletion.

### 2. CPU evaluation and first live mask

- [x] **2.1** Implement a reference evaluator for constants, images, masks, channel locks, opacity, clipping and groups. Use premultiplied scene-linear color internally, raw linear data, separate coverage and signed height. Test transparent edges and zero alpha.
- [x] **2.2** Port existing blend equations and channel remapping. Compare randomized small stacks against version 1. Pin group isolation, pass-through and mask order with hand-calculated pixels.
- [x] **2.3** Implement rectangular evaluation with provisional 256 × 256 processing tiles independent of UDIMs. Test nonmultiples, single-pixel extents, negative mapping coordinates and image boundaries against full-frame evaluation.
- [x] **2.4** Build dependency tracking for revisions of sources, links, settings, transforms, UVs and map bindings. Invalidate downstream rectangles only. Compare every incremental result to a clean evaluation after editing and undo.
- [x] **2.5** Wrap existing curvature, cavity and AO images as named graph inputs. Implement live levels, invert, multiply and noise breakup. Changing the threshold updates the mask without rewriting painted pixels.
- [x] **2.6** Resolve the shared Surface Patterns generators through an evaluation adapter. Compare UV, object and triplanar projections including seed, scale, inversion and linked ranges. Allow temporary evaluation for export with no source mutation.
- [x] **2.7** Connect evaluated channels to an owned Principled group, channel inspector and export. Keep the last complete generation visible while refining. Compare an unlit inspector sample to the exported linear pixels.

### 3. Prove the complete workflow early

- [x] **3.1** Introduce a reusable group recipe with inputs for base color, wear, dirt, scale and seed. Bind map roles at insertion. Prompt for missing maps and preserve manual overrides after rebake.
- [x] **3.2** Add a named reference to coverage or a channel below the consuming layer. Prevent self-reference and indirect cycles on insertion and move. Show affected consumers before delete, with relink, freeze or cancel.
- [x] **3.3** Build Weathered Painted Steel with base steel, colored coat, broken curvature wear, cavity dirt and a painted scratch mask. Let the scratch expose metal and change adjacent roughness. Test erasing and undo.
- [x] **3.4** Save via L2, append to the helmet and box with independent overrides and different curvature maps. Verify the source object, old UV layout and scratch pixels do not leak into a reusable recipe.
- [x] **3.5** Export color, ORM, height and normal at 1K and 2K, then reopen offline on a clean profile. Compare with the preview. Document the complete artist workflow, clicks, unexpected waits and missing controls.

- [x] **3.5a** Register the shelf application checks alongside the delivery tests and verify the installed build against earlier projects, foreground controls and the complete painting suite.

**Stage 2 exit.** Keep the first demonstration small. If the second object requires editing
nodes, a manual intermediate bake or a path to the creator's machine, fix that before
adding more generator types.

## Stage 3 · Everyday painting and baking

### 4. Responsive evaluation and memory

- [x] **4.1** Add a byte-accounted cache with separate CPU, GPU and disk budgets. Key by operation version, input revisions, effective parameters, tile, resolution, color config and quality. Test forced eviction and cache-disabled equivalence.
- [x] **4.2** Allocate sparse coverage and single-channel buffers. Use constant representations for unpainted fills. Benchmark half precision against float reference. Keep full precision where height, coordinates or repeated blends exceed tolerance.
- [x] **4.3** Define local, neighborhood and whole-image operations. Propagate halo widths backwards through filters. Test a blur crossing four tile corners and wraparound across opposite edges. Schedule global passes explicitly.
- [x] **4.4** Introduce cancellable jobs, priority for the brush and visible regions, reduced-resolution interaction and idle refinement. Simulate rapid slider scrubbing, switching objects and undo mid-job. Reject stale generations.
- [x] **4.5** Add GPU kernels for the measured dominant blends, levels, masks and pattern sampling through Blender GPU APIs. Batch dispatches and dirty uploads. Compare each kernel with CPU before enabling it by default.
- [x] **4.6** Recover from unavailable compute, allocation failure and device loss. Retry smaller batches or CPU. Avoid partial publication. Exercise the failure path in foreground tests with a simulated device fault.
- [x] **4.7** Add bounded disk spill for recomputable tiles with atomic writes and versioned invalidation. Handle corrupt cache, full disk, read-only directories and cleanup. Deleting the cache must leave saved work intact.
- [x] **4.8** Run the performance matrix below. Log transfers, eviction and main-thread stalls. Choose tile size and defaults from measurements. Test repeated file opens for resource leaks.

### 5. Material Paint workspace and layer operations

- [x] **5.1** Add an optional workspace through existing workspace mechanisms. Provide 3D, UV and split layouts, a shelf, texture sets, layer list and properties. Keep current startup workspaces and Sculpt/Texture Paint shortcuts intact.
- [x] **5.2** Synchronize selection between material slots, visible sets, UV tiles and canvas. Indicate the active paint target, mask or channel in both editors. Test switching while no object or no UV is selected.
- [x] **5.3** Add nested folders, thumbnails, visibility isolation, locks, multiselect, drag reorder, duplicate and search. Treat a grouped move as one undo. Validate anchors and clipping after reparenting.
- [x] **5.4** Implement ordered mask and layer effects. Add paint, fill, generator, levels, curves, blur, sharpen and color correction one family per commit. Support bypass, reorder, reset, copy and independent opacity. Define bottom-to-top evaluation.
  - [x] **5.4a** Paint masks and common stack controls.
  - [x] **5.4b** Fill and channel routing.
  - [x] **5.4c** Generator picker and controls.
  - [x] **5.4d** Levels.
  - [x] **5.4e** Curves.
  - [x] **5.4f** Blur.
  - [x] **5.4g** Sharpen.
- [x] **5.5** Expose anchor creation, named output selection, source inspection and consumer navigation. Combine channels from multiple sources. Test a stitched seam producing shadow, highlight and dirt from one painted height source.
- [x] **5.6** Add opacity, emission, explicit tangent normals, AO and optional user channels. Define height-derived plus authored normal combination, renormalization and handedness. Distinguish material opacity from layer coverage.
- [x] **5.7** Add fill transforms, physical scale, UV selection, repeat, mirror, clamp, object and triplanar gizmos. Test unapplied scale, mirrored transforms, seams and stacked UVs.
- [x] **5.8** Add apply, rasterize, merge visible and flatten-to-copy with a preview of references that will be lost. Preserve original editable content by default. Compare all output channels before and after.
- [x] **5.9** Add channel solo, mask overlay, checker scale, neutral lighting and environment rotation. Verify compact screens, high DPI, keyboard navigation, tablet use and restoring the previous viewport state.
- [x] **5.9a** Test viewport checks at different sizes and exit with an active inspector.

### 6. Mesh baking

- [x] **6.1** Add a bake panel with target sets, high sources, cage, UVs, resolution, map list and estimated memory. Validate degenerate triangles, missing UVs, overlaps, inconsistent normals and invalid cage topology before starting.
- [x] **6.2** Support explicit source collections and suffix matching. Preview matched and unmatched pairs. Isolate pairs for exploded baking while allowing separately selected AO occluders. Test duplicate names and transformed instances.
- [x] **6.3** Integrate selected-to-active ray projection and tangent normals. Add cage extrusion, custom cages, front and rear distances, ray miss and wrong-hit overlays. Test a beveled source over a low mesh with mirrored UVs.
- [x] **6.4** Add object and world normals, normalized position, UV coverage, material ID, object ID and named attributes. Preserve discrete values through filtering. Test exact ID selection and transformed objects.
- [x] **6.5** Add per-texel AO, bent normals and thickness with deterministic samples, distance limits and self-occlusion controls. Define open-surface miss behavior. Compare an isolated plane, enclosed corner and slab of known thickness.
- [x] **6.6** Generate signed height, displacement, curvature and cavity from selected geometry or baked normals. Expose radius in object units or texels. Test smooth faces, hard creases and UV seams independently.
- [x] **6.7** Bind sculpt layer masks, relief and color attributes. Preserve the existing sculpt refresh workflow. Check stale signatures after sculpt, modifier, transform, source selection and topology edits.
- [x] **6.8** Bake explicit sparse UDIM lists and multiple sets. Add supersampling, edge padding, island-aware dilation and matching adjacent tile sampling. Verify 1001, 1002 and 1011 with an absent neighbor and a crossing island.
- [x] **6.9** Cache per-map signatures. Rebake only invalid outputs. Stage a complete replacement and commit atomically. Cancel halfway through a multi-set job and confirm existing maps, anchors and painted masks survive.
- [x] **6.10** Add queue progress, per-map inspection, failed-ray counts, saved bake presets and background operators. Reproduce the same bake from a clean file without a window.

### 7. Generator and smart material workflows

- [x] **7.1** Define a common generator interface for map roles, optional fallback inputs, physical scale, seed, exposed controls and channel outputs. Separate map-dependent variation from the artist's painted override.
- [x] **7.2** Build reusable mask primitives for edge width, cavity contrast, position gradients, slope, ID selection, thickness and directional falloff. Validate analytic test meshes before artistic tuning.
- [x] **7.3** Compose edge damage, paint chips, scratches, metal exposure and oxidation. Check that wear follows convex edges and recess dirt remains independent. Author controlled clean, typical and extreme previews.
- [x] **7.4** Add dust, runoff, mud, moss and snow with editable gravity and occlusion. Verify world-up behavior after rotating an object and provide an object-space alternative.
- [x] **7.5** Add skin variation, pores, veins, scale ridges, fabric weave, seam wear and painterly highlights. Share existing surface settings without coupling edits to sculpt layers.
- [x] **7.6** Create Smart Material from a folder and Smart Mask from effects. Classify dependencies as portable, bind-on-apply or object-specific. Offer to exclude or freeze local paint. Show exactly what a recipe will include.
- [x] **7.7** Add drag-to-insert, editable instances, local copies, reset, replace and deliberate version updates with a change preview. Preserve local paint and expose conflicts. Verify two instances do not share accidental state.

- [x] **7.7a** Paint both a character and a prop with Core assets, rebake without losing strokes, save, reopen and inspect the exported maps.
- [x] **7.7b** Preserve image tile undo data when replaying from a fresh background Blender session.
- [x] **7.7c** Verify the combined Stage 3 interface, install and regression suites.

## Stage 4 · Procedural authoring

### 8. Material Designer editor and graph runtime

- [x] **8.1** Compare a dedicated registered node tree with a restricted compositor group prototype using one noise-to-height example. Prefer a dedicated material tree with shared operations. Record ownership, group support, undo, asset compatibility and headless behavior before committing the file format.
- [x] **8.2** Register the chosen tree, editor context, menus, search and output node. Use existing node editor navigation, frames, reroutes, copy, paste and undo. Open a graph independently of the object using it.
- [x] **8.3** Add typed sockets for scalar, color, signed height, vector, normal, ID, mask and material bundle. Specify explicit conversion rules for data and color. Report invalid connections on the offending socket.
- [x] **8.4** Compile reachable outputs to the evaluation API in 1.6. Reject graph and nested-group cycles, skip unused branches and compute shared subgraphs once per request. Compare a diamond graph to a manual composition.
- [x] **8.5** Define parent-relative and absolute resolution, non-square images, pixel centers, edge addressing, physical size, seed inheritance and per-instance overrides. Ensure random results are independent of thread and tile order.
- [x] **8.6** Add an optional Designer workspace with node library, graph, pinned 2D result, lit 3D preview, properties and output strip. Offer plane, sphere, cylinder, cube and selected mesh, tiled preview, histogram and pixel readout.
- [x] **8.7** Expose parameters with stable IDs, units, range, default, grouping, descriptions and optional visibility conditions. Support nested graphs and local overrides. Test rename, reorder, removed inputs and migration of saved instances.
- [x] **8.8** Allow a graph to act as a fill, mask, filter, brush alpha or multi-channel material. Bind required mesh maps from the active set. Evaluate the same graph in Designer, Paint and background export and compare all channels.
- [x] **8.9** Add node timing, cache status, preview quality indicator, missing input diagnostics and cancel. Editing an unrelated branch must not regenerate a pinned preview.
- [x] **8.10** Publish an editable graph through L5 with presets, thumbnails, version and dependency list. Reopen on another profile, edit an exposed parameter and regenerate without a source scene.

### 9. Procedural node library

For each family, register searchable nodes, documentation, a tiny example graph, CPU
reference tests, tile-edge checks, a thumbnail and performance measurements. Split large
families by operation. Enable GPU implementations only after comparison. For whole-image
operations, publish peak memory and an explicit fallback when the budget is insufficient.

- [x] **9.1** Sources and arithmetic. Constants, image, UV, coordinates, mesh maps, remap, clamp, math, vector operations, comparison and switch. Test invalid division and nonfinite inputs.
- [x] **9.2** Shapes. Rectangle, ellipse, polygon, star, capsule, rounded corners and signed distance combinations. Verify antialiasing and edge width at 256 and 4096 pixels.
- [x] **9.3** Transform and compositing. Affine transform, mirror, crop, repeat, polar mapping, channel split/combine, blend and alpha composition. Check pixel-center alignment and round trips.
- [x] **9.4** Noise and pattern adapters. Existing generators, seamless gradient noise, cells, fractal, directional noise, clouds and grunge. Sample a 3 × 3 repeat and check seams and seed repeatability.
- [x] **9.5** Distribution. Brick, tile generator, tile sampler, weave and splatter with density maps, rotation, scale jitter, masks and stable per-cell IDs. Test wraparound and deterministic overlap order.
- [x] **9.6** Tone and color. Histogram, levels, scan, range select, curves, gradient map, palette quantization and color adjustment. Handle flat inputs and preserve HDR values where defined.
- [x] **9.7** Neighborhood filters. Gaussian, directional and slope blur, sharpen, high pass, edge detection and relief. Compare tiled results at maximum radius with full-frame reference.
- [x] **9.8** Distortion. Scalar, directional and vector warp, swirl and displacement. Bound source reads, fall back to a full input for unbounded offsets and test extreme strengths.
- [x] **9.9** Morphology. Dilate, erode, distance transform, bevel and outline. Test empty masks, all-white masks, holes and thin details. Document pixel and physical units.
- [x] **9.10** Regions. Connected components, flood fill, stable random per island, bounding box, centroid, gradient and per-island color. Merge labels across processing tiles and optional repeating edges. Test diagonal connectivity.
- [x] **9.11** Surface conversion. Height to tangent normal, normal blend, normal to curvature, height AO and cavity. Calibrate with ramps, flat surfaces and a sphere. Label approximate height-based effects separately from ray bakes.
- [x] **9.12** Material operations. Bundle and unpack, height-aware blending, channel override, weathering, mask composition and packed output. Preserve untouched channels when one input lacks them.
- [x] **9.13** Assemble three reference graphs. Build chipped bricks with randomized islands, woven fabric with directional threads and reptile scales with shared relief. Verify at preview and export sizes, including instance overrides.

- [x] **9.13a** Inspect source nodes at normal and larger UI scale, correct clipped menus and irrelevant controls and trace each example link after undo.

### 10. Authoring and exchange

- [x] **10.1** Add graph templates for a tileable material, mesh-aware generator, image filter, decal and brush. Show incompatible inputs before publishing. Provide a one-action preview on the current object.
- [x] **10.2** Add reusable subgraphs, extract-selection-to-group, exposed controls and a preset browser. Preserve output equivalence after extraction and reopening.
- [x] **10.3** Support publishing a frozen image set alongside editable source. Record scale, normal orientation, color encoding, alpha semantics and required map roles. Verify reimport into a clean Principled material.
- [x] **10.4** Provide documented Python operators for evaluate, bake, validate, publish and batch export. Accept explicit data arguments for headless use. Emit machine-readable per-output errors and a failing process result on incomplete jobs.
- [x] **10.5** Run an independent authoring exercise. Build a clay tile material from an empty graph, expose glaze and crack density, publish, paint a mask and export without modifying code. Record confusing steps and fix the top blockers.

- [x] **10.5a** Reopen a Designer file with its saved workspace. Verify node cache invalidation during native file loading, preview restoration and undo.
- [x] **10.5b** Review graph actions in context, install the combined build and check the painting, graph and library suites and both showcase projects.

## Stage 5 · Production, release and expansion

### 11. Stroke history and resolution changes

- [x] **11.1** Introduce optional recorded layers. Preserve imported pixels and old paintings as immutable starting images at their true resolution. Show whether each source is procedural, replayable or raster-only.
- [x] **11.2** Capture brush version, tip assets, pressure, tilt, rotation, spacing, time, seed, symmetry, tool mode, mapping, color, channel settings and target IDs. Store sampled inputs in versioned chunks with transaction boundaries.
- [x] **11.3** Record UV coordinates for 2D and surface hits, primitive identity, barycentric coordinates, object transforms and view projection for 3D. Retain occlusion and seam rules. Replay across UV seams and material slots.
- [x] **11.4** Start with Draw and Ctrl erase. Compare direct and replayed results including slow strokes, clipped starts, seeded scatter and tablet dynamics. Ensure cancellation leaves no partial history.
- [x] **11.5** Add stroke selection, disable, delete and parameter edits with checkpoint invalidation. Test undo and redo across strokes, layer edits, file saves and brush changes.
- [x] **11.6** Snapshot dependencies for clone, smudge, pickup, texture sampling and stencil tools. When exact replay is unavailable, store an explicit raster checkpoint and disclose its resolution. Never claim restored detail from upsampling.
- [x] **11.7** Add change-resolution preview with estimated memory and time. Replay from original inputs, regenerate procedural sources and rebake only affected maps. Test 1K → 4K → 1K against independent runs. Cancel without replacing old buffers.
- [x] **11.8** Implement UV transfer on unchanged topology, then closest-surface or cage reprojection for changed topology. Preview missed, ambiguous and back-facing hits. Keep an untouched source and allow local repairs before acceptance.
- [x] **11.9** Bound checkpoint growth and compact only with explicit consent. Interrupt save and reload from the last consistent state. Verify recovery with missing external tips and deleted temporary caches.

### 12. Specialized painting tools

- [x] **12.1** Add face, connected element, UV island, material and ID fills with additive, subtractive and replace modes. Test mirrored UVs, hidden faces and operations spanning sets.
- [x] **12.2** Add editable surface paths with handles, spacing, twist, taper, closed loops and repeatable stitch stamps. Recompute normals at bends and preserve path position on a deforming mesh with stable topology.
- [x] **12.3** Add continuous ribbon strokes with width profiles and texture phase. Test tight corners, seams, joins and end caps. Save editable paths as independent layer sources.
- [x] **12.4** Add decal placement, surface wrapping, projection depth, backface limits, handles, opacity and channel selection. Test a curved helmet, a thin wall and multiple UV tiles.
- [x] **12.5** Add projected reference images and stencils with lockable camera, flip, scale and rotation. Restore viewport state on cancel. Verify color handling against imported swatches.
- [x] **12.6** Add aligned multi-channel clone with source-layer selection, fixed offset and a snapshot to prevent feedback. Test copying normal details across tangent changes.
- [x] **12.7** Add correlated material stamps for bolts, scars, seams and panels. Rotate tangent normals with the stamp. Support pressure-controlled height separately from opacity.
- [x] **12.8** Introduce deterministic particle trails for rain, drips, cracks and impact scatter. Limit step count, respect boundaries and save seed and field settings. Compare interactive and replay paths.
- [ ] **12.9** Run a practical painting review with mouse and physical tablet, quick tool switching and 2D/3D interchange. Check pressure calibration, hover cursor, Ctrl erase, keyboard navigation and legacy shortcuts.

- [x] **12.9a** Verify automated viewport and UV editor input, switching, undo, Ctrl erase, keyboard navigation and legacy shortcuts independently of the physical device review.

### 13. Production delivery

- [x] **13.1** Replace consecutive-only assumptions throughout setup, compositing, previews, patterns, packing, merge, painting and export. Preserve the old tile count API for version 1. Test gaps, non-square images and missing tiles.
- [x] **13.2** Add batch set management with per-set resolution, map overrides, shared settings and per-set status. Test one stroke spanning materials with different resolutions and one locked target.
- [x] **13.3** Define export templates with filename tokens, per-channel routing, constants, inversion, alpha, color encoding, normal convention, padding, precision and format. Keep current PNG and EXR options. Add 8-bit PNG and TGA with explicit clipping warnings.
- [x] **13.4** Ship separate PBR, glTF ORM, Unreal-style packed, Unity metallic/smoothness, unlit and displacement presets. Validate each against a documented target configuration. Test constant channels, smoothness inversion and both normal conventions.
- [x] **13.5** Distinguish paint-only, evaluated material channels and renderer-baked custom shader output. Identify unsupported links in preflight. Compare direct evaluation, exported maps and a reimported Principled material under neutral light.
- [x] **13.6** Preview filenames, collisions, estimated disk use, missing sources and stale maps. Stage outputs in a temporary directory, verify reads and publish a complete versioned folder. Test cancellation, full disk and duplicate sanitized names.
- [x] **13.7** Add portable project collection, dependency audit, path remap and relink by content hash. Open with empty preferences offline and confirm local edits remain independent of updates.
- [ ] **13.7b** Open a collected project on another operating system. Confirm the remapped dependencies resolve.
- [x] **13.8** Export a multi-set character including painted skin, woven cloth, painted metal and transparent decals. Inspect seams, normal orientation, roughness, alpha, file names and map counts. Record any target applications not actually tested.

### 14. Release qualification

- [x] **14.1a** Register all Stage 5 workflow checks in the installed build and exercise them offline.
- [x] **14.1b** Fix endpoint rounding when exposing floating-point Designer parameters discovered during pack authoring.
- [x] **14.1c** Keep repeated material slots together during resize, protect the source name and test rollback.
- [x] **14.1d** Catch unrecorded paint before resuming Draw. Check bounded diameter edits, normal falloff and seam padding in projected replay.
- [x] **14.1e** Keep automatic projection diagnostics separate from selectable roles during resize and detect changed or lost projection settings before replacing any images.
- [x] **14.1** Run old-file migration and new-file round trips, linked data, append, duplication, undo, autosave recovery, cache deletion and interrupted jobs. Keep version 1 fixtures read-only.
- [x] **14.2a** Compare Linux CPU, Vulkan and OpenGL and exercise bounded cache fallback locally.
- [ ] **14.2** Run CPU and available GPU backend comparisons on Linux and Windows, then other supported platforms where available. Record skipped devices explicitly. Test headless CPU-only operation and low-memory fallback.
- [x] **14.3a** Collect repeatable stress, input timing and endurance traces on Linux and inspect retained resources.
- [ ] **14.3** Run performance and endurance scenarios below. Collect slow operations and memory growth with reproducible traces. Resolve data loss, visible tile seams, wrong exports and unbounded growth before release.
- [x] **14.4a** Measure scripted operator paths with factory settings and document mistakes and recovery separately from human timing.
- [x] **14.4b** Surface the preset action on fresh stacks and distinguish missing maps from disabled outputs without changing existing templates.
- [ ] **14.4** Complete three timed artist exercises with fresh preferences. Texture a prop from a recipe, build a procedural material, then reproject and export a character. Record time to first material, failed actions and recovery.
- [x] **14.5** Ship quick starts, node and map references, supported replay modes, library setup, migration and troubleshooting. Test examples from a clean install. Publish known limitations alongside measurements and the catalog report.

### 15. BlendPhys integrations after the core is stable

- [x] **15.1** Drive live paint effects from sculpt masks and relief changes. Invalidate affected regions, coalesce rapid sculpt updates and avoid dependency cycles. Demonstrate wrinkles driving shadows without changing geometry.
- [x] **15.2** Share an explicit pattern asset between sculpt geometry and painted channels with independent overrides. Check scale alignment after transforms and detaching one instance.
- [x] **15.3** Expose garment seam distance, panel ID, grain direction and stitch paths as material inputs. Verify continuity across sewn panels and disclose missing attributes after remeshing.
- [x] **15.4** Consume recorded contact, sliding distance and strain fields as optional wear inputs. Use cached simulation data and explicit frame ranges. Scrubbing or exporting must not advance the simulation.
- [x] **15.5** Add pose-dependent wrinkle and stretch masks with a rest reference. Test random frame access and rendering. Offer frozen output for export and document animated texture costs.
- [x] **15.6** Convert existing painterly treatments into composable graph presets. Demo a stylized character with baked highlights, directional grain and hand-painted corrections in Eevee and Cycles.

### 16. Expansion decisions

- [x] **16.1** Review artist task failures, slowest graph operations, export requests and catalog gaps. Rank the next work by observed impact. Keep optional projects independent of file compatibility.
- [x] **16.2** Evaluate additional graph math, OpenPBR channels, vector inputs, third-party interchange and advanced brush import in separate feasibility notes. Record format coverage, dependencies, redistribution constraints and test fixtures before selecting any implementation.
- [x] **16.3a** Archive reproducible release-candidate instructions, current checks and a reusable gate for later waves.
- [ ] **16.3** Repeat L9 release reviews for each content wave. Archive reproducible build instructions and migration tests for earlier catalog versions.

## Verification and performance contract

Register new suites in `tests/python/CMakeLists.txt` under `bl_material_paint_`,
`bl_material_designer_` and `bl_material_library_`. Put workflow tests beside the
existing painting tests. Use small synthetic images for rapid CI and opt-in benchmark
scenes for heavy cases. Put native math tests next to their module. Check whether
GTests are enabled before claiming native coverage.

```sh
cmake --build ~/Projects/build_gu --target blender
# Refresh installed scripts and resources in the configured sibling build.
cmake --build ~/Projects/build_gu --target install
ctest --test-dir ~/Projects/build_gu --no-tests=error --output-on-failure \
  -R '^bl_(texture_paint|stylized_paint|paint_stack|surface_patterns|material_paint_|material_designer_|material_library_)'
python3 tests/python/sculpt_paint/stylized/foreground_tests.py ~/Projects/build_gu/bin/blender
```

Check test discovery with `ctest -N` for the newly added prefix separately. A pass of
legacy tests cannot stand in for a missing new suite. Also exercise sculpt, weight,
vertex and Grease Pencil when touching shared paint input. Run foreground checks with
a display. Record the first relevant failure and a short result summary.

| Case | Proposed gate on a recorded reference machine |
| --- | --- |
| Interactive brush, 128 px, warm | Median at least 60 FPS single channel 2K, 30 FPS single channel 4K and four channels 2K. Report p95 event-to-display latency separately |
| Interactive parameter edit | p95 first updated preview within 100 ms at 2K using reduced quality. Measure final refinement separately |
| Legacy painting | Repeat matched baseline and investigate regressions over 5% before merging |
| Numerical checks | Exact IDs and seeds. Initial absolute tolerance 1e-5 for normalized float32, 2e-3 for half, one code value for quantized output and 1° for normals. Document exceptions per operation |
| Large stack | 20 layers at 4K with masks and anchors, then sparse 8K and four UDIMs. Stay within configured cache budgets and report total process and transient peaks separately |
| Endurance | 30 minutes painting, 100 edits/undos, repeated file switches, device fallback and interrupted exports. No accumulating job handles or unexplained growth after warmup |

Run at least three measured trials after warmup with fixed seeds. Keep cold-cache
timings separate. Do not equate operator execution time with displayed frame rate.
At 4K a single float32 RGBA buffer is 256 MiB. Four such channels across twenty
layers would reach 20 GiB before masks or history. Use this as a stress model,
not a measurement of current memory use.

## Workflow references

Use these for artist behavior and terminology. All code, test scenes and authored
content should have independent provenance.

- [Smart materials and masks](https://experienceleague.adobe.com/en/docs/substance-3d-painter/using/features/smart-materials-and-masks)
- [Anchor points](https://experienceleague.adobe.com/en/docs/substance-3d-painter/using/effects/anchor-point)
- [Mesh-map roles](https://experienceleague.adobe.com/en/docs/substance-3d-painter/using/content/creating-custom-effects/mesh-map)
- [Export templates](https://experienceleague.adobe.com/en/docs/substance-3d-painter/using/export/export)
- [Designer graph parameters](https://experienceleague.adobe.com/en/docs/substance-3d-designer/using/substance-graphs/graph-parameters)

## Results

Append one entry per completed step. Include step ID, build, tests, result,
measurements where relevant, limitations and the path to any external review files.

**0.1** — Release 629a77eb5e2b, factory startup. Ran `version_one.py -- --save <new-dir>` and independent `--verify` against `~/Documents/ChatGPT/BlendPhys/Materials/V1`. Pixel, link, packed asset, two-tile export and expected v1 limitations passed. Four sculpt maps reported stale on reopen. Refresh in Sculpt restored matching pixels and enabled export. Keep this case for 6.9.

**0.2** — Ran `scenes.py` in factory Release 629a77eb5e2b. All six saved and reopened with the paint target selected. Verified camera bounds, UV coverage, intentional overlaps, sharp edges, seams and missing UVs. Reproduce with `-- <new-dir>` or inspect `~/Documents/ChatGPT/BlendPhys/Materials/Scenes`. These are test models, excluded from catalog totals.

**0.5** — [Reproduction and measurements](materials/EVALUATION.md). Headless `profile_evaluation.py` on 513² and 2048² matched the v1 reference, including alpha. A specialized two-color mix with 256 px tiles and coverage extraction took 15.94 ms at 2K. This excludes the general layer logic and redraw.

**0.3** — Release 629a77eb5e2b, `workflow_benchmark.py -- 2048 <new.json>` foreground and background. Two layers, one tile, 256/256 warm hits. RTX 4070 Vulkan, median 65-event Gouache stroke through window swap 88.44 ms, undo 7.34 ms. Cold, unchanged and opacity edit composites took 278.06, 45.46 and 271.49 ms. Background curvature bake, save, reopen and five EXRs took 267.91, 11.47, 61.31 and 1498.37 ms. Raw trials in `~/Documents/ChatGPT/BlendPhys/Materials/{redraw,background}.json`. Synthetic operator and swap times do not measure display latency per input event.

**0.4** — Factory Release 629a77eb5e2b `image_compare_test.py` passed four tests including a flipped normal green channel (73.7°), single-pixel offsets in both axes, alpha mismatch and invalid input. Failure maps use red for color or normal error and green for alpha.

### Evaluation evidence

**2.6** — Factory 629a77eb5e2b with Cycles, `evaluation_pattern_test.py` passed 4/4. Sampled 21 procedural generators and a grayscale image. Object, negative named UV and triplanar projections matched explicit bakes at 1e-5, including linked ranges, inverse, seed, size and local controls. Checked temporary ID cleanup after failure. The synchronous adapter evaluates full scratch images for live patterns.

**2.5** — Factory 629a77eb5e2b `evaluation_test.py` passed 10/10. AO, curvature and cavity drove combined masks with smooth or hard levels, inverse, seeded breakup, zero strength and stale-map diagnostics. Checked anchored and frozen references including an outer-only edge band. Source pixels remained unchanged. Effects operate on complete masks before tile composition.

**2.4** — Factory 629a77eb5e2b `evaluation_test.py` passed 8/8. A single-pixel edit on the last corner of a 257² stack invalidated one block. Linked motifs, settings, material data, transforms, UVs and map bindings revalidated after edits and undo. Matched independent full recomputation. RNA reads still cover whole images.

**2.3** — Factory 629a77eb5e2b `evaluation_test.py` passed 7/7. Compared 513² full, cross-tile and single-texel results at four mip levels with v1. Negative UV motif samples matched wrapped coordinates. Pixel extraction still reads whole source images through RNA.

**2.2** — Factory 629a77eb5e2b, `evaluation_test.py` passed 5/5. Compared all channels against v1 over six deterministic randomized stack depths with and without a base at 1e-6 absolute tolerance. Hand-checked contiguous isolated group opacity, hidden groups and pass-through clipping.

**2.1** — Factory 629a77eb5e2b with checkout startup, `-b -P tests/python/sculpt_paint/materials/evaluation_test.py` passed three tests. Checked zero coverage, signed height, opacity, mask inversion, clipping, channel locks, hidden groups and pigment images. Reference CPU path only.

**1.1** — Factory Release 629a77eb5e2b with checkout scripts, `stack_v2_test.py` passed setup, renaming, reorder, duplicate ID and internal reference remapping, save and reopen. Version 1 remains the default. Shared foreground review below.

**1.2** — `stack_v2_test.py` passed a two-tile setup and detected changed UV and other-object targets. Verified local assignment on a shared mesh, rejection of a read-only linked object, and an editable override with linked mesh. Paint-image isolation is exercised in 1.4.

**1.3** — `stack_v2_test.py` compared all blend identifiers to registered RNA and checked exact float32 preservation of incoming non-default images, including negative height, under transparent paint.

**1.4** — `conversion_test.py` and `stack_v2_test.py` passed v1 fixtures, packed and dirty source isolation, object controls, live patterns, rejected missing images, identical node links, undo, redo and reopening. Existing materials are retained by a pointer on converted copies.

**1.5** — `validation_test.py` reopened a damaged file with missing coverage, a circular channel link, an unsupported effect and a cyclic anchor. No export directory was created. Original effect version and references survived loading.

**1.6** — `validation_test.py` passed a partial mip request, full four-channel snapshot and cancellation on supersession, reload and material deletion. CPU work is synchronous in Stage 2. A returned result retains no RNA pointers.

**2.7** — `output_test.py` compared all four linear EXRs with evaluated images in the Principled and emission previews, verified signed height mapping and restored the live shader. Invalid inputs kept the previous complete group. Export preview is an explicit static snapshot so painting can continue on the live shader outside inspection. On 629a77eb5e2b with checkout scripts, `output_test.py` rejected the wrong active object without marking other users’ maps stale, blocked outdated AO and curvature before writing either preset, and recovered after rebake. A Cycles-only original output on initial preview or refresh left no extra images or groups. Passed `validation_test.py`, `version_one.py`, `stylized/stack_test.py` and `stylized/udim_test.py`.

**3.1** — `recipe_test.py` passed a missing curvature input, live control adjustment and three-map rebake with the original painted coverage and local seed intact. Bindings are limited to a single tile.

**3.2** — `anchor_test.py` checked coverage and roughness, propagation to shader masks, ordered dependencies and both recovery choices. `anchor_live.py` ran in Layout at 100% and 125%. The remove dialog named the consumer and effect. Esc kept Scratches selected, and Freeze retained its packed signal. Screenshots are in Stage2/references-*.png. Version 2 additions and duplicates insert above the active layer. Reference masks currently require a single tile.

**3.3** — `steel_test.py` passed a projected Gouache stroke, Ctrl erase, repeated undo/redo, map rebake, packed reload, layer insertion and manual threshold preservation. `stylized/ui_test.py` checks the same controls and targets in both editors. `steel_live.py` used the header in a 1280 × 940 factory window at 100% and 125%. Moved Layers beside Patterns when the original position was offscreen. Verified UV guard, scratch target, snapshot and return to live paint. See Stage2/steel-*.png. Version 1 style and flatten operators stay on legacy stacks. The steel recipe defaults to .39 wear and scale 48 after comparing box and helmet renders.

**3.4** — Factory Release 994d26fe574c with checkout scripts, `-b --offline-mode -P tests/python/sculpt_paint/materials/recipe_reuse.py` passed. Applied the saved settings to a 128² box and inserted them above existing underpaint on a helmet. Each curvature map matched a fresh bake and differed from both others. The reusable material had no object, mesh or image IDs. Verified minimum scale, failed insert cleanup on collapsed UVs, independent controls, dirty scratch pixels and reopening after deleting the source pack. Foreground shelf interaction is covered by L2.2.

**3.5** — [Artist workflow, timings and commands](materials/WORKFLOW.md). Factory 629a77eb5e2b with checkout scripts, `steel_delivery.py -- --save` and independent `--verify` offline runs on the box and helmet at 1024² and 2048² passed. Reverified after relocation on 994d26fe574c. EXR, 16-bit PNG, packed ORM, signed height, tangent normals and scratch coverage matched the export preview. The independent Cycles reimport of color, roughness, metallic and bump matched within one 8-bit display code. Opened the 1K helmet in the foreground and exported all four maps. Inspect `~/Documents/ChatGPT/BlendPhys/Materials/Stage2/Delivery`. Synchronous 2K helmet application took a median 5.814 s. External engines remain untested.

**3.5a** — Built Blender 5.3.1 Release 994d26fe574c and installed in `~/Projects/build_gu` with the Stage 2 scripts. CTest discovered 21 material and library tests. The full painting filter passed 41/41 in 47.16 s. The library Python suite passed 24/24. All four `stylized/foreground_tests.py` cases passed. In foreground factory sessions `steel_live.py` verified a simulated mouse stroke updated scratch coverage and live shader masks without a forced refresh, `anchor_live.py` checked cancel and freeze, and `shelf_window.py` checked brush click and pilot search, drag, cancel, drop and undo. `version_one.py -- --verify` passed the retained Stage 1 corpus including its known sculpt-map refresh. Native GTests were disabled. RNA generation still reports existing defaults for VertexGroupsModifier.noise_group and SpacePattern.zoom. No DNA or C++ changes in Stage 2. See [artist workflow](materials/WORKFLOW.md) and [library measurements](materials/PILOT.md).

**4.1** — Release 994d26fe574c with checkout scripts, `runtime_test.py` passed three tests and `evaluation_test.py` passed ten. A one-tile CPU budget forced LRU eviction and matched disabled caching exactly. Tested changed quality, display settings, operation version, input revisions and mips. Budgets count retained payload bytes. GPU storage and disk spill connect in 4.5 and 4.7.

**7.1** — `generators_test.py` on 994d26fe574c with checkout scripts passed required curvature, inversion, stale input, rebinding and independent paint tests at 64 px. The input sampler also supports optional fallbacks, seed and object dimensions. Registered evaluator budget settings and CI tests.

**6.1** — Reviewed [Painter bake settings](https://experienceleague.adobe.com/en/docs/substance-3d-painter/using/baking/how-to-bake-mesh-maps) and grouped common settings, texture sets and map choices in a Blender dialog. Factory Release 994d26fe574c with checkout scripts passed `bake_test.py` (2 tests) and foreground `bake_live.py` including cancellation, missing UV recovery and 1.25× UI. Screenshots in `~/Documents/ChatGPT/BlendPhys/Materials/Stage3/Bake`. Preflight checks overlapping, collapsed and reversed faces and cage topology. Output memory estimate excludes working storage. Map resolution must match the paint set.

**7.2** — `generators_test.py` passed deterministic output for six generator primitives and analytic slope, bounding-box elevation, mirrored transform, discrete ID and thickness checks. ID and thickness tests use synthetic map fields pending ray baking.

**4.2** — Release 994d26fe574c, `runtime_test.py` passed six tests plus `evaluation_test.py` and `steel_delivery.py`. Empty planes retain no sample buffers, four 256² color fill blocks retained 64 payload bytes. Median 1K plane round-trip over three warmed trials took 1.34 ms float32 and 5.49 ms half. Half peak error was 0.000244 per pass but exceeded 0.002 after repeated height adds. Kept float32. Blender image reads still require full transient RGBA.

**6.2** — `bake_test.py` passed 3 tests on Release 994d26fe574c including an ambiguous duplicate, unmatched suffix, nested transform with collection offset and separate AO geometry. `bake_live.py` showed the low → high preview at both scales and recovered from an unmatched suffix. See [Painter matching by name](https://experienceleague.adobe.com/en/docs/substance-3d/bakers/features/matching-by-name). Geometry Nodes procedural instances must be realized before baking.

**7.3** — `generators_test.py -- Stage3` captured 128 px UV color previews of Tarnished Brass at strengths 0, .45 and 1. Analytic concave and convex fields ordered correctly. Increasing metal exposure left the recess mask unchanged. Fixed refreshing a material before its first layer existed.

**4.3** — Release 994d26fe574c, `runtime_test.py` passed 8/8. Two blur radii with a nonlinear pass between them matched a full sliding-window reference at 1e-6 across four tile corners, opposite edges and partial blocks for clamp and wrap. Global normalization ran once between local passes. Routed the live scratch edge through tiled neighborhoods. `evaluation_test.py` and `steel_test.py` passed.

**7.4** — `generators_test.py` compared five generated masks before and after a 90° rotation. All changed in world space and matched the original in object space. Tested AO fallback and attached AO. Fixed an attempted in-place edit to a read-only direction.

**7.5** — `generators_test.py` checked all six smart presets and six mask presets on a 64 px texture set. The shared Surface Pattern size, angle and seed were copied independently. A later scene seed edit left the mask untouched and a local angle edit changed the pixels. These UV detail masks are independent implementations, separate from the exact live Surface Patterns shaders.

**6.3** — Release 994d26fe574c `bake_test.py` passed 5 tests. A beveled high mesh over mirrored UVs verified front/rear limits, extrusion, custom cage and DirectX inversion. Checked missing rays and reversed hits in the packed red/green RAY_ERRORS image. `bake_live.py` verified projection setup, cancel and one-step undo at 64 px. Uses evaluated meshes, Blender BVH and MikkTSpace, independent of renderer selection. Backfaces are flagged as likely wrong hits. The overlay records no automatic judgment of two front-facing candidates.

**4.4** — Release 994d26fe574c, `runtime_test.py` passed 10/10 including one hundred superseding edits, brush and object priorities, 513→257 preview, idle refinement and undo cancellation. Passed `evaluation_test.py`, `anchor_test.py`, `steel_test.py`, `steel_delivery.py` and `generators_test.py`. Timers yield between layers and always flush before saving. Only eligible mesh-mask fields reduce their resolution. Complex layers still occupy the main thread for one evaluation.

**6.4** — `bake_test.py` passed 6 tests at 32² on 994d26fe574c, including rotated nonuniform scale, object-space normalized position, object and world normals, raw Material and Object Pass Index values, and nearest-corner integer attributes. Missing attributes did not replace previous images. `bake_live.py` verified map checkboxes, bake and undo at two UI scales. The independent workspace header under development reported a startup error during this run.

**5.1** — `workspace_live.py` ran in factory Layout at 1280 × 940, 100% and 125%. Opened a copy of the Texture Paint workspace with UV and Material Preview editors, brush shelf, material slots and editable layer properties. Maximized UV and 3D and restored split. Removed a duplicate material selector and widened the inspector. Existing workspaces and keymaps remain untouched. Screenshots in Stage3/split*.png.

**6.5** — `bake_test.py` passed 7 tests on 994d26fe574c. Open plane AO was 1 and thickness 0 with alpha 0. A separate corner occluder darkened nearby points and deflected the bent normal, repeated 32-sample results were identical, and a 0.375-unit slab matched within 1e-5 until the distance limit was reduced. `bake_live.py` baked seven maps and undid them with no startup errors. Thickness measures the nearest inward crossing, including other surfaces in the matched source group. CPU time scales with covered texels and sample count.

**6.6** — 994d26fe574c `bake_test.py` passed 9 tests. Measured +0.035 and −0.015 signed relief, vector displacement, a flat plane, hard crease, split islands on a concave fold and smooth normal variation. `bake_live.py` passed with radius controls visible. Height and displacement are relative to the low surface in low object units. Geometry-mode crease influence extends through adjacent triangles. Normal-map spreading is bounded to 64 texels for this CPU path.

**5.2** — `workspace_live.py` switched painted coverage to mask, created a second slot with 1001, 1002, 1011, changed layer on 1011 and switched back. Fixed the old image persisting on fast slot switches. `stack_v2_test.py` rejected duplicate tiles and checked missing object and UV states. Pinned images keep their chosen image and the header indicates the difference.

**4.5** — Factory foreground 994d26fe574c, `gpu_live.py` on Vulkan RTX 4070, driver 580.196.11. Six ordered blends, four channels, clipping, masks, smooth and hard levels, inverse and periodic patterns matched CPU on 259² with peak channel delta 2.61e-7. Four work blocks dispatched per channel. A warm repeat uploaded nothing and one edited block uploaded one atlas. `runtime_test.py`, `evaluation_test.py` and `anchor_test.py` passed headless. Kept thresholded motifs and custom surface groups on reference samplers.

**6.7** — 38a79b89215c `bake_test.py` passed 11 tests. Captured a native Sculpt layer mask, read a color attribute and measured 0.125 relief. Exercised existing sculpt refresh, mask changes, source swaps, transform, modifier and topology invalidation. Preserved projected normal inputs when a recipe requested a valid map. `bake_live.py` passed both scales and undo. The initial headless Sculpt fixture required initializing the undo stack before invoking layer tools. Grid-based Multires masks require transfer to a matching mesh.

**4.6** — Release 38a79b89215c, foreground `gpu_live.py` verified missing compute, forced half-height dispatch and simulated Vulkan device loss after two blocks. Failed requests discarded partial cache entries and replayed all channels, matching CPU exactly. Headless `runtime_test.py` passed 11/11 plus `evaluation_test.py` and `steel_delivery.py`. Real hardware reset was not induced.

**4.7** — Release 38a79b89215c, `runtime_test.py` passed 14/14 after fixing non-contiguous broadcast fills during spill. Verified quota eviction, version rejection, corruption and missing-directory recovery, simulated read-only/full disk, failed rename cleanup and equivalent output after deleting the cache and reopening the saved project. Disk spill is opt-in and session-local.

**6.8** — 38a79b89215c `bake_test.py` passed 12 tests including two selected objects, a cross-tile island on 1001, 1002 and 1011, absent 1012, explicit tile subsets, no 1010-to-1011 wrapping, partial coverage and exact integer IDs. Nearest-island dilation copies RGB without filling coverage alpha. `bake_live.py` verified 2×2 samples and padding with undo at both scales. Supersampled buffers are resolved one tile at a time. Resolved outputs still share memory until a whole set has been padded.

**5.3** — `layer_tree.py` passed nested visibility and opacity, solo, grouped undo, remapped duplicates, blocked clipping and reference moves and native lock/unlock strokes. `drag_live.py` initially found that grips waited for release. Modal grip buttons now activate on press. Retested the real handle, move and single undo in Material Paint, 1280 × 940, cdb024ffe34e. Swatches sample 16 rows of color, coverage and masks. The lock protects brush strokes, separate from material parameters. Activated the tested preview quality and AUTO backend.

**6.9** — Release cdb024ffe34e passed `bake_test.py` 14/14 three times and `bake_live.py`. Changing only the sample count rebaked AO alone. Cancelling halfway through a two-set job and failing an assignment on the second set retained every original image, anchor and dirty mask. Fixed unstable cache keys caused by unused generated UVs on a beveled high mesh. Signatures include the low UVs and relevant input data. Staged outputs still consume memory until publication.

**5.4a** — Factory foreground at 1280 × 940 and 125% scale selected the new paint image, restored the layer canvas and verified Blender’s active brush slot. Background tests check half opacity, bypass, reset, invalid moves and an independent duplicate. Each effect uses a packed image. The ordinary painted layer mask remains a separate final override. Live effects currently use one tile.

**6.10** — Release cdb024ffe34e passed `bake_test.py` 15/15, including saving a named preset, reopening an unbaked project in a clean background session, applying it and regenerating bit-identical maps via `bpy.ops.material.bake_setup()`. Foreground `bake_live.py` inspected RAY_ERRORS in an unpinned Image Editor, restored the previous image and mode, undid a bake, cancelled a 128-sample run mid-job with Escape, and completed a retry. See `~/Documents/ChatGPT/BlendPhys/Materials/Stage3/Bake/bake-progress.png`. Progress is estimated. Geometry validation, filtering and image packing run on the main thread and can delay cancellation.

**5.4b** — Headless and foreground effect tests distinguish Add before and after a paint mask, compare the live float texture with the evaluated tint, switch to roughness and remove the effect. Layer effects operate on the selected channel before compositing.

**5.4c** — Added Convex Wear from a clean stack in the foreground and in background. The required curvature baked on demand, reset restored its authored threshold and the independent brush slot remained available.

**5.4d** — Foreground and background tests cover equal endpoints, RGB gamma adjustment, evaluation order and removal. Equal black and white points give a hard threshold.

**5.4e** — Native Blender Float Curve mapping with a sampled response table. Checked midpoint editing, separate copied curve data and reset in both Blender test modes.

**5.4f** — Checked exact transitions at a painted step and wrapped/clamped image boundaries in foreground and background. Uses the halo-aware implementation from 4.3.

**5.6** — Reviewed [Painter channel choices](https://experienceleague.adobe.com/en/docs/substance-3d-painter/using/interface/texture-set/texture-set-settings). cdb024ffe34e passed `channels_test.py`, `output_test.py` and foreground `channels_live.py`, including 1.25× UI, cancel, undo, missing input, duplicate, save, reopen, PNG and EXR. Opacity leaves layer alpha intact. Height detail is reoriented onto normalized authored vectors in OpenGL tangent space before optional DirectX green inversion. Additional channels are opt-in per layer and appear in Preview Export and delivered images. The original live shader remains unchanged. HDR emission requires EXR. Screenshots in `~/Documents/ChatGPT/BlendPhys/Materials/Stage3/Bake`.

**5.4g** — Foreground and background tests show the blurred step regains contrast without overshooting mask bounds. Height filtering preserves signed values.

**5.4** — Color correction completes the eight families. Bottom-to-top in each scope, topmost shown first. Opacity, bypass, copy, reset and movement apply to both scopes. Linear RGB luminance and exposure checked numerically in both test modes. Effects on layer content target the four standard authoring channels. Extra outputs use their own controls.

**5.5** — Painted a dashed height field and drove three independent results. Checked outer shadow and dirt bands, the thread highlight, union with another coverage reference and all three responses after erasure. Follow expands the containing folders, Inspect isolates the source channel and Back restores the consumer and prior solo. Background and foreground checks include duplicate names and missing destinations.

**5.7** — Fill → Projection supports image selection, alternate UVs, pivoted rotation, offsets, signed tiling, physical size, triplanar blending and a 3D translation/rotation gizmo. Mirrored transforms preserve local orientation. Stacked UVs resolve in mesh triangle order, last triangle wins. Foreground testing caught invalid gizmo array binding and shutdown cleanup. Fixed both and retested at 125%, including numeric placement. Manual drag feel unverified. Addressing and missing UV checks pass in both modes.

**7.6** — In a foreground and a background file, saved a six-layer folder with and without a dirty mark. Reopened the standalone assets, checked internal links and verified there were no mesh bindings. External references require freezing or exclusion. A live surface-pattern, raster or baked-coverage layer requires conversion before publication. Source UV swatches include the source look. Recipes are local packs, separate from the verified Core collection.

**5.8** — Release cdb024ffe34e with checkout scripts. `flatten_test.py` compared separate and ORM output, nine channel values and alpha within 3e-5 on the six-layer steel recipe. Checked original retention, packed images, save/reopen, duplicate, anchor remapping, damaged-link rollback and sparse 1001/1002/1011 with clipped patterns and nonlinear scalar blends. Foreground `flatten_live.py` exercised the reference list, cancel, create copy and undo/redo at 100% and 125%. See `Stage3/Bake/flatten-copy-*.png`. Apply targets enabled mask effects. Rasterized layers retain live opacity, clipping, channel blends and editable coverage. Large copies are synchronous and can consume substantial memory.

**5.9** — Use **Inspect** in the Material Paint 3D header, or search for **Inspect Paint View**. Active-tile channel solo, mask tint and adjustable UV checks share a viewport draw handler. Neutral Lighting exposes environment rotation. Restore View reinstates prior overlays and lighting. Factory cdb024ffe34e passed `view_test.py` with scalar, HDR, normal and user channels, inverted masks, split material slots and three shading modes. `view_window.py` verified rendered checker and overlay pixels, live synthetic tilt and pressure, keyboard search, save callbacks and restoration at 1120×780 and 125% UI under the guarded allocator. See `~/Documents/ChatGPT/BlendPhys/Materials/Stage3/Inspection`. The preview texture is capped at 1024 px. Hardware tablet ergonomics are unverified. When the cursor is over an editor, the workspace keeps the source widths to avoid a failed area-move poll.

**7.7** — A search for a freshly authored Smart Material in the native shelf survived drag cancel, drop and undo. Two instances stayed independent. Reset, published revisions, stale-version rejection, replacement, detach, offline reopening and wrong-kind conflicts passed. Updates preserve local paint and untagged effects, block structural mismatches and show affected controls first. Preview pixels only include published content. Use a separate insertion for incompatible layouts.

**4.8** — [Runtime matrix](materials/RUNTIME.md) records all trials, main-thread stalls, transfers and memory. Kept 256 px blocks. Four dense 2K layers favored CPU and eight favored compute. Legacy median through swap 88.35 ms versus 88.44 ms baseline. Reduced previews at 2K met 100 ms p95. Full 4K refinement still took 1.15 s median. Synthetic redraws do not certify physical display FPS. At 4K with 20 layers, peak RSS reached 2,379 MiB. Sparse 8K requests across four UDIMs reached 2,618 MiB. The first endurance process received SIGTERM after 1,252 s. A second completed 601 s. Across both, 3,800 edits and 380 reloads kept 15 images, zero pending jobs and zero retained preview bytes at each sample. The alternating-file variant also passed. Continuous 30-minute verification remains open. Release 43afb19dc828 passed runtime 14/14, evaluator 10/10 and foreground GPU recovery and eligibility checks.

**5.9a** — A fixed 40 px crop could fit inside one UV check at 1280×940. `view_window.py` now samples the projected cube and leaves an active inspector on exit. Unregistration releases the draw handler without traversing screens once file access is restricted. Both 1120×780 and 1280×940 passed with 125% UI and the guarded allocator. No shutdown errors or leaked blocks. See `Stage3/Inspection/1120` and `Stage3/Inspection/1280`.

**7.7a** — Factory 43afb19dc828 with checkout scripts, offline `stage_three.py -- ~/Documents/ChatGPT/BlendPhys/Materials/Stage3`. Applied Weathered Painted Steel and Glazed Pottery, activated Core Gouache and Tapered Ink in the UV editor and replayed pressure samples on five paint layers. All coverage samples survived replacement of five mesh maps per set and save/reopen, then each unchanged rebake skipped all five. At 1024², color, ORM, signed height and tangent normals matched preview-derived values within 1e-5 for EXR or one code for 16-bit PNG. Fresh Blender also reopened both projects without linked libraries and checked EXR color and height. Inspect the editable blends, Cycles renders, exported maps and checks.json for Racing Helmet and Jade Newt under Stage3/Projects. This is scripted input, not a physical tablet test.

**7.7b** — The first background project replay exposed a null undo stack in image painting. A temporary stack now lasts only for the synchronous stroke if a script has no explicit history. New 2D and projected stroke tests verify changes without history and exact undo after an explicit push. Restore the normal editor context before calling global undo. Undo inside an inactive temporary screen override crashed when restoring the UI. Replayed both 1K projects twice in independent offline sessions without an initial undo push. Set stroke_seed for repeatability after finding normal brush randomness varied initial coverage counts. Matching counts on both seeded runs, five maps rebaked per set and no lost strokes. Also registered the headless Stage 3 suites.

**7.7c** — [Stage 3 guide](materials/STAGE_3.md) covers the review projects, setup, placement, masks, presets and current limits. Release d36aa08f6e1 with installed scripts under build_gu. The initial 73-test pass caught two out-of-date installs for stamp switching and recipe swatches. After reinstall, the full CTest selection including adjacent sculpt, weight, vertex and Grease Pencil passed 74/74, with 36 material and library tests. The standalone library checks passed 24/24. GTests were disabled. Original V1 fixtures reopened and all four stylized foreground checks passed. Exercised workspace controls, drag undo, cancellation, GPU fallback, curve and fill controls, browser, custom shelf drop and inspector. Actual projects initially opened too small. Fitting the active mesh to the new pane gave 72% and 70% projected bounds. Both projects opened without linked libraries in separate foreground processes. The active 3D slot and UV image matched Scratches and Smile. Retested the workspace, layer drag and checker after reframing. No physical tablet or display-latency measurement.

**8.1** — designer_prototype.py compared the same 127 × 65 noise-to-height adapter. Both ID owners accepted asset marking, undo and headless save/reopen with identical samples. The compositor supports stock groups, but every custom operation needs an adapter with hidden metadata and cannot rely on the compositor for typed height, ID and bundle semantics. Choose a dedicated registered tree with explicit nested graph references and shared CPU operation declarations. Both require the operation implementation on the receiving build.

**9.1** — `designer_sources.py` passed three factory Blender cases and the bundled Python reference run. Tested signed and HDR sources, missing maps, NaN and infinity, division by zero, negative square root, zero-length normals, physical centers on a 9 × 5 grid and mirrored edge agreement. The Math example produced Stage4/example-math.png and JSON, median 9.80 ms at 512². [Node guide](materials/DESIGNER_SOURCES.md) covers units and reproduction. Editable graph compilation is checked with the assembled examples in 9.13.

**9.7** — Release d36aa08f6e1a with checkout scripts. `designer_filters.py` compared 32-pixel filters at processing boundaries with full-image passes and an independent Gaussian kernel, checked signed HDR output and low-budget fallback. `designer_filters_live.py -- DIR 9.7` added and undid an unconnected node on a linked graph at 100% and inspected it at 125%. See [filter guide](materials/DESIGNER_FILTERS.md) and Stage4/Filters for thumbnails, timings and screenshots. CPU only. The editable examples are also exercised as a set once graph evaluation is registered.

**8.2** — designer_test.py exercised the tree owner, menu operations and bad parameter cleanup. designer_live.py in a factory window switched from Layout, used a frame and a reroute, pasted five nodes and undid the paste, cleared object selection, and opened Add with Search at 125% scale. Saved graph.png and graph_add.png. The graph data-block pin controls editor context.

**9.8** — Release d36aa08f6e1a `designer_filters.py` compared all five transforms at full and tiled scale including maximum strengths, identity, wrap, clamp and offsets above 1e34. `designer_filters_live.py -- DIR 9.8` opened the Swirl graph at both UI scales and undid an extra disconnected node. Stage4/Filters/9.8.json measures a 256² CPU pass. Beyond floating-point precision a wrapped offset no longer has a meaningful fractional coordinate.

**9.2** — Seven factory Blender source tests passed, including registration of both editable examples, signed masks for all five shapes, wrapping, corner rounding, one- and five-pixel transitions at 256² and 4096² and an insufficient budget. Stage4/example-shapes.png and JSON recorded a 512² median 87.20 ms. Stretched and conic distance approximations are described in [the guide](materials/DESIGNER_SOURCES.md).

**8.3** — designer_test.py exercised the conversion matrix. Scalar, height and mask interoperate, clamping on entry to a mask. Numeric to linear color replicates RGB with opaque alpha. ID, encoded normal, vector and material require exact types. designer_live.py connected color to Remap at 125% scale and showed the expected red Value needs Scalar error on that input (graph_error.png).

**9.9** — Release d36aa08f6e1a `designer_filters.py` checked empty, full, holed and one-pixel masks, both edge modes including one-dimensional images, physical dimensions and reduced memory against a brute-force Euclidean reference. `designer_filters_live.py -- DIR 9.9` displayed Bevel at two UI scales and undid an added node. Stage4/Filters/9.9.json recorded a 4.0 MB traced CPU peak at 256². Memory fallback uses smaller strips and a resolution recommendation if even one cannot fit.

**8.4** — designer_test.py passed the manual diamond, one shared computation, unused invalid image, clipped mip snapshot, group output and both loop cases. designer_filters_graph.py passed through the same compiler. Requests crop after whole-field generation, preserving filter neighborhoods.

**9.3** — Eleven Blender tests passed. Compared all three compiled tiny graphs to the direct references at 129 × 83, verified odd-sized identity, mirror and channel round trips, crop errors, polar round trip on the sampled disk, repeat borders, nearest ID resizing, straight alpha and HDR blending. Stage4/example-transform.png and JSON recorded a 56.22 ms median at 512².

**8.5** — Six designer_test.py cases passed. The root request fixes output dimensions, a graph can work at a relative power of two or fixed W × H, then resamples at pixel centers with repeat or clamp and nearest ID. A 6 × 3 graph at 3 m spans 1.5 m vertically. A seeded operation probe matched 41 + 13, an instance override differed, and returning to the original seed was exact. Whole fields precede any tile crop.

**9.10** — Release d36aa08f6e1a `designer_filters.py` verified diagonal choice, seam joins, full masks, seeded flood, exact wrapped bounds and centroids, stable ID colors and low-memory diagnostics. `designer_filters_live.py -- DIR 9.10` showed the gradient example at 100% and 125% with add/undo. The 256² gradient over four islands used 5.3 MB of traced allocations. IDs survive unrelated additions at the same resolution. Coordinate sorts require a full image and report a budget error rather than clipping labels.

**9.11** — Release d36aa08f6e1a `designer_filters.py` calibrated a flat plane, signed ramp, 50-pixel sphere and hollow. Checked normal lengths, DirectX green inversion, neutral detail and maximum-radius seams. Editable examples evaluated at 167 × 131. Foreground `designer_filters_live.py -- DIR 9.11` exercised add, undo and both display scales. Stage4/Filters/9.11.png shows a CPU normal field. Height AO and cavity are labelled approximations, independent of geometry bakes.

**9.4** — After restoring an interrupted edit and expanding a broadcast stripe in the comparison, 14 Designer and 10 established evaluator tests passed. Checked exact gradient, cell and ID repetition on a 3 × 3 tile, boundary deltas for five continuous generators, same-seed equivalence under reduced workspace and all four existing Paint Pattern signals. Stage4/example-noise.png and JSON recorded a 155.47 ms median at 512².

**8.7** — designer_test.py and designer_reopen.py passed rename, reordering, conditional visibility, removal, orphan detection, independent local overrides, rollback data and saved child references. designer_live.py exposed Wetness on Remap and opened the Designer sidebar at two scales (graph.png). Stored IDs survive a graph copy. Values outside an exposed range block evaluation.

**9.12** — Release d36aa08f6e1a `designer_filters.py` verified one-sided channels and immutable input values, masked weathering, opacity, packed data and tiled output. `designer_filters_graph.py` generated and evaluated all six editable examples at 167 × 131. `designer_filters_live.py -- DIR 9.12` checked a linked Bundle and Pack ORM with add/undo at normal and larger scale. Inspect Stage4/Filters/9.12.png and .json. The packed output is linear RGB data with alpha one.

**9.5** — Sixteen factory Blender source tests passed after correcting the ID assertion's channel dimension. Checked all five families, center density, clipping, missing Pattern, exact ID continuity on wrapped bricks, clamped borders, reverse visitation, deterministic overlap and a smaller scratch budget. The compiled star sampler matched the reference. Stage4/example-distribution.png and JSON recorded a 31.28 ms median at 512².

**8.8** — designer_paint.py matched all eight authored channels at 64² including signed height and encoded normals before optional height-detail blending. Checked mask sampling against bound curvature, failed insertion rollback, independent overrides, retained coverage, filter inputs and a reopened background evaluation. designer_paint_live.py checked the missing Draw-brush message, alpha, mask and regenerate at 125% (graph_paint.png). Graph instances use explicit Regenerate and packed images on one UV tile. Brush alphas are snapshots. Inputs beyond the quick mesh maps require an existing bake.

**8.10** — `library_editable.py` on d36aa08f6e1a published Glazed Lacquer v4, a child graph, a packed image, an adjustable roughness, the Matte preset, thumbnail and detail view. A new offline factory process with a private configuration applied the asset through the Texture Paint shelf and verified the image digest. After moving the pack out of reach, the layer regenerated at roughness 0.83 and the graph evaluated independently at 0.51. No authoring scene was opened.

**9.6** — Nineteen Blender tests passed. Compared six compiled examples with direct CPU paths and exercised HDR extrapolation, endpoint inclusion, flat and low-budget histograms, deterministic stripe reduction, gamma, luminance and independent alpha. Stage4/example-color.png and JSON recorded a 59.19 ms 512² median. The whole-image 2K histogram median was 32.69 ms with 113,648 KiB process peak and an explicit budget error below the minimum.

**10.3** — Release d36aa08f6e1a `designer_exchange.py` checked a 96 × 48 HDR tile with fractional alpha, packed EXR channels, DirectX conversion, clean Principled import and an independent source reload with the same overrides. Bad map, path, digest and occupied output cases failed without publishing partial sets. `designer_exchange_live.py` checked missing folder, cancel, creation and import undo at 100% and 125%. See Stage4/Filters/publish-set-*.png and [local exchange](materials/DESIGNER_EXCHANGE.md). AO remains a utility map. No third-party importer was tested.

**10.4** — Release d36aa08f6e1a `designer_batch.py` executed all five Python operators without an active object and launched two independent factory Blender processes. The complete batch returned exit 0. A missing AO input returned exit 1 with a per-output diagnostic, preserved the successful opacity result and ran the next job without creating a partial set. `designer_exchange.py` also passed. Use [the documented command](materials/DESIGNER_EXCHANGE.md#headless-jobs) with --python-exit-code 1 to propagate script errors.

**8.6** — designer_workspace_live.py opened a copy from Layout and applied the material from the Properties column. Checked the Image Editor histogram, 2D output pin, unpin recovery after deleting that output and 3 × 3 tiling on all five preview shapes across two UI scales. No scene objects were added. Designer uses the native Image Editor sample tool for pixel readout and Add/Search as its node library. Studio preview approximates lighting from color, AO, roughness, metallic and normal or height. See designer.png and designer_histogram.png.

**9.13** — Nineteen source cases and `designer_sources_examples.py` passed. Checked 256² previews, 2048² outputs, instance overrides, stable control IDs, unit tangent normals and exact reopening. Inspection caught wrong ordering where the final row of scales wrapped to the first. Ranking each periodic copy by its actual position fixed it. Extended twill arches across the whole run. Stage4/Examples contains the editable file, lit swatches and graphs.json. One six-channel 2K evaluation per material took 2.09, 1.61 and 1.80 s respectively, with cumulative process peak 938,660 KiB.

**8.9** — Eight designer_test.py cases passed. Cache keys cover effective settings and numeric inputs with a per-view byte budget. designer_workspace_live.py pinned height, changed color and verified a cache hit and no new 2D image write. Pause stopped pending edits, resume rendered the new seed, and removing the pin target showed recovery guidance. UI cancellation applies before processing starts. Synchronous CPU operations finish their current call. Headless cancellation checks between nodes.

**10.5** — designer_clay_live.py and designer_clay_verify.py ran an independent scripted artist pass in Stage4/Clay. Exposed Crack Density and Glaze, published editable source and three EXRs, applied to a plane and painted an inverted gold mask. Reopening matched graph pixels exactly, EXRs and composited color within 1e-5 and four PNGs within one code. Corrected cropped studio shapes on wide screens, opacity inspection, unsaved preview marker, duplicate labels and the generated mask name. Retested at 125%. Scripted inputs do not establish physical tablet behavior.

**10.1** — Factory Blender passed all template, graph publication and editable library checks. From Layout, tested the empty graph, selected mesh, missing base paint, missing UV, 125% scale and untouched original material. A second inspection corrected overly close framing and made decal opacity the first 2D view. Stage4/templates-menu.png and templates-large.png show the workflow. Publication checks now enforce channel and source compatibility and carry the declared source origin.

**10.2** — designer_groups.py preserved a shared external input and two outputs exactly at 113 × 69 before extraction, after applying a preset and on reopening. Rejected a discontinuous selection that would create a cycle. designer_groups_live.py tested invalid selection, Make Material Group, named preset, entering and leaving the child and undo at 125% (graph_group.png). Extraction accepts operation nodes. Keep output nodes, layout frames and reroutes outside the selection. The parent supplies external inputs when previewing nested work.

**10.5a** — Opening Brick and Smart with saved UI originally crashed because RNA copies had zero users and Blender omitted the active workspace. Retain both optional workspaces on save. Guard cache invalidation before screen initialization and retain the current UI if a file lacks an active layout. designer_load_ui.py passed headless and foreground with undo, restored pin, rendered preview and a deliberately omitted workspace. The original failing Ceramic file also reopened with its graph intact. Regenerated the three review files and checked each in a fresh window.

**9.13a** — The foreground `designer_sources_live.py` sweep showed a clipped Operation label and two examples with a link hidden behind an unrelated node. Full-width selectors and stacked sources keep the links and modes visible. Added and undid an extra node for all six examples at normal scale, then framed them again at 125%. See Stage4/Sources. The 20 source, eight editor, three template and group round-trip checks passed. Shape-specific controls and comparison tolerance retain hidden values.

**10.5b** — [Stage 4 review](materials/STAGE_4.md). Hid incompatible actions and irrelevant settings, added a route back from graph layers and covered template choices in stylized/ui_test.py. The first combined run found one newer publish test against earlier installed scripts. Reinstalled the finished checkout. CTest in build_gu passed 91/91 in 96.65 s. The library unittest suite passed 24/24. Six installed Designer foreground scripts, four legacy paint window checks, V1 project verification and the clay export comparison passed. Reopened Showcase/Brick.blend and Smart.blend offline in the installed build. Eleven packed 1024² channels matched graph samples within 1e-5. Neutralizing AO and curvature independently changed 219,422 and 192,620 helmet color pixels. Both exposed-control edits restored the original values. Review files are outside Git. Only scripted brush and UI input was tested.

**11.1** — Factory history_test.py passed dirty nonadjacent tiles, local copy, mask isolation, save and reload. history_live.py confirmed locked targets rejected and undo restored Raster only in Material Paint at 1× and 1.25× (Stage5/record-large.png). Recording data and stroke interaction follow in 11.2–4.

**12.1** — Factory Blender passed four surface_tools_test.py cases covering connected and hidden faces, reversed UVs, an editable mask, ID selection and a locked second set. Foreground surface_tools_live.py -- DIR FILL checked cancel, face picking, 1,024 painted texels and undo from Layout at two UI scales. Captures are in Stage5/Tools. [Guide](materials/SURFACE_TOOLS.md) explains shared UV pixels and recorded layer limits.

**11.2** — history_test.py round-tripped 5,000 samples in multiple blocks on an editable layer, retained the earlier brush spacing and rejected an incomplete record. Stores brush / tip identifiers and dynamics. Pixel-dependent tools need 11.6 checkpoints.

**11.3** — history_test.py captured front view with clipped start, verified barycentrics and recomputed visible texels from serialized triangles after leaving the view. Separate islands share the projection. Texture set IDs exclude unrelated slots. Triangles straddling the eye plane are skipped.

**12.2** — Five surface_tools_test.py cases passed. Checked open and closed paths, independent taper and twist, a custom tangent, exact regeneration and changed normals on a bent panel strip. Foreground STITCHES checked Esc, two handle picks, Enter, undo and larger UI. Replaced driver-dependent point sizes with explicit handle disks. The [path guide](materials/SURFACE_TOOLS.md) explains regeneration and stable topology.

**13.1** — Release f50030167c5e with checkout scripts. `delivery_tiles.py` verified tiles 1003, 1015, 1031, lone 1016, a 7 × 3 emission input, patterns, active tile, graph filters and masks, packing, preview, merge, reopen, PNG and EXR. A missing tile blocked selection, packing and export. Classic tile-count behavior and the stack, channels, bake, flatten and graph tests passed. Foreground `delivery_live.py -- tiles DIR` rejected a duplicate, replayed a UV stroke affecting only tile 1015 (1,070 pixels), retained the tile when adding a mask at 125% and undid that action. See Stage5/Delivery. A first scripted undo without an operator undo boundary hit an invalid image. The test now requests undo explicitly and internal tile operations do not push independently. Paint buffers remain square per set. Ordinary rectangular channel textures resample to each tile. Older single-tile steel recipes and ordered live effects retain their scope.

**12.3** — Six surface_tools_test.py cases passed. A flat cap initially admitted the swept radius from the next subdivision, corrected by clipping the entire end region. Verified joins on a tight corner, a mirrored UV seam, all three caps, phase shift and exact regeneration after reopening. RIBBON foreground passed placement, cancel, undo and larger controls. Texture phase applies to the built-in stripe pattern.

**11.4** — history_live.py sent real left mouse, Esc and Ctrl events with factory preferences at 125%. history_test.py replayed 2D and 3D strokes with clipped starts, pressure, tilt and seeded scatter. Corrected float division to Blender’s byte conversion for exact matches. Recording uses a deterministic round Draw renderer with a line guide until release. Textured and mirror brushes remain native raster inputs.

**11.5** — history_test.py checked disable/delete parity, a diameter and strength change, invalid index and offline reopen. history_live.py exercised foreground undo and redo across UV, 3D and toggle actions. The timer harness must pass undo=True as the UI does. Rebuild starts at the original, so there is no stale intermediate cache.

**13.2** — Factory f50030167c5e `delivery_sets.py` created three adjacent sets in one operation. One native projected stroke changed 467 and 2,400 texels at 128 and 256 px and zero in a locked 64 px set. Checked independent layer locks, checked-only setting copies, missing/duplicate overrides and 7 × 5 roughness replacement. `delivery_live.py -- sets DIR` opened Texture Sets from Layout at two scales and undid a batch lock. Classic multi-material strokes, UI, channel and UDIM regressions passed. Setup keeps independent input resolutions. Overrides affect proof and export only. See Stage5/Delivery/sets-1.25.png.

**12.4** — Nine surface_tools_test.py cases passed after constraining the test decal to the region where depth separates both halves of a folded wall. Tested wrapped versus planar coverage on a curved helmet dome, opacity and straight linear pigment on tiles 1001 and 1002, hidden channels and empty selection. DECAL passed placement, outline, cancel and undo at normal and larger scale. Curvature uses local arc approximation, not an occlusion bake.

**11.6** — history_test and history_live verified dirty image rejection, checkpoint locking, repeat protection, tamper detection and exact pixels. Capture Raster Edits snapshots the complete visible result at source resolution, independent of the original clone source, stencil or tip. It does not reconstruct sampling dynamics.

**12.5** — Ten surface_tools_test.py cases passed. Compared imported sRGB PNG patches to linear expected values, both flips, a quarter turn and inverted luminance. The foreground PROJECTION check caught an invalid camera offset copy. Fixed it and verified view restoration, overlay, placement and undo at 100% and 125%. Visibility rays run against the active texture set.

**13.3** — Factory f50030167c5e `delivery_templates.py` round-tripped the template in a .blend. Independent Blender readback checked straight sRGB, premultiplication, inversion, constants, transparent padding, range warnings, bottom-up TGA, PNG8/16 and float EXR. Traversal and invalid filename tokens were rejected. `delivery_live.py -- templates DIR` tested empty state, both UI scales, editing, export and undo. See Stage5/Delivery and [delivery guide](materials/DELIVERY.md). The sRGB transfer assumes linear Rec. 709. Padding uses local coverage within each tile.

**12.6** — Eleven factory surface checks passed. Transferring a signed engraving across a mirrored UV seam changed tangent X from +0.6 to −0.6 while preserving Z, metallic, roughness and height. Changed the source color and verified regenerated pixels exactly matched the frozen snapshot. CLONE foreground checked cancel, two picks, confirmation and undo. Packed snapshots retain source resolution and can increase file size.

**12.7** — Twelve surface checks passed. Verified four stamp profiles and exact quarter-turn normal components at matching world positions despite different UV axis scales. An injected pressure value of 0.25 quartered height while preserving coverage. STAMP foreground checked two placements, cancel, undo and larger controls. Physical pen pressure remains unverified.

**13.4** — Release f50030167c5e with checkout scripts, factory offline. delivery_presets.py passed all 17 decoded files for six target layouts including real green inversion, constant channels, calibrated roughness and smoothness, opacity and signed displacement. delivery_live.py -- presets Stage5/Delivery passed replacing outputs from Layout, cancelling confirmation, undo and 1×/1.25× screenshots. docs/plans/materials/DELIVERY.md records exact target connections. External apps untested.

**12.8** — Thirteen surface checks passed. Verified four patterns against repeated seeds, an alternate seed, a hidden boundary, excessive step count and saved field settings. TRAILS foreground checked two emitters, Esc, preview, Enter, exact regenerated pixels and undo. Split the clipped field vector into labeled axes for larger UI. The integrator follows the visible active mesh and limits traversal at sharp folds.

**13.5** — Factory offline f50030167c5e with checkout scripts. delivery_sources.py compared paint, analytic Principled composites and EXRs, then rendered the source and a fresh Principled reimport in Cycles under white light (72² fixture, pixel mean difference 0). Verified named noise-link refusal, EMIT, Combined, tile 1013 and scene cleanup. Denoising was disabled after observing altered colors on a small bake. delivery_live.py -- sources Stage5/Delivery passed invalid routing, correction, undo and 1×/1.25× screenshots. Isolated custom bake uses base mesh and neutral environment, RGBA only. Other scene geometry, modifiers and custom channel networks require separate handling.

**12.9a** — Factory foreground surface_tools_review.py -- DIR passed simulated 3D face fill, Ctrl erase of that face in 2D, UV stitches, 3D stamp cancellation and return to the native brush after N and F. Corrected stale controls in the other editor. Captures in Stage5/Tools/review-*.png. A virtual tablet entry alone cannot establish physical input. Pen calibration, hover and physical mouse and stylus handling in 12.9 remain open.

**13.6** — Factory offline f50030167c5e, checkout scripts. delivery_publish.py passed ten outputs on two sets, sanitized case collisions, missing override, stale map, cancellation across sets, injected ENOSPC after partial write, concurrent destination and damaged pixels. Regressions delivery_templates, delivery_presets, delivery_sources passed. delivery_live.py -- publish Stage5/Delivery exercised both scales from Layout, Esc during staging, second attempt publishing all ten files, refusal to overwrite. Corrected an unsupported Event.timer access found in the foreground test. Estimates use raw bytes. Cancellation is between files.

**15.1** — Factory integrations_test.py verified changed UV regions against a full raster, ten queued edits coalesced into one refresh, missing basis diagnostics and unmodified vertex coordinates. Foreground 15.1 verified missing input, automatic updates, freeze and undo at both scales. Inspect Stage5/Integrations/Sculpt Wrinkles.blend and the [input guide](materials/INTEGRATIONS.md). RNA still publishes complete changed tiles.

**13.7** — Release f50030167c5e checkout scripts. delivery_portable.py saved a copy, changed the upstream file and opened the moved Unicode directory in a separate offline Linux process with an empty BLENDER_USER_CONFIG. Rejected a wrong hash, restored a renamed file and checked relative Windows-style path interpretation. delivery_live.py -- portable Stage5/Delivery tested cancel, collect and existing folder refusal at 1×/1.25×. Packed paint and still images supported. Unsupported external dependencies need packing/localization first. 13.7b separated for an actual second operating system, unavailable here.

**13.8** — Factory offline f50030167c5e, checkout scripts. delivery_character.py -- Stage5/Delivery/Character built Pip.blend, reopened and published 15 verified files for 4 sets and 5 tiles in Textures-v001. Checked the wrap seam on skin, +Y/−Y data conventions via earlier preset tests and signed metal normal slopes on UDIMs 1001 and 1003, woven roughness, star transparency and exact names. Reviewed the 840px CPU Cycles Pip.png. delivery_live.py -- character Stage5/Delivery checked selection preview and cancellation at 1×/1.25×. Decorative eye and studio props use plain materials. No external glTF viewer, Unity, Unreal, Substance or other OS tested.

**11.7** — resolution_test.py -- large rebuilt 1024 → 4096 → 1024, exact against independent paint, with an interrupted copy retaining all original buffers. Checked graph, raster, steel rebake and file reopen. resolution_live.py verified the estimate dialog at 1× and 1.25×, cancel, same-size rejection, resize and undo. Estimates are CPU planning values. Explicit bakes require matching roles and settings, other unrecognized maps remain stale. Interactive cancellation is before execution.

**15.2** — Three integration checks passed. Compared geometry numerically with the texture under nonuniform object scale and rotation, checked independent sizes and changed the seed after detaching paint. A sculpt undo entry originally hid the material change. The pair now starts from Object Mode, with explicit link state and reversible detach. Foreground 15.2 verified creation, overrides, undo at the larger scale and saved Stage5/Integrations/Shared Pattern.blend.

**11.8** — transfer_test.py exposed and fixed a 22-texel seam where adjacent triangles shared an edge. Verified exact UV mirror, changed topology, distance failures, flipped faces, real overlaps, discard and local repairs. transfer_live.py exercised both scales and UV diagnostics. Uses base mesh geometry and matching tile lists. Closest finds world-space points, transfers painted pixels and leaves recorded history editable on the untouched source. Add or select a material on the destination first.

**15.3** — The garment fitter’s UV and edge marking functions built a sewn pair. Both sides match pixel for pixel along the join for stitches and seam falloff. Tests cover panel selection, grain alignment and missing attributes or invalid topology. Four integration tests passed. A foreground add, freeze and undo left Stage5/Integrations/Sewn Panels.blend and two UI captures. Stitch phase and distance approximate geodesics on mesh edges.

**11.9** — history_test.py checked an enforced checkpoint cap, corrupted snapshot, manual compaction and recovery from the last saved file beside a simulated partial write. history_live.py verified undo restores stroke history. Limit per canvas is 2048 entries, eight checkpoints or 1 GiB of payload excluding the original. Replay only needs packed images and embedded samples. Recovery with an interrupted Blender process follows under 14.1.

**15.4** — Five integration tests passed. A captured point attribute and imported samples covered mean contact, cumulative sliding, peak strain, invalid topology, gaps and reverse access. The frame observer saw exactly six requested frame changes and zero added by paint export. The foreground demo froze and undid, then a fresh profile reopened Recorded Slide.blend and reproduced masks at frames 1, 8, 2 and 1. Inputs are explicit cached fields. Native physics does not emit all three automatically.

**14.1b** — The Industrial library prototype rejected a legal lower bound of 0.12 after RNA rounded the socket. designer_test.py passed all nine cases including lower and upper endpoints, invalid inputs and preserving exact authored overrides through migration.

**15.5** — Six integration tests, the foreground pose demo and four CPU Cycles renders passed. Random frame access, a direct shape-key change, two rest choices, topology rejection, streaming fallback and frozen masks were checked. Render luminance matched at frames 1 and 9 and darkened in order at frames 7 and 3. Reusing the bounded UV lookup reduced changed 512px grid-frame updates from 577–615 ms to 26–31 ms. See Stage5/Integrations/15.5-performance.json and Pose Wrinkles.blend.

**14.1c** — resolution_test.py now verifies rollback and successful resize when the same material occupies two slots and isolates a duplicate mesh from a later resize. Unshared materials retain their name and therefore their export token. Independent shared copies receive their own set IDs. transfer_test.py retained the active destination slot behavior.

**14.1d** — history_test.py and history_live.py passed. Resume rejects native changes until captured, and recorded Draw checks the image before taking input. Projected edits stay within the captured diameter. Replay uses face-angle falloff and extends edge pixels into UV gutters, stopping at adjacent UV islands.

**14.1e** — Factory db331e0ce8e0 with checkout scripts. Reproduced an unchanged projected HEIGHT and DISPLACEMENT pair refusing resize because automatic RAY_ERRORS could not be selected. resolution_test.py verified original signatures before staging, unchanged source after removing the high mesh or changing ray range, a 32→64 resize with projected relief and diagnostics, and a 96 px low-only rebake without obsolete diagnostics. transfer_test.py, all 15 bake_test.py cases and resolution_test.py -- large at 1024→4096→1024 passed.

**15.6** — All six Paint Style presets matched the legacy filter within 2e-6 including transparent pixels. All 15 templates, integration tests, graph paint, budget checks and a foreground Pastel preview passed. Stage5/Integrations/Lit Gouache.blend has a 1K lighting bake, editable directional grain and two correction layers. Replayed authored pressure paths through native Texture Paint with Tapered Ink, then reopened and regenerated the filter. All 1,402 cheek and 811 accent pixels persisted. Cycles and Eevee rendered the character. The paths used simulated pressure without physical tablet testing.

**14.1a** — CTest discovered all 20 new workflow tests in the installed build including the separate library install, transfer and style integration cases. 20/20 passed in 12.19 s. The remote install fixture serves only temporary files on loopback.

**14.1** — history_recovery.py stopped a disposable writer at save_pre. The earlier saved version and autosave both reopened, the latter with matching pixels for a recorded stroke plus a native checkpoint after removing the external tip. Linked edits blocked, append and independent copy passed. history_live.py verified undo and redo. The batch, history and runtime suites cover cancellation and cache disposal. Release db331e0ce8e0 rechecked the original V1 file, exported maps and independent packed asset in read-only mode. Four stale sculpt maps refreshed in memory.

**14.2a** — Release db331e0ce8e0, Linux GeForce RTX 4070, NVIDIA 580.196.11. gpu_live.py passed on both Vulkan and OpenGL, peak absolute CPU difference 2.6077032e-7 on each. Smaller batches under pressure and simulated missing device and loss during execution recovered. See Stage5/Perf/gpu-*.log. Background checks exercise CPU paths. No Windows, Metal, other GPU families or physical device removal tested.

**14.4a** — production_exercises.py ran three measured trials at 256 px per case after warmup. Median time to first material and through verified delivery in ms respectively was 100.60 / 280.93 for steel, 29.05 / 133.93 for glaze and 418.99 / 594.66 for a transferred four-set character. The last measures transfer with the character already loaded. Recovered from unrecorded paint, an invalid exposed parameter and missing destination respectively. First setup failed until a PBR output preset was applied to the first two stacks. See Stage5/Exercises/tasks.json. These timings exclude human interaction.

**16.1** — [Priority review](materials/NEXT_STEPS.md) ties the failed template setup, transfer recovery, output checks, remaining search misses, family timings and 4K stalls to acceptance checks. No external artist feedback or engine results inferred.

**16.2** — Scoped feasibility notes for [math](materials/feasibility/MATH.md), [OpenPBR](materials/feasibility/OPENPBR.md), [vector inputs](materials/feasibility/VECTOR.md), [interchange](materials/feasibility/INTERCHANGE.md) and [brushes](materials/feasibility/BRUSHES.md). Each separates coverage, dependencies, redistribution review and evidence needed. No new runtime or reader added.

**16.3a** — [Release checklist](materials/RELEASE_CHECKLIST.md) links the five-pack rebuild and includes discovery, regression, native examples, pinned migration, telemetry-free search probes and later review gates. 16.3 is ongoing for future waves.

**14.4b** — New stacks expose Apply Preset in Output. Preflight identifies the affected material and distinguishes creating a map from enabling an existing one. delivery_publish.py checked both cases and an unaffected active stack. All ten installed delivery and panel checks passed. delivery_live.py -- templates checked empty state, custom routing, 1× and 1.25×, export and undo. See Stage5/Final/templates-empty.png.

**14.3a** — [Production measurements](materials/PRODUCTION_RESULTS.md) include all trials and limitations. After two interrupted starts, runtime_endurance.py completed 1,800.23 s continuously, 3,680 paint/undo cycles, 368 alternating project loads, 37 interrupted exports. All samples held 15 images, zero pending jobs and zero retained CPU preview bytes. Peak RSS 397.92 MiB, final five minutes within 32 KiB. Earlier RSS growth requires profiling. 2K slider p95 below 31 ms, 4K full refinement median 1.14 s. Physical presentation timing still open.

**14.5** — [Stage 5 quick start](materials/STAGE_5.md) covers the library, delivery, strokes, maps, graph references, migration and known limitations. production_examples.py copied all four themed projects, Pip and six integration examples one at a time into empty folders. All reopened offline using temporary factory resources in the installed build. Lit Gouache uses a bundled brush from Essentials. All themed active stacks produced finite, varied colors. Local documentation only.
