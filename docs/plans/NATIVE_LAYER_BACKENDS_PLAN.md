# Native texture painting, then sculpt layer hardening

Work on `gu`. Build and test in `~/Projects/build_gu`. This is the continuation of
[Painting](PAINTING_PLAN.md) and [Sculpting](SCULPTING_PLAN.md). Finish painting
through 19.4c before starting sculpting at 24.1. Each checkbox is one buildable,
tested commit. Prefix it with `Painting: <step>` or `Sculpting: <step>`, tick it in
that commit and record test results and outstanding limitations here. Split a large
step into lettered commits before starting it. Never push or promote automatically.

## New-project beta scope

Follow the [artist workflow plan](PAINTING_RESUME.md). Phase A includes
19.4a–b before the first usable build. Remove the old Gu painting backend
entirely. Defer unsupported features without fallbacks. Phase B must complete
all planned painting features, including every Phase A omission and all remaining
workflows in 17.3aw, 18.2 and 18.3. Verify the original Painting and Materials
plans against the native build before Phase C polish and optimization.
Legacy project conversion and backward compatibility are out of scope.
Native save, reopen and recovery checks remain required.

## The artist's acceptance test

Use A1–A5 for the beta. Two single-tile materials suffice for Phase A.
Phase B requires the full walkthrough below, including multi-tile painting.

Paint a character across materials and UV tiles. Put scratches on a separate layer,
drive roughness from them, erase part of a mask, hide the layer, save and quit.
Reopen on a machine without the asset library. Restore the scratches, paint again,
undo, redo, render and export. The editable sources, hidden work and rendered
result must agree with the saved revision. Repeat with sculpted facial details in
the same file. Recover the previous revision from its backup in another process.

## Part I — Replace the texture painting backend

The final implementation has one native C++ engine for stack storage, editing,
brush targeting, evaluation, scheduling, undo and persistence. A stack must work
on a material with no shader tree, including headless edits and exports. Keep
Blender's native projection, input, image and file services. Python can present
controls and run tests. It must leave the production evaluation and editing paths.

The renderer consumes finished channel outputs. A small optional shader adapter
can connect them to Principled or an artist's shader. Its size depends on exposed
outputs, independent of layer count. Removing it must never remove paint.
Material Designer graphs remain editable authoring inputs. Compile supported
operations into native evaluation instructions. Never read a generated shader
graph to reconstruct a live stack after migration.

### 14. Establish compatibility and performance baselines

- [x] 14.1 Trace 2D and projected strokes in `source/blender/editors/sculpt_paint/mesh/paint_image*.cc`. Inventory every dependency on active nodes, paint slots and generated links in `scripts/startup/bl_operators/`, starting with `paint_stack.py`, `material_channel_paint.py`, `material_strokes.py` and `material_eval.py`. Map each to a native replacement and a regression test.
- [x] 14.2 Freeze representative V1 and V2 projects, portable assets and mixed sculpt projects. Record independent source hashes, layer identities, masks, channel settings, evaluated maps, reference renders and artist-owned links. Include edited managed nodes, broken links, missing tiles and external files. Work only on copies.
- [x] 14.3a Replay the [material runtime matrix](materials/RUNTIME.md) and painting 13.4. Separate packing, compression, I/O, decoding, evaluation, upload and visible redraw. Record cold and warm medians, p95, peak RAM/VRAM, build and device. Fix acceptance tolerances per format before comparing implementations.

- [x] 14.3b Complete and inspect the uninterrupted 30-minute legacy baseline. Compare it with the replacement in 19.3.

14.1 — [Boundary map](materials/NATIVE_BOUNDARY.md). The Python inventory resolved
467 distinct module, line and key combinations to replacement areas and existing
tests. This is a static baseline. Runtime comparisons follow in 14.2 and 14.3.

### 15. Own the editable data and file format

- [x] 15.1 Define a versioned Material-owned DNA stack and typed RNA API. Give layers, groups, channels, masks, effects, references and targets stable identities. Validate ordering, ownership, cycles and dimensions. Cover creation, duplication, deletion, ID remapping, overrides, linking and append.
- [x] 15.2 Keep authored pixels in referenced Blender Image data with explicit tile, encoding, precision and alpha semantics. Pack new internal canvases by default. Track external dependencies and unsaved changes explicitly. Keep derived previews, worker state and GPU resources disposable. Verify a cache-free reopen.
- [x] 15.3a Stage all packed views and tiles before replacing a prior image revision. Test rollback and retry after a late missing tile.
- [x] 15.3b Implement native read/write and validation. Save one consistent committed revision across all channels. Flush pending edits before save and Save As. On failure retain dirty data and the last good file, report affected sources and offer a portable copy. Never replace a missing image with an empty saved canvas.
- [x] 15.3c Verify timed autosave and cold recovery for hidden native color, height and mask edits, including edits in the same event as a manual save.
- [x] 15.3d Verify pending worker cancellation and timed recovery on a combined project once native scheduling is available.
- [x] 15.4a Build a non-destructive V1/V2 importer with a dry-run report. Preserve stable references, hidden data, original packed bytes and user shader wiring. Isolate ambiguous or unsupported stacks for recovery, retain their legacy data and block destructive conversion. Test repeated migration, future versions and rollback using an untouched original.
- [x] 15.4b Preserve ordered group membership, visibility, opacity and isolation. Reject ambiguous group hierarchies.
- [x] 15.4c Prevent native and legacy setup from attaching competing stacks to the same material.
- [x] 15.4d Check the managed output chains and provide a detached copy with original artist inputs restored.
- [x] 15.4e Audit coverage, clipping, mask math and channel drivers before legacy conversion. Reject edited managed links without changing the source project.
- [x] 15.4f Remap layer and group opacity, color and compatible effect animation on a separate action. Verify interpolation and unchanged originals.
- [x] 15.4g Migrate animated scalar channels, linked pattern response and adjustment keys. Verify channel replication and interpolation.
- [x] 15.4h Audit procedural signal wiring, response parameters and channel constants before migration.
- [x] 15.4i Carry output templates and inclusion settings into converted copies. Preserve set locks and reject unresolved export overrides.
- [x] 15.4j Migrate packed baked channel patterns and their source settings, audit shader identity and compare linked channels.
- [x] 15.4k Preflight editable live channel groups and migrate procedural signals with packed UV, object, triplanar and local controls.
- [x] 15.4l Check authored canvas bindings and recompute linked effect and filter images during conversion preflight.
- [x] 15.4m Migrate live and baked whole-layer patterns, local controls and per-channel intensities with graph checks.
- [x] 15.4n Import packed pattern images, audit their shader sampling and invalidate original margins when source pixels change.
- [x] 15.4o Preserve independent V1 pigment, coverage and exact finished style images with optional native recalculation.
- [x] 15.4p Retain sculpt relief, tangents, cavity and wear with packed UDIM sources, signatures and full precision native export.
- [x] 15.4q Convert packed raster layers with independent channel weights and clipping, auditing shader links and requiring output parity.
- [x] 15.4r Convert optional material constants and packed images, including normals on legacy raster stamps, to native channel bindings.
- [x] 15.4s Translate legacy material stamp handles, pressure and settings to the native placement recipe, with validation before conversion.
- [x] 15.4t Retain editable Designer definitions and local settings when converting generated raster materials and fills.
- [x] 15.4u Migrate Designer mask graphs, controls and saved mask pixels independently of the layer graph.
- [x] 15.4v Convert top-level Designer filters and verify regeneration against edited lower layers after reload.
- [x] 15.4w Preserve optional Designer output bindings and require matching channel sets before migration.
- [x] 15.4x Migrate packed Designer input maps across sparse tiles and regenerate without legacy bakes.
- [x] 15.4y Preserve V1 lighting, edge, cavity, shadow tint and packed inputs during conversion.
- [x] 15.4z Migrate weathered steel groups with editable wear controls, independent scratch anchors and local overrides.
- [x] 15.4aa Verify and preserve sparse Designer bundle channels, including nested groups, before copying their editable definitions.
- [x] 15.4ab Convert packed independent optional canvases, retaining active targets and authored range.
- [x] 15.4ac Audit and migrate live optional scalar and color shader chains with their original inputs.
- [x] 15.4ad Convert live tangent, subsurface radius and Thin Wall outputs while preserving typed shader defaults.
- [x] 15.4ae Audit live Normal Map nodes, underlying geometry and bump links and migrate verified inputs.
- [x] 15.4af Migrate packed baked ambient occlusion as the base of optional AO outputs and preserve coverage across tiles.
- [x] 15.4ag Retarget animated optional channel amounts, scalar and tint values, painted ranges and emission strength by stable identity.
- [x] 15.4ah Support sparse tiled output textures with independent source resolution and reject incomplete or unexpected tiles before conversion.
- [x] 15.4ai Remap active and non-linear animation actions on isolated copies, retaining shared strip slots, timing and original paths.
- [x] 15.4aj Remap supported material driver destinations and self-references on conversion. Reject unsafe or unresolved dependencies.
- [x] 15.4ak Preserve emission color and energy as independent editable and animated fill controls.
- [x] 15.4al Preserve signed tangent and coat normal controls and normalize animated tangent directions after interpolation.
- [x] 15.4am Convert the five independent core smart group types while retaining edited layer settings and generator inputs.
15.4an retired by scope change. No further legacy project migration required.

### 16. Replace stroke routing and layer editing

- [x] 16.1 Resolve a native paint target from object, material, stack, layer, channel and UDIM. Route Image Editor and 3D strokes without active shader nodes. Keep ordinary Blender image painting working. Test shared materials, independent copies, seams and multi-material strokes.
- [x] 16.2a Port selection, paint and fill creation, masks, locks, clipping, groups, reorder and independent scalar canvas creation to native operators.
- [x] 16.2b Duplicate independent canvases and multi-tile sources without committing pending edits to the originals.
- [x] 16.2c Merge or flatten standard single-tile channels onto independent copies with round-trip comparison.
- [x] 16.2d Extend merge and flatten to sparse tiles with rollback on missing inputs.
- [x] 16.2e Evaluate, export, merge and flatten custom scalar and vector channels with preserved source comparisons.
- [x] 16.2f Finish calibrated scalar and pressure-sensitive erase. Compare with the preserved source revision.
- [x] 16.2g Inherit sparse UDIM layouts when adding paint layers, masks and scalar canvases. Test editing and recovery across every tile.
- [x] 16.3a Verify one native projected gesture across material and tile boundaries, undo after saving, redo and a fresh history after reload.
- [x] 16.3b Verify Escape cancels a pending fill in the Image Editor and 3D viewport. Check a subsequent completed fill and undo.
- [x] 16.3c Cancel real brush drags after pixels change in both editors. Verify exact source restoration, the next gesture, undo and redo with the same target.
- [x] 16.3d Reject incomplete projection gestures before painting if a participating native canvas is unavailable or resized. Preserve every other target and accept a repaired gesture.
- [x] 16.3e Verify calibrated color and scalar edits in one material-spanning stroke through tool changes, save, undo and cold replay. Check stable IDs and file switches during refinement.
- [x] 16.3f Commit multi-material recorded edits with their histories in a single undo transaction. Refuse all changes when a later target is invalid.
- [x] 16.4a Store immutable UV dab records on native canvases and rebuild from an independent packed base. Verify edit, toggle, undo, redo, cold reopen and rejection of changed pixels.
- [x] 16.4b Capture Image Editor brush drags as native UV dab records. Check cancellation, independent later brush changes, replay and ordinary painting when disarmed.
- [x] 16.4c Use Blender projection to record visible surface coverage, including selection, seam bleed and depth tests. Replay independently of later view, brush and object changes.
- [x] 16.4d Migrate eligible legacy Draw and erase records on independent originals, including UV and projected histories. Verify byte-exact native replay before returning a converted copy.
- [x] 16.4e Restore the recorded Image Editor canvas after undo and redo without changing unrelated or pinned editors.
- [x] 16.4f Record straight lines in Image Editor and projected paint with brush-independent replay and cancellation.
- [x] 16.4g Record image mask tips and anchored stamps on projected surfaces with frozen coverage.
- [x] 16.4h Share stamp sampling with Image Editor recording and verify coverage across tile boundaries.
- [x] 16.4i Record fixed-offset Image Editor clone colors from an immutable source snapshot with independent replay.
- [x] 16.4j Commit Paint Curve paths in both texture editors using resolved native dabs and verify independent replay and undo.
- [x] 16.4k Capture View Plane color textures and alpha in UV and projected recordings with independent replay after removing the brush texture.
- [x] 16.4l Record projected clone colors from a fixed cursor source, with undo and independent replay.
- [x] 16.4m Cancel modal recording when brush, texture, clone source or target changes between press and release.
- [x] 16.4n Support source-image cloning on a separate UV layer with native projection, undo and brush-independent replay.
- [x] 16.4o Resolve face, connected element, UV island and material fills into native recorded transactions across texture sets.
- [x] 16.4p Match visible texels by packed material and object IDs during native region fills.
- [x] 16.4q Compress native fill histories by row and verify full 2K Replace, mixed-format replay and malformed input.
- [x] 16.4r Resolve world-space ribbons and stitches against visible triangles and record native coverage in both editors.
- [x] 16.4s Keep surface handles and settings editable across save and deformation without dropping later recordings.
- [x] 16.4t Record native rain, drip, crack and impact paths with deterministic re-editing and connected-surface bounds.
- [x] 16.4u Bound path coverage queries spatially and compare dense stroke timings and exact outputs.
- [x] 16.4v Project editable physical decals into native color history with depth, facing, curvature wrap and independent replay.
- [x] 16.4w Project camera images and luminance stencils with native visibility checks, saved view parameters and source-independent replay.
- [x] 16.4x Create pressure-sensitive native material stamp layers with coordinated color, roughness, metallic, signed height and tangent-space normals.
- [x] 16.4y Freeze an aligned surface clone across material channels and mirrored UV islands.
- [x] 16.4z Reopen saved material stamp and aligned clone handles on a new layer, preserving subsequent edits on the original.
- [x] 16.4aa Move clone, textured stamps, paths and other surface tools onto native transactions. Exercise restrictions, replay and brush independence.

### 17. Deliver one native evaluator

- [x] 17.1 Implement deterministic tiled CPU evaluation with a full-frame reference path. Preserve straight sRGB source bytes, premultiplied scene-linear color during blending, linear data channels, HDR, signed values and normal conventions. Compare isolated operations and whole stacks with frozen fixtures.
- [x] 17.2a Evaluate nested and isolated groups, masks, clipping and blends in stack order. Test group boundaries and disabled masks.
- [x] 17.2b Port linked periodic UV patterns, layer adjustments and direct coverage anchors with edge sampling across blocks.
- [x] 17.2c Compile ordered, chained coverage and channel anchors, including clipped sources, edge bands and mixed operations.
- [x] 17.2d Evaluate ordered mask folders with independent child filters, anchors and blend controls, including migration and reload.
- [x] 17.2e Support transformed bilinear UV image fills on masks and channel values, with repeat, mirror and clamp addressing.
- [x] 17.2f Finish channel effects, transformed sampling footprints and invalidation for global operations.
- [x] 17.3a Port uniform fills, levels, color, blur and sharpen on ordered masks and channel values. Compare edge clamping and wrapping against the original evaluator.
- [x] 17.3b Read painted and frozen mask sources as independent native canvases. Test raw alpha, threshold, edge, blend and cache invalidation through migration and reopen.
- [x] 17.3c Migrate packed scalar mesh maps as native mask inputs. Include threshold, valid-UV alpha, inversion, edge and sparse tiles. Refuse stale inputs.
- [x] 17.3d Preserve seeded mask breakup across anchors, frozen sources and mesh maps. Match the legacy two-band signal for arbitrary seeds and sparse UDIM coordinates.
- [x] 17.3e Evaluate edge, wear, recess, dirt, thickness and material ID masks from packed bakes. Preserve editable levels, valid UVs and noise. Reject unavailable object-dependent sources.
- [x] 17.3f Evaluate editable object-space slope and directional masks from normal maps.
- [x] 17.3g Evaluate eight editable UV detail masks with explicit size binding and compare to legacy UDIMs.
- [x] 17.3h Combine mesh maps and UV generators for chips, exposure, oxidation, seam wear, highlights and curvature breakup.
- [x] 17.3i Evaluate dust, snow, mud, moss and elevation with packed position, normal and optional occlusion maps.
- [x] 17.3j Evaluate local directional streaks and runoff from packed mesh maps.
- [x] 17.3k Preserve editable response curve points and handles on mask and channel filters without a shader tree.
- [x] 17.3l Bind editable world-space mask directions to an explicit object transform and test inverse-transpose normals, elevation and runoff.
- [x] 17.3m Evaluate baked surface channel signals in the native engine, sharing packed inputs across linked ranges and masks.
- [x] 17.3n Evaluate live procedural noise, cellular and grain channel patterns with editable seed and size, checking against Cycles.
- [x] 17.3o Use the shared native surface pattern kernels for all procedural channel families including pores, fur and scale rotation.
- [x] 17.3p Evaluate bound UV, object and triplanar patterns with packed flow, scale and density controls.
- [x] 17.3q Evaluate layer patterns with a local control mask, independent channel responses and raw clipping coverage.
- [x] 17.3r Sample packed grayscale image patterns with repeat addressing, linear interpolation and object or triplanar projections.
- [x] 17.3s Evaluate editable stylization layers with tone simplification, detail protection, palette and weave in the native composite.
- [x] 17.3t Add deterministic brush marks aligned to the local structure tensor and seeded surface grain.
- [x] 17.3u Evaluate rasterized layers with a shared editable coverage plane, independent straight channels and a separate clipping signal.
- [x] 17.3v Reorient height detail onto authored tangent normals for both exported normal conventions.
- [x] 17.3w Composite optional material outputs from shared layer coverage with typed defaults, constant values and independent sampled images.
- [x] 17.3x Compile Material Designer coordinates, scalar and vector math, constants and comparisons into a bounded native pixel program.
- [x] 17.3y Evaluate the Designer noise family in the native program with periodic sampling, seed inheritance and multi-output cells.
- [x] 17.3z Fuse levels, threshold and range selection, editable curves, gradients, palette selection and color adjustments into native Designer programs.
- [x] 17.3aa Compile source images and mesh maps into native Designer fields, including seam wrapping, integer ID lookup and sculpt mask selection.
- [x] 17.3ab Bind packed mesh and sculpt bake tiles to native Designer graph inputs with stale map refusal.
- [x] 17.3ac Apply packed curvature and light maps in native full and quarter-size styles with editable relief and shadow tint.
- [x] 17.3ad Run supported Designer preview and mixed-graph operations through native instructions with typed scalar and vector inputs, timed cache hits and cancellation.
- [x] 17.3ae Composite Designer RGBA, opacity, masks and blend modes through the native field program.
- [x] 17.3af Compile Designer material bundles, overrides, height crossfades, weather and ORM packing to native instructions.
- [x] 17.3ag Evaluate independent optional output canvases with their own alpha, clipping, channel range and emission energy.
- [x] 17.3ah Evaluate Designer affine, mirror, crop, repeat and polar transforms in parallel on native fields.
- [x] 17.3ai Share normal reorientation with Designer and port height derivatives, edge, relief, curvature and horizon AO.
- [x] 17.3aj Port separable blur, sharpen, high pass, cavity, directional and slope blur to bounded native stages.
- [x] 17.3ak Move height, vector and directional warp, UV displacement and swirl to native scalar and RGBA stages.
- [x] 17.3al Port signed distance, dilation, erosion, outline and bevel with wrapping and bounded scratch space.
- [x] 17.3am Label connected components and flood fill with exact 32-bit region identities across seams.
- [x] 17.3an Compute island centroids, bounds, gradients, random fields and average or generated colors with full integer labels.
- [x] 17.3ao Move histogram reduction, visualization, normalization and equalization to a budgeted native graph stage.
- [x] 17.3ap Compile five analytic shapes and signed distance combinations with periodic copies and feathered masks.
- [x] 17.3aq Evaluate bricks, tile generator and sampler, weave and splatter with stable priorities and periodic copies in C++.
- [x] 17.3ar Compile the 58 periodic motif profiles, warp controls, stagger and directions into native fields.
- [x] 17.3as Execute Designer tone, detail, palette, grain, fibers, lighting and bristles in C++ with deterministic source seeds.
- [x] 17.3at Route cancellable evaluation through native Designer kernels and isolate the test reference.
- [x] 17.3au Resolve Oil preset drift against the existing integration tolerance for native bristle marks.
- [x] 17.3av Rebind surface pattern object coordinates and triplanar normals from evaluated geometry on all paint tiles. Preserve saved sources on failure.
- [ ] 17.3aw Port remaining procedural sources, generators, filters and stylization in independently tested families. Share kernels across Designer, viewport, baking and export. Verify object-dependent mapping, live surface patterns and sculpt-driven masks. Preserve procedural editability.
- [x] 17.4a Replace whole-image polling on native diagnostic previews with source revisions and dirty rectangles. Invalidate on external edits, image reload, undo and dependency changes. Compare randomized incremental edits against full recomputation after every operation, including cache eviction and disabled caching.
- [x] 17.4b Refresh live shader images incrementally on stroke completion, layer changes, undo, redo and file writes. Check multiple tiles, replay and edited outputs.
- [x] 17.4c Use a derivative halo for tangent normals and invalidate only affected wrapped regions. Check incremental normals, brush boundaries and undo against full results.
- [x] 17.4d Limit brush and undo refresh to materials referencing touched images. Check shared sources and unrelated edits.
- [x] 17.4e Refresh live outputs while dragging in both paint editors and restore previews on Escape. Verify committed and undone pixels.
- [x] 17.4f Propagate texture edits through transformed bilinear UV fills with filter halos and address modes.
- [x] 17.4g Carry dirty regions through transformed pattern dependencies, render scheduling and export caches.
- [x] 17.5a Schedule immutable jobs with bounded memory. Prioritize visible brush tiles, cancel superseded work and reject stale results after file switches. Publish Blender data changes on the main thread. Test low-memory behavior, cancellation and repeated opening of different files.
- [x] 17.5b Connect job publication to visible production outputs. Measure end-to-end memory, including decoded image buffers and all active channels.
- [x] 17.6a Measure a bounded GPU compositor on dense sRGB layers and verify full-frame CPU parity with explicit CPU-only fallback.
- [x] 17.6b Reuse bounded dense color source batches between evaluations in the same GPU context. Check exact invalidation and context teardown.
- [x] 17.6c Detect missing GPU readback and sampled mismatches, discard cached batches and verify CPU recovery and retry.
- [x] 17.6d Verify resident batch reuse, failed transfer fallback, complete context teardown and cold stroke recovery without the GPU.
- [ ] 17.6e Verify actual device loss during execution on an isolated test device. Keep committed source data recoverable without the GPU.

### 18. Connect the renderer and existing workflows

- [x] 18.1a Publish packed single-tile color, roughness and metallic outputs with a reversible Principled connection. Verify constant node count, Cycles and EEVEE.
- [x] 18.1b Share sparse output generation with flatten. Verify UDIM publication, missing-tile rollback and cold reload.
- [x] 18.1c Connect enabled signed height to a reversible Bump input. Keep live scheduling, coverage and existing normals consistent across file reloads.
- [x] 18.1d Protect shader keyframes, NLA and drivers during publish and disconnect while keeping upstream animation working.
- [x] 18.1e Restore edited shader defaults on disconnect and refuse conflicting edits before changing any output.
- [x] 18.1f Address animated native entries by escaped stable identity and verify independent keys across reorder and reload.
- [x] 18.1g Synchronize live output textures on animated frame changes and verify keyframed background renders and cold reload.
- [x] 18.1h Publish versioned output textures with correct UV, UDIM, mip and object-instance behavior. Provide a reversible shader connection that preserves existing inputs. Verify Cycles and EEVEE, final render resolution, animation and background renders without a viewport.
- [x] 18.2a Export standard and sparse tiled EXR maps from native data to a new directory without a shader.
- [x] 18.2b Collect native stacks into portable projects with hidden edits, offline texture recovery and matching native EXR export.
- [x] 18.2c Evaluate paint-only export templates and pack RGBA in native code for versioned deliveries across materials and sparse tiles.
- [x] 18.2d Bake the current native revision in an isolated Cycles scene and route the resulting pixels through native template packing.
- [x] 18.2e Support Material Channels delivery over original constant Principled inputs with and without the native adapter.
- [x] 18.2f Implement native template image overrides, preserve independent overrides during migration and verify sampling and missing tiles.
- [x] 18.2g Save standalone material assets from independent native snapshots, including dirty hidden canvases and editable recorded history.
- [x] 18.2h Apply versioned native asset settings with three-way local overrides, offline reset, disconnect and structural conflict checks.
- [x] 18.2i Audit transitive standalone asset dependencies including custom properties and animation references.
- [x] 18.2j Feed native color below a Designer filter to its graph, preserving upper layers and avoiding recursive filtering on refresh.
- [x] 18.2k Install and regenerate Designer material and fill graphs on native layers, keeping local controls, editable coverage, history and masks independent.
- [x] 18.2l Apply and refresh Designer masks on native paint layers without touching coverage, brush histories or unrelated effects.
- [x] 18.2m Install and refresh optional Designer material planes in one native transaction and preserve local coverage.
- [x] 18.2n Isolate published images in material snapshots and standalone libraries, including pending live edits.
- [x] 18.2o Route shelf base fills and Designer assets into native stacks and keep cancelled browser trials isolated.
- [x] 18.2p Build weathered steel and wear mask recipes on native layers with independently editable masks, scratches and a roughness anchor.
- [x] 18.2q Track Designer preview input edits per image tile and sample native mesh maps and filter sources in the workspace.
- [x] 18.2r Publish optional scalar and color outputs with per-layer Principled socket routing and reversible artist inputs.
- [x] 18.2s Publish and disconnect vector and Boolean shader channels with typed defaults.
- [x] 18.2t Compose authored tangent and coat normals through Normal Map adapters while preserving height and artist links.
- [x] 18.2u Apply the six core shelf filters to native stacks as editable Designer stages. Preserve source coverage, presets and seeds.
- [x] 18.2v Insert all 16 core pattern presets as native editable color layers using UV or bound object coordinates.
- [x] 18.2w Load shelf map sets into independent native Designer layers with editable metallic and signed height. Regenerate after disconnecting the source library.
- [x] 18.2x Route the six stock generator and six mask shelf presets through native effects with preflighted mesh maps and world transforms.
- [x] 18.2y Install the remaining five core smart materials as editable native groups and compare each of their four channels.
- [ ] 18.2z Compile detached custom recipe data through the isolated import reader without creating a legacy shader or touching the destination.
- [ ] 18.2aa Route previews, inspection, baking, export, portable assets, library updates and delivery through the native engine. Exercise the [Materials workflows](MATERIALS_PLAN.md), including smart material overrides and disconnected library sources. Compare outputs to the same committed revision.
- [x] 18.3a Expose native setup and core commands in an opt-in experimental Material panel with explicit shader publication.
- [x] 18.3b Document experimental access, safe test projects, migration and recovery limits.
- [x] 18.3c Expose native filter and anchor creation, editing and removal in Material Painting. Preserve the active paint target and test refusal on invalid edits.
- [x] 18.3d Create procedural masks from native layer commands and Material Properties.
- [x] 18.3e Create mask folders and move masks into and out of them with native commands and panel controls.
- [x] 18.3f Create and edit native response curves in Material Properties with point insertion and removal.
- [x] 18.3g Expose full-resolution native EXR export and tile inspection in Material Properties with explicit output names.
- [x] 18.3h Expose native channel pattern parameters, response controls and imported signal selection in Material Properties.
- [x] 18.3i Create and link channel patterns with native commands, preserving brush selection, locks and undo.
- [x] 18.3j Create procedural layer patterns from the native layer menu and expose independent channel controls.
- [x] 18.3k Expose native style creation, tone, marks, palette and quarter-resolution preview controls.
- [x] 18.3l Bind and replace packed mesh maps through native paint commands and expose native shading controls.
- [x] 18.3m Edit grouped steel recipe controls independently and preserve local mask and channel overrides.
- [x] 18.3n Add native optional channels to paint and fill layers with shader routing, amount, range and canvas selection.
- [x] 18.3o Expose UV, object and triplanar binding commands on native surface patterns.
- [x] 18.3beta Default to native painting in new single-tile material and texture set setup without Developer Extras. Follow the active native canvas in the workspace.
- [x] 18.3p1 A1. Create a canvas, enter paint mode, connect standard preview and synchronize the split workspace.
- [x] 18.3p2 A2. Add native rename, safe removal and group editing, and expose the active target in both editors.
- [x] 18.3p3 A3. Complete native channel, stock material, inspection and export controls.
- [x] 18.3p4 Start painting in the current workspace, restore the standard editor headers and rebuild the Properties panel around one layer list.
- [x] 18.3p5a Define move and nesting rules for layers and groups in the native stack, with saved collapse state and a MOVE command.
- [x] 18.3p5b Replace the layer list with a tree: drag to reorder and nest, collapsible groups, unchanged row controls and arrows.
- [ ] 18.3p Route supported UI and scripting actions to native commands. Remove unsupported actions and shortcuts. Replace tests that inspect generated per-layer nodes with observable output checks.
- [x] 18.4 Prove independence by deleting the adapter in a disposable project, then editing, undoing, saving, reopening and exporting. Reconnect and verify renders. Assert constant shader node count as layers grow with a fixed set of outputs.

### 19. Qualify and complete the replacement

- [x] 19.1a Reject ambiguous channel, canvas, mask and adjustment ownership and invalid dimensions before editing or evaluating.
- [x] 19.1b Preserve packed UDIM data when an added tile is missing or disk contains only a subset.
- [x] 19.1c Force short writes during compressed and uncompressed overwrites. Verify exact source and backup recovery in separate processes after a failed and an interrupted save.
- [x] 19.1d Protect render list publication during concurrent shader previews and GPU cleanup. Stress native material UI in fresh foreground processes.
- [x] 19.1e Preserve existing recovery files across retries, including a temporary path that aliases the last good revision. Exercise failed backup rotation in fresh processes.
- [x] 19.1f Keep the project path valid during final replacement where atomic exchange is supported. Exercise history rotation, refusal and rollback on Linux.
- [x] 19.1g Add a read-only check for the stored paint sources, including hidden layers. Verify missing external files, corrupted packed tiles and intact sibling recovery.
- [x] 19.1h Separate the intentional image decoder failure from ordinary source round trips in CTest. Retain strict error handling on the valid cases.
- [x] 19.1i Interrupt a save during CPU preparation before file creation and test a read-only project directory. Verify both disk revisions in clean processes.
- [x] 19.1j Run one cold-process recovery scenario combining a projected gesture across materials and UDIMs, mask erasing, hidden sources, undo, redo, live outputs, rendering, EXR export and the previous backup.
- [x] 19.1k Verify Save Copy isolation and repeated switching among revisions with identical paint identities.
- [x] 19.1l Verify making a linked material and its native canvases local, editing one and reopening independently of the library.
- [x] 19.1m Replay seeded paths, row fills and linked procedural edits across standalone asset moves, offline revisions, malformed inputs and independent backups.
- [x] 19.1n Refuse regeneration when locally overridden Designer controls disappear, preserving the saved source and override values for recovery.
- [x] 19.1o Repeat recovery across two materials on a sculpted character head with an editable facial detail layer and disconnected sources.
- [x] 19.1p Cold-check all optional painted channels, hidden work and packed shader images in the project and its backup. Register cold Designer recovery.
- [x] 19.1q Isolate live shader images and recorded bases when merging and flattening to a new material. Verify edits and reload independently.
- [x] 19.1r Preserve optional live shader coverage independently of export defaults in merged and flattened copies.
- [x] 19.1s Prevent merge and flatten from retaining animated paths that reveal hidden layers or reference removed data. Keep unrelated animation usable.
- [x] 19.1t1 A5. Verify the installed native-only walkthrough, save, reopen, continued editing and failed writes.
- [ ] 19.1t Complete the remaining recovery matrix below. Add automatic regression coverage for every failure. Require exact authored data and metadata round trips and no unexplained visual differences.
- [x] 19.2a Profile dense native sRGB evaluation, remove repeated per-component color conversions and compare output and timing.
- [x] 19.2b Benchmark projected 128 px strokes and incremental native channel refresh for 1, 8, 20 and 50 layers at 2K and 4K plus sparse 8K UDIMs. Verify outputs and separate brush, undo, preview and full evaluation.
- [x] 19.2c Measure simulated foreground brush events through viewport redraw during live painting at 2K and 4K. Verify all connected outputs.
- [x] 19.2d Measure Vulkan storage buffer readback and improve transfer latency without changing paint results.
- [x] 19.2e Measure quarter-size native stylization from a 2K project including composite and preview image allocation.
- [x] 19.2f Measure a complete native Designer field chain at 2K against the previous CPU evaluator and compare pixels.
- [x] 19.2g Reduce repeated lattice work in the Designer benchmark. Verify exact pixel parity and measure preview and full-size timings.
- [x] 19.2h Repeat the six synthetic live painting benchmarks on the expanded native engine. Distinguish event callbacks from presented frames.
- [ ] 19.2i Meet 60 FPS single-channel 2K, 30 FPS single-channel 4K and four-channel 2K with a 128 px brush. Require preview under 100 ms and quarter-size 2K styling under one second. Report physical input and visible redraw separately from synthetic timings.
- [x] 19.3a Verify a continuous 30-minute edit and reload session with bounded memory for native projection, evaluation, undo, redo and reload.
- [x] 19.3b Compare sparse edits and dense rewrites across save and reopen, reusing clean packed tiles.
- [x] 19.3c Compare ordinary painting and I/O to 14.3. Run adjacent sculpt, vertex, weight and Grease Pencil tests.
- [x] 19.3d Repeat each ordinary painting control in fresh processes. Report and flag individual run medians over the 5% regression limit.
- [x] 19.3e Resolve the remaining variation at 2K and verify ordinary painting consistently stays within 5% of baseline.
- [x] 19.4a Phase A. Remove legacy setup, operators, menus, shortcuts and fallback routes. Verify supported actions use native commands and excluded features are absent.
- [x] 19.4b Phase A. Delete the old Gu painting backend, generated per-layer shader construction, Python compositing and duplicate runtime state. Verify clean startup, ordinary Blender painting and the native artist walkthrough including save and reopen.
- [ ] 19.4c Phase C. Repeat the full applicable suite on the native-only build. Document backups, native recovery and release measurements.

18.3beta — Local Gu background tests native_default.py and delivery_sets.py passed. Verified default setup with Developer Extras off, with and without shader nodes, native canvas lookup, independent resolutions, existing stack preservation and explicit legacy projection. No foreground or full-suite rerun. Multi-tile setup still uses the labeled legacy command.

14.2 — Created and cold-verified `work/native14/corpus2` on Gu Release with `materials/backend_corpus.py -- --save DIR` and `-- --verify DIR`. Keep this local corpus immutable. The generator is committed. Source hashes, layer state, V1 portable asset, masks, artist link, CPU maps and Cycles comparison passed. The broken link and missing UDIM produced the expected diagnostics. The mixed fixture checks sculpt stack presence. Full sculpt contributions are covered separately in Part II.

14.3a — [Runtime and I/O results](materials/NATIVE_BASELINE.md). All interactive, dense block, 4K, sparse 8K, transfer, I/O and 13.4 runs passed. GPU memory is sampled device-wide, and draw timing uses synthetic input. Physical presentation and isolated GPU peaks remain unverified.

15.1 — `materials/native_storage.py` passed on the rebuilt Gu binary. Tested typed native entries on a material with an empty shader tree, rejected missing or cyclic parents, stable identities, wrong dimensions, user counts, deletion, copy, remap, save, reopen, append, link and override. Linked and overridden stacks are read-only for structural operations. No default change.

15.3a — Reproduced false success and lost dirty state with an absent third UDIM in the old binary. `materials/pack_failure.py` now passes rejection, original bytes and dirty flag preservation, retry, cold reopen and an edit with another tile unloaded. The change covers in-memory encoding, including autosave, independently of the native schema.

15.2 — `materials/native_sources.py` passed with a cleared shader tree. Native targets use Image tile, color, precision, alpha, path and dirty metadata. Generated sources pack on attachment. A 32-bit signed data canvas and straight byte canvas survived exact pixel comparison alongside an external PNG.

15.3b — Native file writes now stage dirty sources until replacement succeeds. `native_save.py` blocked temp-file creation and checked retry, Save Copy, .blend1 and recovery of a dirty external image from the copy with its PNG removed. `legacy_save_failure.py` verified two dirty canvases and a missing tile in V1 and V2. Cold corpus checks passed. Clean external dependencies still require explicit packing for portability.

15.4a — The isolated tools/painting/native_import.py reader passed native_import_test.py against the frozen corpus and a fresh V1 stack. Verified isolated repeated copies, unchanged original, stable IDs, packed imagery, artist IOR link and reopen. Edited mapping, broken coverage, missing tiles and unknown versions refused. Limited to basic packed raster stacks. Managed nodes remain on the copy pending output integration.

16.1 — Native stacks resolve through a transient projection slot on the active UV map. multi_test.py passed independent materials, one shared material across two UDIM tiles, and ordinary legacy painting with erase, exact undo and redo. native_target.py passed Image Editor pin, lock and stroke checks. Explicit copies through conversion have separate canvases. Standard Material.copy shares Image IDs. Custom mapping and tablet input remain outside this check.

17.1 — native_eval.py passed HDR and signed float pixels, missing input refusal, OpenGL and DirectX normals including block borders, and frozen color, roughness, metallic and height maps after clearing all nodes. Full frames matched blocks of 1, 7 and 16 exactly. The synchronous diagnostic output is disposable and limited to 8192 square. Both modes use the same pixel math, cross-checked against the independent frozen evaluator.

16.2a — native_layer.py passed creation, selection, clipping, masking, signed height and custom canvas creation, reorder and rejected duplicate or locked edits without allocations left behind. Commands are internal, with stack initialization still explicit. Duplicate, merge, flatten, tablet calibration and full multichannel editing remain open.

17.2a — native_groups.py and native_eval.py passed nested pass-through opacity, isolated group boundaries, inverted and disabled masks, all six blends, clipping and frozen map parity. The compiler rejects references and effects pending their implementation. Group recursion is limited to 32 levels.

15.3c — Reproduced skipped autosave after an immediate post-save edit, then detected a second alpha multiplication on 12,288 float components during recovery. Check dirty images even with the file-saved flag and tag generated float EXRs as premultiplied. native_autosave.py -- DIR --immediate fired after 60.15 s using isolated TMPDIR and config. A fresh process with -- DIR --verify confirmed exact hidden color, float height and mask pixels and an unchanged manual file. native_sources.py also passed default float round trips.

16.3a — Extended multi_test.py --native and --udim. Both exact projected image comparisons passed through save, undo, redo, reload and empty reopened undo history. This verifies the existing image undo path. Combined metadata, multichannel failure and cancellation remain open.

16.2b — native_duplicate.py passed duplicate of a dirty 1001/1003 packed canvas plus mask, exact copy after independent edits and cold reload, preserved source dirty state and previous packed bytes, and rollback with a late missing tile. External and multiview sources require preparation before duplication.

15.4b — Imported ordered folder chains with stable group IDs. native_import_test.py compared all four grouped outputs against legacy maps at 35% folder opacity with isolation off and on. Cyclic membership refused. Empty, discontiguous, nested isolated and recipe folders remain in recovery until supported. Cleared legacy lock flags only on copied images so the native lock can be released.

14.3b — Legacy runtime_endurance.py passed 1,801.89 seconds with 3,610 projected paint/undo cycles, 361 project reloads and repeated injected export failures. All checkpoints had 15 images, zero pending jobs and zero cache bytes. RSS began at 358,148 KiB and peaked at 403,448 KiB. The last 60 checkpoints ranged from 402,712 to 403,448 KiB. This is the pre-change binary 90310ea9631b only.

19.2a — The sRGB lookup table reduced the eight-layer 2K full-frame median from 346.1 to 99.3 ms. All byte codes and frozen channels passed. See [CPU timings and limits](materials/NATIVE_BASELINE.md). No brush FPS claim.

16.2c — native_flatten.py compared every standard channel on merged and flattened material copies before and after reload, including partial coverage and signed height. Source edits stayed dirty, merged originals had independent images and flattened copies retained only one layer. The copies are unassigned and have fake users. Renderer publication is separate.

16.3b — Foreground native_cancel.py reproduced Escape writing a deferred fill after undo restoration in both editors. Before the fix 27,620 components changed in 3D and all 65,536 changed in 2D. Suppress the final fill on cancel. Both modes passed exact cancellation, a completed fill and undo via simulated events in separate factory windows.

17.4a — The opt-in native preview reads ImBuf change histories and compares ordered settings. native_incremental.py matched full evaluation after randomized pixels, reorder, opacity, visibility, projected strokes, undo, redo, eviction, reopen and packed reload. The unchanged request processed zero blocks. All 15 stroke, undo and redo requests processed 4 of 16 blocks. A reload without an external path retained the packed source. Normals conservatively refresh in full. Existing authored images and edited previews refused.

15.4c — Both entry points now reject a competing stack. native_import_test.py reproduced protected legacy setup, copied data, checked the reverse operator poll, then reloaded the converted result. Conversion clears only the unassigned duplicate before initializing it.

17.5a — Foreground native_jobs.py passed low-budget refusal, cancellation, supersession, stale pixel and metadata rejection, exact comparison to synchronous output, save during work, and two file switches. One WM job at a time processes 128 px blocks nearest the requested point first. Its pixel budget covers owned copies and result buffers. Snapshot acquisition and publication run on the main thread. The diagnostic scheduler currently handles standard source channels only.

17.2b — native_patterns.py matched the independent reference for stripes, dots, weave and checker with linked roughness and height, opacity, inversion, masks, exposure, saturation and roughness offset. native_anchor.py passed three threshold, edge and inversion configurations, including a band crossing 127 px blocks and rejected order changes. Direct coverage anchors currently support a single earlier ungrouped, unclipped source without chained effects or noise.

18.1a — native_publish.py -- --eevee passed Cycles and EEVEE renders with the paint snapshot and restored artist socket. Six nodes served three outputs as the stack grew from one to nine layers. Repeated publication reused the connections. A deleted texture node blocked destructive repair while source evaluation still worked. Requires one Principled shader and explicit refresh. No automatic render-time or multi-tile publication yet.

18.3a — Foreground native_ui.py passed start on an empty shader tree, actual panel controls for paint, masks, fills and groups, and targeting by layer. New setup is gated by Developer Extras on an editable UV mesh with one tile. Existing native materials display their controls. Publication is explicitly labeled as a snapshot. Production defaults stay unchanged.

18.2a — native_export.py passed exact full-precision EXR readback for color, height, roughness, metallic and tangent normals from unconnected stacks. Sparse tiles 1001 and 1011, refusal to overwrite, and cleanup after missing tile 1012 passed. The internal native_export operator requires a new absolute directory. Output channels carry premultiplied contributions and coverage. Other presets and asset delivery remain open.

18.4 — native_independent.py deleted all six adapter nodes, painted a projected stroke, checked exact undo and redo, saved and reopened, re-evaluated and read every exported EXR before reconnection. Cycles output changed on disconnect and matched after reconnection. native_publish.py confirmed constant node count. Valid for the currently supported channel subset.

16.2d — native_flatten.py passed merge and flatten with separate 1001 and 1011 float planes across all four channels before and after reload. A missing 1012 input left no material or image behind. Multi-view images and custom channels still refuse conversion.

19.1a — native_storage.py rejected duplicate inputs without changing selection or user counts. The reader now enforces the same maximum resolution as stack creation. Native layer, duplicate, anchor and pattern regressions also passed.

15.3d — Reproduced skipped autosave after returning to Object Mode with a completed sculpt undo step. Allow completed, applied sculpt steps and set the saved flag before save-post handlers, so subsequent edits survive notifier dispatch. native_autosave.py --immediate recovered at 60.20 s in an isolated window. A separate process verified both revisions, hidden bytes, float pixels, mask, sculpt layer properties and absence of canceled output. Failed save, Save Copy and legacy pack failures also passed.

19.1b — Reproduced reading absent 1012 clearing both 1001 and 1011 packed files. Look up packed tiles individually and preserve packed siblings when reload finds only part of the set. native_export.py checked exact packed bytes and all EXR outputs after reloading with only 1001 on disk. Missing tile publication, duplicate and failed save tests passed.

18.1b — The adapter and merge/flatten now share a single native bake implementation. native_publish.py passed all three outputs on tiles 1001 and 1011 after reload and preserved the old connection on failed publication. Single-tile Cycles and EEVEE renders passed. Live refresh, animated bindings and per-instance mapping remain open.

19.3b — native_io.py measured six alternating 128 px patch and dense saves of two noisy 2048² tiles with decoding and exact checksums after every reopen. Excluding the first sample, median patch save fell from 1155.7 to 583.5 ms, dense from 1179.3 to 1149.5 ms, patch open from 11.8 to 11.5 ms and patch decode plus checksum from 134.0 to 132.9 ms. These are local temporary files, uncompressed. The changed tile is still encoded in full. Failed saves, duplication, merge, publish and export tests passed.

15.4d — native_import.convert_copy now detaches the four verified legacy output chains on the new material by default, preserving the original shader inputs. detach=False retains the graph for comparison only. Frozen V1/V2, groups, patterns, direct anchors, artist RGB and IOR connections, adapter attach/disconnect and four map comparisons passed. Muted, rewired and externally consumed outputs refused before allocation. Internal operation links still need a full audit.

18.3b — Added [experimental workflow and recovery notes](materials/NATIVE_PREVIEW.md). Verified native_ui.py in a factory window, native_independent.py and native_export.py in background, detached migration against the frozen fixtures and all 91 painting and adjacent CTest cases. Publication remains manual and native setup remains opt-in.

19.3a — native_endurance.py passed 1803.07 seconds on Gu 8f650acf8940, with 3720 projected edits, roughness checks and undos, plus 372 redos and 372 reloads alternating between two files. All 372 checkpoints held five images. RSS went from 334776 to a peak of 339184 KiB and stayed within 164 KiB over the final 60 checkpoints. This checks 256 px scripted work with pauses, not high-resolution throughput. Later UDIM and recovery fixes were verified separately on the newer build.

19.3c — [Full comparison](materials/NATIVE_BASELINE.md). The 2K single-channel median across all 15 warm strokes was 4.3% above baseline. Two individual run medians exceeded 5%. The other two cases stayed within 5%. Packed I/O checksums and all 91 regression tests passed.

16.2e — Native channel enumeration now covers user scalars, emission/tints and vector data. native_custom.py passed analytic checks, EXR readback, both copy modes and reload, and refused path-like output names before writing. Native export, evaluation, layer and sparse flatten tests passed. Derived normal names are reserved.

16.2f — Calibrated scalar brush samples per target in projection and the Image Editor. New signed float height canvases carry associated values through coverage and erase. native_scalar.py painted red 0.2 as −0.6 height and 0.2 roughness, compared 0.2 and 0.9 simulated pressure, restored the pre-erase revision exactly and verified redo after reload. Deposition, targeting, multi-material, export, flatten and incremental checks passed. Physical pen pressure remains unmeasured.

17.4b — Live is an optional incremental shader connection. native_live.py passed projection, undo, redo, hidden layer changes, edited-output protection, shader deletion, packed reload and sparse tile edits. Both Cycles and EEVEE renders changed with visibility. The panel, diagnostic previews and independent stack tests passed. Direct pixel scripts still need a refresh or file write. Automatic updates pause on shared outputs.

17.6a — native_gpu passed in background and on an RTX 4070 under Vulkan and OpenGL.
Every pixel matched the CPU within 1e-4 for irregular and 2K images, including
partial last batches. Tests checked original bytes and exact opacity fallback.
At 2K / 8 layers CPU took 95–102 ms, OpenGL 221 ms and Vulkan 1776–3236 ms.
At 20 layers CPU took 191 ms, OpenGL 267 ms and the first Vulkan run 7044 ms.
These include packing and synchronous readback. This is a diagnostic operator
option only. Keep CPU as default. Persistent GPU storage, allocation failure
and device reset recovery still need separate testing.

19.1c — native_short_write passed all five Linux child-process trials, including
an OS file-size cap during the final compressed index. Fixed ignored seek
table write errors and a misleading stale errno. Raw writes finish partial
transfers and preserve the first failing system error. Handled failures kept
both changed images dirty and recoverable in a new copy. Forced exits and
failed writes preserved byte-identical .blend and .blend1 files. Fresh
processes verified both revisions, IDs, hidden layer and pixels. Also passed
native_save and legacy_save_failure. The cap produces EFBIG. Physical disk exhaustion remains untested.
A crash before committing still loses changes since the last checkpoint.

17.2c — native_anchor matched the CPU reference to 1e-5 for chained clipped
coverage, color luminance, roughness, metallic and signed height, all five
mask operations, edge bands, inverted and disabled inputs. Irregular blocks
matched full frames exactly. Reordering above the consumer was refused.
native_storage, native_patterns, native_eval, native_incremental and native_gpu
passed. Reference fields are bounded full-tile intermediates. Recompiling them
for each dirty update is still costly. The reader rejects breakup noise and
groups with unsupported layouts.

17.3a — native_filters matched the original CPU evaluator to 1e-5 and full
frames exactly at 31-pixel block size. Tested mixed fills, levels, color,
blur, sharpen, clipped ranges, periodic sampling, preserved signed height,
linked stripe inputs, disabling and save/reopen. Also passed native_anchor,
native_patterns, native_eval, native_incremental, native_custom and
native_flatten. Filtered layers still allocate tile-sized temporary planes.
Wrapped neighborhood changes conservatively invalidate the entire tile.
Curve mappings, projected fills and effect folders remain separate work.

17.5b — native_schedule(live=True) publishes color, roughness and metallic
together for one selected UDIM. It stages private pixels and checks source
versions and ownership of all three destinations before applying any result.
Foreground native_jobs passed budget refusal at 16 MiB, supersession,
cancellation, stale sources, file switches, restart and editing a destination.
Process peak was 909 MiB for the 512px run including GUI, decoded sources and
three outputs. The budget limits pixel buffers only. Rendering a requested
snapshot runs in a worker. Source decoding and filter preparation still run
on the main thread. Stroke updates still use synchronous dirty blocks.
native_live, native_incremental, native_publish, native_independent and
native_save passed.

18.3c — Added Add Filter and Add Anchor menus and per-effect controls to
the experimental panel. The C++ layer operator retains the brush canvas and
checks ownership, locks, channel existence and reference order. Foreground
native_ui drew the menus and effects with no shader. native_layer,
native_duplicate, native_anchor and native_filters passed. Raw numeric fields
still allow settings that stop evaluation until corrected. See the preview
guide for ranges. Advanced pattern, mapping and history controls remain open.

16.3c — native_cancel passed four isolated foreground sessions. Paint Hard
changed pixels during an actual modal drag before Escape, then restored them
exactly in the Image Editor and viewport. Pending Fill also cancelled cleanly
in both editors. Each test committed the next gesture, undid and redid it
with exact active target IDs and pixels. Input was simulated. The mixed timed
autosave passed at 60.16 s and cold recovery matched the hidden sources. The
preserved V1/V2 corpus, reference maps and Cycles image also matched.

16.3d — Both new multi_test failure cases originally returned FINISHED.
Missing projected UDIMs and resized targets now stop the gesture before the
first dab. Repaired gestures passed across two materials and UDIMs, including
save, undo and redo. Cold reload exposed 474 changed components on a recreated
tile. A stale generator flag hid packed edits. The writer now clears that flag
for packed tiles in the file, the reader honors packed pixels in older files
and clean-tile reuse skips newly generated buffers. A successful commit also
clears the in-memory flag. All three multi_test modes passed after the fix.
This cannot restore sources already overwritten or never packed.

16.2g — New paint layers, masks and independent channels share the output
canvas allocator. They inherit the union of sparse tile numbers, with transparent
paint, white masks and float signed height. native_sparse caught a default grid
on newly allocated secondary tiles. Explicit blank initialization fixed it.
All nine edited buffers and derived color and height matched exactly after
reopen on 1001, 1004 and 1012. native_layer, native_duplicate, native_flatten,
native_export, native_live and native_save passed.

16.4a — native_record accepts resolved dab locations in UV space, radius in
pixels, pressure, color, strength and erase. Replaying a record uses an
independent packed base. The C++ command recomputes and compares the previous
result before replacing any target. native_record passed invalid inputs,
immutable samples, edit, toggle, mask, erase, undo and redo with checkpoints,
save/reload, multi-tile replay and refusal after an external pixel edit. It
kept the image count bounded across edits. native_layer, native_duplicate,
native_sparse and frozen imports passed. Legacy histories now explicitly
require migration. Full-image replay is bounded to 1 GiB of staging pixels.
Interactive capture, projection and old history conversion are separate tasks.

16.4b — Record UV Strokes and the Image Paint keymap invoke a native
modal operator on selected color and mask targets. The foreground
native_capture test passed drag, Escape, Ctrl erase, undo and redo, changing
the current brush before replay, and ordinary strokes after disarming.
native_ui, native_record, native_layer and native_sparse passed. Recording is
opt-in. Stamps use simple radial coverage and commit on release. Textured
tips and live in-progress preview are pending. The 97-test suite also passed
on the preceding sparse canvas build.

16.4c — native_capture passed foreground drags, Escape, erasing, undo, redo,
different brush settings and ordinary painting in both editors. Changing the
view and object transform preserved exact projected replay. native_record
passed empty selection refusal, a selected front face, changed strength and
exact cold replay. Fixed a headless region matrix update crash found by this
test. native_layer, native_sparse, native_live and native_scalar also passed.
Projection uses Blender face buckets and stores up to 1,048,576 resolved texels
on one canvas per gesture. Falloff is circular and projected radius is fixed.
Cross-material recording, textured stamps and interactive previews remain open.

16.3e — multi_test --mixed verified independent color and raw roughness on
opposite sides of one stroke. A damaged canvas left both unchanged. Swapping
Gouache for Speckle before undo preserved IDs, ownership and pixels through
undo, redo, save and reopen. All four multi_test modes passed. Foreground
native_jobs passed file switching during a pending job. A separate timed
autosave recovered hidden pixels and sculpt settings after 60.15 s.

16.3f — Staged resolved texels and packed histories for each unique
material before changing any canvas. multi_test --native passed both panels,
one-step metadata and pixel undo/redo, erase, save and independent cold
replay. A disarmed neighbor and a damaged history on either side preserved
all pixels, IDs, image counts and users. native_record, native_layer and
native_sparse passed. Recording requires separate images and explicit arming
for adjacent materials. The pixel budget applies to the whole gesture.

17.3b — native_mask_images matched independent V2 results for all four
channels at 1e-5 with raw painted alpha, inverted frozen edges and ordered
mask combinations. Verified source isolation, cache invalidation, recording,
creation, removal and cold reopen. native_filters, native_anchor, native_layer
and native_sparse passed. 99 regressions passed on the preceding build.
The first foreground native_ui run crashed reading the render list during
GPU cleanup. The repeat passed. Track the preview race separately in 19.1d.

19.1d — A foreground material UI crash stopped on the render-list
owner read in RE_FreeUnusedGPUResources. A worker could insert an unfinished
preview while the main thread iterated. Synchronize lookup, creation and
removal, publish initialized renders and retain a snapshot during cleanup.
Avoid locking around GPU work. Eight fresh native_ui --stress sessions
passed 96 preview requests with redraw. native_publish and native_live passed
Cycles and EEVEE. native_independent and three small Freestyle-enabled render
and reload cycles passed. The original crash was intermittent. No thread
sanitizer build was used.

16.4d — The isolated importer resolves legacy scatter, pressure,
projection and erase into immutable coverage. C++ verifies every tile of the
detached copy against the saved revision before assignment. native_history_import
passed both a UV stroke across tiles and a surface stroke, toggles, an erase,
cold replay, original independence and refusal with no leaked users on
damaged originals and mismatched enabled flags. native_import_test passed
the frozen corpus. native_mask_images, native_record, native_layer and
history_test passed. Converted gestures keep strength and visibility, with
fixed radius. Animated histories and raster checkpoints are still refused.

17.3c — native_mesh_maps passed single and sparse 1001/1011 packed
AO, curvature and cavity inputs. Direct and thresholded masks matched the
legacy evaluator within 1e-5. Alpha still excludes invalid UVs after dilation
or inversion. Reused map roles shared one independent packed copy. Stale
maps were refused. Save and reopen reproduced output exactly. native_ui
--stress, native_mask_images, native_anchor, native_filters, native_layer
and native_sparse passed. This covers stored bakes. Geometry changes need
rebaking and live geometry dependencies remain open.

17.3d — Native breakup generates the same two-band field from a scale
and seed without importing a texture. native_breakup matched 15 seed and tile
cases within 1e-6 including seeds 0 and 16777215. Invalid seeds and duplicate
settings were refused. Cache, visibility, removal, save and reload passed.
native_mesh_maps, native_mask_images and native_anchor matched the legacy
effects with noise enabled. native_ui --stress, native_history_import,
native_layer, native_sparse and native_filters passed.

19.2b — [Full projection matrix](materials/NATIVE_BASELINE.md). Thirteen
cases passed. Cached output matched full evaluation after painting and undo
restored the blank target. At 2K with 50 layers, four-channel preview cost
74.6 ms median while restoring disposable previews took 1303.7 ms. At 4K
and 50 layers, one channel took 33.1 ms after a 31.7 ms stroke. Sparse
8K touched one of two tiles, peaking at 8129 MiB. A separate probe found
the preview ID absent after undo to a checkpoint created before the first
preview. These are background operator timings. Physical tablet and display
measurements are outstanding.

17.4c — Normal derivatives now use a three-row height window with a
one-pixel halo. Wrapped filters mark translated regions at the edges. On
1025 square with wrapping, native_normals updated 25 to 49 of 81 blocks
on local edits and matched full recomputation, NumPy derivatives, undo and
redo for both conventions. The separate 2K --bench sequence went from
256 blocks every time (27.7–39.1 ms) to 9–121 blocks (0.9–8.9 ms).
The filter compiler can still prepare full-tile effects. native_scalar,
native_eval, native_export, native_incremental, native_breakup and
native_filters passed.

17.4d — A projected stroke previously published an unrelated pending script edit.
The image undo transaction now refreshes each live material using a changed
source once, including shared sources, multiple tiles and undo traversal.
native_live reproduced the failure and passed after the fix, including
undo, redo, reload, Cycles and EEVEE. Scalar, incremental and normal tests
passed. Finding dependent materials still requires a scan of the material list.

19.1e — A forced short write reproduced damage to the previous project when
the temporary path was a hard link to it. Opening the staging file exclusively
also preserves a completed recovery file left by a failed backup. A retry uses
a numbered sibling and reports the actual recovery path on failure.
native_short_write passed nine Linux trials covering both compression modes,
interruption, a failed backup, independent reopen and retry. native_save and
native_live passed. These checks cover process exit and file errors only.

19.1f — Reproduced a save moving a directory named like a backup and
its contents. The writer refuses directory collisions and uses atomic
exchange for replacement with backups on supported Linux filesystems.
native_save verified a blocked history, exact rollback and two backup
revisions. Linux native_short_write -- --faults passed compressed and plain
saves. After forced process exit between exchange and history rotation the
new revision opened at the project path and the previous one at its temporary
sibling. Injected ENOSPC after fallback rotation restored the previous project.
Export, sparse and publication checks passed. Other platforms remain untested.
The fallback still has a process-exit window with the previous file at .blend1.
No machine power failure or actual disk exhaustion was simulated.

17.4e — Foreground native_cancel --draw --live reproduced stale previews
during active drags in the Image Editor and projected 3D painting. Both now
refresh touched sources on stroke redraw. Drag coverage agreed within 1e-7.
Escape, commit, undo and redo reproduced the exact source and preview states.
Background live, scalar and incremental tests passed. Delivery to the physical
display and the alternative experimental 3D tool remain unmeasured.

18.1c — Publish now adds a coverage mix and Bump node for signed height
when a height channel is enabled. Repeated publication held the node count
at nine and Disconnect restored the original normal link. native_publish
verified signed values and partial coverage across reopen, refusal on a
muted Bump, and changed renders in Cycles and EEVEE using broad ridges and
a 0.5 m test distance. Four-texel ridges at 96 px gave an inconclusive EEVEE
mean. The default Bump distance remains 0.001 m. native_jobs passed all four
outputs including stale edits, memory refusal and file switches. Import,
live and adapter independence tests passed. Unlocking height after publication
requires publishing again.

19.2c — [Foreground matrix](materials/NATIVE_BASELINE.md). Six synthetic
Gouache drags passed output checks. Material Preview median redraw rates were
142.82/s for 2K color, 111.69/s for 2K four-channel and 130.23/s for 4K
color. Draw interval p95 stayed under 15 ms in each. This is one layer in
a 1024 × 768 window. Physical display and pen latency remain unverified.

19.1g — Check Stored Paint Sources decodes each tile independently of
the current pixel cache and reports image names and tile numbers.
native_sources detected an external file removed after loading and a corrupt
hidden 1011 even with a valid same-name disk tile. Evaluation refused the
damaged tile. Save Copy preserved its bytes and the exact edit on 1001, and
the intact original still passed. Save, export and foreground panel stress
passed. This manual check covers the active material and tests decodability
and dimensions. It cannot detect arbitrary changes to otherwise valid pixels.

19.3d — [Ordinary controls](materials/NATIVE_BASELINE.md). The new
comparison flagged one of eleven fresh runs. All five 2K single and three
4K single medians passed. One of three 2K four-channel runs exceeded the
original by 5.26%. The older executable was unavailable for paired trials.
The performance requirement remains open.

15.4e — Dry-run migration previously accepted a mix factor rewired
around opacity. The isolated reader now traces the inner coverage and mask
chains, channel factors, pigment links, blend modes and signed scalar inputs.
native_import_test passed the frozen corpus, group comparisons, signed height
and refusal of ten edited wiring cases. Pattern, anchor, filter, breakup,
painted mask, mesh map and stroke history imports passed. Procedural internals,
animation and exhaustive parameter comparisons remain open.

19.1h — The first full selection passed 103 of 104. CTest deliberately
aborted on the decoder error generated by the corrupt PNG fixture.
The source round trip retains strict logging. The corrupt case uses
add_blender_test_allow_error and still asserts the specific operator
refusal, saved bytes and recoverability. Both CTest cases passed.

17.3e — Six packed-map generators matched the independent CPU evaluator on
1001 and 1011 within 1e-5. Noise and wide levels respect flat creases,
including after inversion. Edge, wear, recess and dirt require the same
saved source the legacy evaluator would choose. Missing local-radius bakes
and fractional IDs were refused. Material ID edits survived reopening.
The first new fixture kept invalid RNA wrappers across collection growth.
Reacquiring entries after creation passed guarded allocation. Foreground
controls, breakup, filters and anchor tests passed. No dynamic rebake yet.

19.1i — Both compression modes passed real directory write denial and
forced exit after save_pre but before file creation on a noisy 2K canvas.
The test bounds the phase without identifying an exact instruction inside
the encoder. The project and backup were unchanged byte for byte and opened
in fresh processes. Work newer than the last successful save can be lost on
exit. The independent mixed autosave check passed after 60.16 s on this build.

19.1j — native_recovery passed in four separate offline factory sessions on
two adjacent panels with different materials and tiles 1001 and 1002.
It painted both, erased mask coverage, saved compressed with the sources
hidden, resumed painting after reopen, checked undo and redo, and saved an
uncompressed replacement. Both the project and its backup matched their
recorded metadata and source hashes. Independent coverage and scalar
checks, four live outputs per material, Cycles and EXR readback passed.
This scripted panel fixture does not qualify a production character or pen.

17.3f — Object-space slope and directional falloff matched the legacy CPU
result within 1e-5 on tiles 1001 and 1011, including partial UV coverage.
The direction survived save and reopen. Conversion rejects world-space
settings pending per-instance evaluation. Conversion and evaluation both
reject zero axes. Mesh map, anchor, filter and breakup tests passed.

19.1k — The five-process recovery run passed with a compressed Save Copy
between unhiding the masks and painting again. The original path remained
active. Opening the snapshot, changed project and previous backup in both
orders in one process reproduced their source hashes, recorded stack fields
and outputs despite shared IDs. CTest runs the three-process variant without
Cycles and EXR (3.67 s). Both recovery and mesh map CTests passed.

17.3g — Noise, scratches, skin, pores, veins, ridges, weave and wood
matched the CPU reference within 1e-5 on tiles 1001 and 1011. Seed edits,
rotation and frequency persisted through a bit-exact output reload.
All 28 native CTests passed. Conversion requires explicit reference_size
(longest object dimension). Frequency remains editable, with no automatic
rescaling when the object changes.

18.3d — Native commands create and remove all eight procedural masks
with their settings and optional breakup, preserving the brush canvas.
Locked layers, invalid owners and unknown masks left the stack unchanged.
Layer and mesh map tests passed. The foreground UI test drew the menu
and wood settings on a material with no shader nodes.

17.3h — Chips, exposed metal, oxidation, seam wear, painted highlights
and curvature breakup matched the CPU reference on two tiles. Preserving
the low bits of noise frequency fixed a chip mismatch of 1.07e-5 without
raising the 1e-5 tolerance. All six reproduced their exact 1011 output
after reopening. All 28 native CTests passed. The same explicit reference
size is required for matching the legacy object scale.

18.1d — The old adapter accepted an animated unlinked roughness input
and copied only the current value. Publishing now rejects that case before
allocation. Disconnect refuses to delete keyed, driven or NLA-controlled
paint nodes. Upstream animated RGB and roughness stayed connected through
save and reopen. Frame 1 and 10 rendered the expected color change in
Cycles and EEVEE. The original source link and keyed values survived
disconnect. This covers shader animation, not animation of native layers.

18.1e — Reproduced lost shader defaults on disconnect. The adapter
records each unlinked original and preserves edits on either side.
Conflicting edits or ambiguous older defaults leave the graph intact.
Republish, reopen, color alpha, roughness and metallic tests passed,
including Cycles, EEVEE and all 28 native CTests.

16.4e — Undo of the first recorded stroke left the Image Editor
empty and the next gesture fell through to ordinary painting. Memfile
restore now reconnects unpinned Paint editors following the original
target on the active material. The new three-editor CTest passed undo,
redo and undo with unrelated and pinned images unchanged. Native record
also passed.

16.4f — Foreground tests passed Space and Line in the Image Editor
and viewport. A 70 px detour produced the same line pixels after undo.
This exposed leaked operator samples. A repeated six-dab stroke contained
twelve dabs and could erase the previous path. Each gesture now starts
empty. Escape, Ctrl erase, redo, replay after brush and view changes,
and ordinary strokes after disarming passed. Lines use starting pressure
and commit at release without an in-progress preview.

16.4g — Projected recording now samples fixed View Plane image masks.
A half-black stamp reduced coverage as expected, survived removal of its
texture and replayed exactly after reopen. Missing images and random
mapping were refused. Foreground anchored cancellation, detour, erase,
undo, redo, brush change and disarm passed. Color textures remain pending.

16.4h — The Image Editor shares View Plane mask sampling with projection.
A half mask reduced the red change on opaque 1001 and the alpha change
on transparent 1002 by half. An empty stamp left both unchanged. Removing
the tip and toggling restored both tiles exactly. Foreground stamps passed
in both editors, including undo, detour and cancellation. All 29 native
CTests passed. Textured records keep fixed radius.

16.4i — Fixed-offset Image Editor clone passed exact stripe transfer,
source alpha, overlapping self-clone, source deletion, mixed Draw and
clone reload, strength edits, refusal of erase and projection, and
foreground cancellation and undo/redo. History version 2 stores resolved
colors. Version 1 Draw history remains readable. Limited to matching
single-tile byte color images, whole-pixel offsets and fixed radius.
Multi-channel and topology-aware surface cloning remain open.

17.6b — Dense color source batches are local to the active GPU context,
with a 128 MiB source cap and matching CPU byte mirrors. Larger stacks
stream. OpenGL and Vulkan passed pixel parity, CPU fallback, two end edits
and shutdown with live buffers. 2K eight-layer uploads went 8, 0, 0,
then 1 for each individual edit and 2 restoring both. Warm medians were
69.89 ms OpenGL and 3667.36 ms Vulkan. Twenty layers streamed correctly.
Vulkan readback remains slow. Device loss is unverified. The broader
120-test suite passed on the preceding clone build.

19.2d — Vulkan staging readback dropped from 3667 to 67 ms for the
resident 2K case and 3635 to 375 ms for the streamed case. Both passed
CPU parity and fallback. Seven GPU tests on each backend and the native
GPU CTest passed. See [measurements](materials/NATIVE_BASELINE.md).
This is a diagnostic compositor measurement on one RTX 4070.

17.3i — Nineteen mapped masks matched CPU output within 1e-5 on two sparse tiles with anisotropic bounds, with and without AO. New weathering masks reopened exactly. Missing bounds and stale AO blocked conversion. Anchor, filters and breakup passed. Local directions only.

19.3e — All nine isolated ordinary painting repeats passed the 5% threshold. Worst run +0.71%. See NATIVE_BASELINE.md for the individual medians. Repeat at cutover.

17.3j — Twenty-one mapped generators and eight UV generators passed native_mesh_maps. Local streaks and runoff matched CPU within 1e-5 with and without AO on sparse tiles, and reopened exactly. World-space conversion remains blocked.

19.1l — native_storage passed. Made the linked material and each image local, edited and hid a layer and reopened in a separate offline process without the library. Verified exact target and mask pixels, identities, visibility, editability and unchanged library data. Material localization alone retains linked images.

17.6c — All 29 native CTests passed. On RTX 4070 OpenGL and Vulkan, debug_value 17603 skipped the last read at 131px and 2048px. CPU fallback matched exactly after editing, source pixels were intact and the retry uploaded all 1 or 8 batches. Three CPU probes per batch detect missing reads and sampled differences only. This does not verify physical device loss.

17.2d — native_filters matched legacy mask folders with a member preceding the folder, mixed anchors, blur, empty groups, hiding and all five operations. Verified removal refusal and exact reopen. native_anchor and native_mesh_maps passed. One folder level as in V2.

18.3e — native_layer verified folder commands, lock and nesting rejection, stable selection and moving anchors. native_filters, native_duplicate and foreground native_ui passed, including a moved anchor with child breakup.

17.3k — native_filters matched legacy mask, color, roughness and height curves with vector and auto-clamped handles, both extension modes and wrapped blur. Verified editable control points, duplicate-input refusal and exact reopen. native_incremental and native_anchor passed. Static unit-bounds curves only.

18.3f — native_layer verified point insertion, handle changes, extension, minimum point count and lock refusal on masks, height and color. native_filters and foreground native_ui passed. Numeric point controls use the same stored values as migration.

17.2e — Native filters matched legacy transformed image fills on masks and three channels using negative tiling, rotation, offset, all three address modes and an independent 17 × 9 packed image. Source checks, edits, reload, storage, incremental and EXR export tests passed. Stack UV only. Partial edits conservatively refresh the whole tile until 17.4f.

17.4f — All 29 native CTests passed. Nine projected edits matched full frames with repeat, mirror and clamp, negative scale, rotation and a wrapped blur. Partial updates touched 128–188 of 256 output blocks. Large region lists fall back to full refresh. Filter inputs still compile in full.

18.1f — Reproduced missing RNA path creation. Native keys use escaped item UIDs. New native_animation passed opacity and color key insertion, interpolation, same-name layer reorder, node-free output and cold reload. native_live, publish and layer passed.

18.1g — Reproduced stale live color after frame_set with 2048 of 4096 values wrong. Main-thread frame updates now use the evaluated stack. Cycles and EEVEE background stills and two-frame sequences passed after reload. Live, publish and recovery CTests passed. Threaded UI renders and motion blur remain unverified.

15.4f — native_animation compared evaluated colors at four frames after cold reload. Six F-curves migrated to an independent action by UID, retaining source paths and interpolation. Unsupported visibility animation blocked conversion. Frozen V1/V2 migration passed. Shader animation, drivers and NLA remain blocked.

15.4g — All 30 native CTests and the V1/V2 corpus passed. The animation fixture now compares 15 curves across color, height, roughness and metallic, including linked pattern strength, scale and adjustments ending at defaults. Native scalar channels replicate the single editable component.

16.4j — Simulated Enter after editing three path points in the Image Editor and 3D Viewport. Both committed one stroke, undid and redid exactly and replayed independently after brush changes. Line gestures, native_record and editor undo passed. Curves use constant pressure and fixed tip rotation.

16.4k — Foreground shelf decals recorded in both editors and replayed exactly after deleting the texture. native_record checked half-alpha across a UDIM border, invalid mapping refusal, masks, projection and clone histories. Editor undo passed. Fixed View Plane, normalized samples and sRGB byte color canvases only.

16.4l — Foreground Clone passed in both editors with cancellation, exact undo and redo. Projected self-clone replayed exactly after moving the source cursor and object. native_record, native_record_editors and the full five-process recovery scenario passed. Projected cursor samples require an sRGB byte destination. Clone layer mapping remains unsupported.

18.2b — Portable Project now checks stored sources on inactive native materials and rejects partially packed tile sets. The moved offline copy retained hidden dirty edits, recovered an external UV fill by digest, matched the pre-collection output exactly and exported matching EXRs. Native sources, sparse export and foreground UI passed.

18.3g — Foreground Material Properties dialogs passed cancellation and confirmation. Confirmed independent Image Editor output and export on disk. Sparse EXR readback, rollback, transformed dirty blocks and preview protection passed.

15.4h — Seven deliberate math, link and endpoint edits failed before allocation. All four periodic patterns, filters, mask images, anchors, animation, mesh maps, painted history and frozen V1/V2 conversion passed. Generated cache pixel edits remain outside structural checks.

18.2c — Six presets, four file formats, custom routes, inversion, premultiplication, padding, signed height and both normal conventions matched reference pixels. Verified decoded hashes, sparse UDIMs, inactive and excluded materials, cancellation and rollback on a missing last tile. Legacy template, preset, set, tile and source tests plus native UI passed. Python still plans batches, writes files and verifies them. Native routing currently takes Paint Only without overrides.

15.4i — Frozen mixed project converted with independent Unreal ORM template, padding, naming, DirectX and normal strength. Exclusion and locks on existing layers survived. Reopened and delivered all three files. Overrides refused before conversion. Pattern, animation, filter and history comparisons passed.

18.2d — Isolated Cycles Combined and Emit deliveries passed with the adapter disconnected and with stale published red over newly painted blue. Confirmed current color, preserved original graph, dirty canvas and unchanged scene, world, object data, material and image counts. Legacy source and native publish tests passed. Requires one Principled shader and the active UV map. Bakes per output file.

18.2e — Compared fractional paint over RGB, roughness, metallic, emission and alpha constants before and after connecting the adapter. Verified original paint coverage separately. A procedural input failed with cleanup. All native export, native publish and legacy source tests passed.

18.2f — Eight image overrides matched independent 7×5 bilinear sampling, normalized normals, fractional alpha and scalar routes. Missing UDIM rejected and source paint unchanged. Frozen conversion copied a packed override independently and reopened its pixels. Legacy sets, templates, sources, portable and animation passed. Overrides apply to delivery, not shader baking.

18.1h — Background Cycles and EEVEE passed the publish and animation suites. Republish replaced image IDs. After cold reopen, a 512 px checker reduced to 24 px stayed balanced on a shared mesh and a collection instance. Its live change from yellow to cyan refreshed both without replacing the image. A separate mesh used its render UV on tile 1011 while its editing UV pointed at 1001. Verified EEVEE minification variance and both engines’ pixel means at full render percentage. Interactive threaded rendering remains a separate check.

17.6d — [Six-process GPU recovery](materials/NATIVE_BASELINE.md) passed for recorded strokes on Vulkan and OpenGL with CPU-only and GPU cold reopens after a suppressed read. Native GPU, record, save and storage tests passed. Physical device loss remains unverified.

17.3l — Tested all 21 baked generator masks on two tiles including mirrored nonuniform scale and rotation against legacy CPU output, then saved and reopened. Singular transforms refused at import and evaluation. Group, storage, filter, anchor and corpus tests passed. World coordinates bind to the explicitly supplied matrix. Later object movement does not rebind the material automatically.

17.2f — All five mask and channel filters plus uniform, alternate UV, object and triplanar fills matched CPU references. Coordinates and corner normals are packed once per binding, with editable projection and texture values. Three scattered brush edits with wrapped blur matched full results after conservative global invalidation. Regular UV edits retained partial updates. Mesh maps, export, storage, UI and foreground jobs passed. Mesh binding is fixed at import.

17.4g — Foreground scheduled partial and unchanged jobs matched full results after a brush edit through a rotated mirrored fill and wrapped blur. Pending and current EXR deliveries matched exact independent evaluation without changing live outputs. Live, incremental, export and five-process recovery passed. Dirty masks now limit final compositing and publication. Snapshot compilation still stages full input planes. Only premultiplied color can reuse live pixels for exact delivery, so scalar channels recompute.

16.4m — Removing a color tip mid-drag changed 80 components in the projected canvas before the fix. Both editors now cancel tip removal and image replacement with exact source pixels and no history entry. Changing the Image Editor clone source also cancelled. Subsequent valid clone and decal gestures, independent replay and undo passed. A changed image identity is detected, same-ID pixel edits are sampled at release.

16.4n — Foreground layer cloning sampled the green patch on a separate UV layer and ignored the red surrounding pixels. Verified cancellation, exact undo and redo, then toggled the result after deleting the source, changing UVs, cursor and object. Cursor and UV clone, native_record, editor pin and five-process recovery passed. Separate source images must be single-tile sRGB bytes. The stable rerun after 16.4m passed all 148 CTests.

16.4o — Native record and editor runs passed face, slot, island, hidden boundaries, overlapping texels, half-strength Replace, locked-set refusal, joint undo/redo and erase. Foreground region picks and Escape passed in both editors, legacy surface tools passed 15 checks and native recovery passed in five processes.

16.4p — Native record passed cross-set Material ID, Object ID, clear-only Replace, uncovered picks, missing tiles, ambiguous map refusal and replay after source changes. Editor undo tests and isolated foreground picks in both editors passed.

16.4q — A full 2048² half-strength Replace stored 4,096 runs instead of 8,388,608 texels. All alpha values, toggles after reopen, mixed clone and fill history, malformed and overlapping run refusal, editor undo and foreground UI passed. Version 3 is required to replay row fills.

16.4r — All 32 native and surface CTests passed. Six ribbon/stitch fixtures matched the original coverage within 0.002 including loops, caps, profiles, stripes, taper and manual tangents. Foreground pick, cancel and undo/redo passed for both tools in both editors. Resolved replay is independent of geometry and brush changes. Handle re-editing follows.

16.4s — Native paths and record tests passed after saving, reopening, deforming, changing width and toggling with a later fill intact. Hidden anchors refused changes. Both foreground editors passed picking, editing existing handles, cancellation and undo for ribbons and stitches. Surface Tools stores an independent recipe beside frozen coverage.

16.4t — Rain, drip, crack and impact passed deterministic edits, reseed, hidden component separation, zero-field and step-limit refusal. Foreground editing, cancellation and undo passed in both editors. New trails use Blender RNG and show emitter handles. Legacy seed equivalence and matching trajectory overlay remain open.

16.4u — The dense path benchmark matched all three prior 512 px RGBA hashes. Median edits fell from 172/1506/878 ms to 20/29/32 ms for trails/stitches/ribbons. At 2K the same transactions completed in 355/491/562 ms. Native paths and record tests passed.

17.3m — Native patterns, filters and incremental tests passed. Packed alpha produced matching range and inverted mask values at full size and block sizes 1, 7 and 16 before and after source edits. A missing signal was refused.

15.4j — Packed PORES migration matched every channel after original image edits and shader removal. Recipe kind, mapping, UV map, size, seed and angle survived. Edited image identity was refused. Frozen V1/V2 corpus, native animation and mesh maps passed. Live procedural regeneration remains separate.

17.3n — All 13 live UV signals matched independent Cycles shaders sampled at identical texel centers (maximum error 0.00000632). Native blocks matched exactly and changing seeds changed each output. Blender bake rasterization offsets centers by 0.001 and 0.002 pixels. The reference explicitly snaps centers. Unmodified legacy bakes require separate migration parity.

17.3o — The shared BKE surface_pattern functions now evaluate all 21 procedural families. All matched texel-centered Cycles references within 0.0000071 including rotated fish scales, hex, irregular, reptile, fur, strands, clumps and pores. Every seed edit changed the result and all 7-pixel blocks matched full frames exactly.

17.3p — Native surface patterns and linked baked signals passed with UV, object, signed triplanar weighting, flow, scale and invalid coverage. Foreground jobs now snapshot every pattern plane, including baked signals. Verified refusal at 11 MiB, stale source rejection, exact job output, live export and cold reopen.

15.4k — Signed alternate UV wood, object noise and triplanar fur with flow, scale and density matched 12 legacy channel maps exactly, including island margins. Edited internal nodes were refused without retained groups. Size edits and return to imported values replayed exactly across save and reopen. Frozen V1/V2 corpus passed. Edits use bound inputs and can differ from freshly shaded Cycles margins.

18.3h — Foreground native UI passed drawing live fur controls, original signal override, a packed range, linked mask and checker controls while preserving active selection. Inspect and export cancel/confirm passed in the same shader-free session.

18.3i — Native patterns passed creation, sharing a wood source between a color range and a height mask, invalid and duplicate links, layer lock, undo/redo and checker output. The live surface tests and foreground Material Properties popup passed. The 150-test cross-feature suite passed immediately before the new command.

18.2g — 45 native, library and stack CTests plus foreground UI passed. Standalone asset write retained hidden dirty pixels and independent recorded originals after append and offline reopen. Missing destination and conflicting replay both left no asset, temporary IDs or user-count changes. Pack external dependencies first.

18.2h — Native asset, pattern, layer and foreground UI checks passed. Versioned exports preserved local channel components, strokes and extra layers while accepting upstream changes. Rejected corruption of the last entry, older revision and changed structure before mutation. Undo, redo, offline reset and disconnect passed. Settings updates keep local images and exclude unrelated ID properties. Legacy smart recipes remain separate.

19.1m — Both native asset CTests passed. Seed 17419 compared source and appended asset, 18 operations, hidden pixels, replay originals, records, item metadata and two outputs exactly. Six processes tested compressed and uncompressed saves, offline edits, malformed span refusal in memory and separate current and backup reads.

18.2i — Reproduced false success with an unpacked image in nested custom properties. Both native asset tests passed after auditing ID relationships. A nested unpacked image and an object referenced from an action are refused without writing files. A local action survives append. External sequences and dependencies outside the supported ID types require making the asset self-contained.

15.4l — Filter and frozen import tests passed. Recomputed mask alpha and channel RGB reject changed pixels at tolerance 1e-5. A generated gate over constant roughness now audits the retained original mix value. Preview substitutions for authored canvases are refused.

17.3q — Rebuilt Blender passed native_eval and native_surface_patterns. Analytic local weight, inverted response, zero intensity preserving raw clip coverage and irregular blocks matched. Verified original and edited pattern signals against Cycles and packed controls. The first wide run used the old binary for native_eval and refused the new LOCAL_MASK slot.

15.4m — Native surface patterns, filters and frozen corpus conversion passed. Whole-layer object wood with a varying mesh control mask, signed height, inversion and intensity matched all four maps before and after Bake Pattern. Edited both the native size and the baked coverage. Mesh attributes are captured at conversion and require rebinding after geometry changes.

18.3j — Pattern command, surface migration and foreground popup tests passed. Created a grouped wood layer, refused unsupported sources atomically, changed independent responses, hid one response and duplicated the mask. Live layers use a fill base when their pattern is disabled. Prior wide rerun passed 152 of 152.

17.3r — Native pattern, surface pattern, source and foreground job tests passed. Repeated 7 by 3 float samples matched independent bilinear values within 1e-6. A 31 by 9 byte image in a 512 square job was copied at its own dimensions. Editing it rejected the pending job and the new result matched synchronous evaluation exactly.

15.4n — All 34 native CTests and frozen conversion passed. Packed 11 by 5 triplanar stamp matched the legacy output, modified extension and unpacked input were refused. Editing source pixels invalidated the original signal across a save and reload. Exact comparison uses a second packed reference per distinct source image.

17.3s — Rebuilt and passed style, evaluation, filters and groups CTests. A 64 square randomized image with transparent holes matched the CPU reference at three opacities within 1e-5. Irregular blocks and reload matched exactly. Top-level fill layers only. Neighborhood changes conservatively refresh the entire tile.

17.3t — Style, evaluation and filter tests passed. Changing the seed changed the marks. Restoring it restored every component. Grain, cutouts, disabled brush, irregular blocks and fresh file reads matched. Native RNG differs from NumPy. Existing V1 brushwork is still refused on import.

19.2e — Eleven 2K CPU style previews, median 28.8 ms, maximum 32.0 ms. Each matched an independently reduced 512 square project exactly. See materials/NATIVE_BASELINE.md for the recipe and exclusions. No physical input or display measurement.

18.3k — Native STYLE command, undo and redo restored exact color arrays. Foreground panel and menus rendered without Python exceptions in a shader-free project. Inspection and EXR dialogs passed. Style settings currently use indexed float controls.

15.4o — Frozen V1 Paint fixture converted without shader nodes. All four outputs matched frozen maps within 1e-5. Style pixels matched exactly. Recalculation changed brush placement and toggling back restored all components before and after reload. Style, surface and import suites passed. Map-dependent styles remain guarded.

15.4p — Frozen V1 Relief paint channels matched within 1e-5 on both tiles. All eight sculpt maps and reloaded EXRs matched the reference arrays exactly. Export refused a stale source without leaving a directory. Export, groups and asset regressions passed. These are stored snapshots with original signatures, not automatic rebakes after mesh changes.

16.4v — Headless paths and both foreground editors passed. Coverage matched within a byte and linear pigment within .005. A gradient confirmed rotated edge edits on a small projected footprint. Fixed the overlay using the legacy tool selection. Esc, undo, redo, later fill and source-free replay after reopening passed. Placement edits resample the current image. Supports normalized still images up to 16 megapixels and sRGB color canvases up to 4096.

16.4w — Native paths, six-process asset recovery and 3D foreground projector passed. Verified flips, rotation, inverted luminance, settings edits with saved view, source deletion, cancellation, undo and redo. Overlapping planes rejected occluded texels. Hiding the front plane revealed the rear. Singular and back-facing views refused without changing prior pixels.

16.4x — All four profiles matched the reference on five channels within 1e-5, including quarter pressure. Corrected slope precision after finding a single scar normal outside tolerance. Undo, redo, reload and both editor gestures passed. Stamps create separate native layers, up to 1 GiB of new canvases. Gesture pressure was simulated.

16.4y — Rebuilt Gu. native_paths matched mirrored tangent transfer, fractional metallic alpha, signed height, color and roughness after source edits and cold file reload in the test process. Hidden empty source rejected without changes. Simulated Clone source and destination picks, cancellation, undo and redo passed in Image Editor and 3D View. Independent layers only, no clipped source or cross-material sampling. Limited to five roles, 1,048,576 hits and a 1 GiB destination budget.

16.4z — Rebuilt Gu. native_paths checked reload of pressure, settings and stable clone binding, and refused a malformed stamp. Four foreground runs in both editors moved the saved handles on new layers, preserved the original pixels and undid the copies. Resampling explicitly requires the current source, while the initial clone remains frozen and works without it.

16.4aa — native_paths added sparse 1001 to 1003 cross-tile sampling, checked every packed tile and all five outputs after hiding the original and reopening a compressed file. Together 16.4a–z cover all eight surface tools and native recording modes on supported inputs. Limits remain on image formats, projection and stroke sizes, and procedural seed parity as reported per tool. No automatic migration or UI promotion implied.

17.3u — Rebuilt Gu after the new raster test failed against the previous executable. native_eval, native_anchor and native_paths passed. Tested signed height and unequal per-channel opacity, fill and shared clipping across four block layouts. Raster input roles are unique per effect and use float channel data. Byte-only GPU fast path falls back to CPU for these layers.

15.4q — Both native_raster and native_eval passed registered CTests after rebuild. Compared all four legacy channels at unequal clipping and channel alpha with the detached copy and reopened project. Verified source image isolation and refusal of edited weight math. V1 and V2 import corpus passed. Extra material outputs and alternate ORM backdrops remain separate work.

17.3v — Rebuilt Gu. native_eval matched the legacy normal combination on a seeded height field with two partial authored normals and a full opposite-pole normal. Compared both conventions over four block sizes. native_export and native_paths passed. The separate tangent_normal channel still exposes uncombined authored data with alpha.

17.3w — Rebuilt Gu. native_eval, native_raster, native_export and native_paths passed. Compared masked constant opacity, independent 7×5 emission with energy, partially blended DirectX normal input, ignored image alpha, hidden sources and typed defaults at four block sizes. Explicit OUTPUT bindings use layer coverage. Existing painted channels retain their own alpha.

15.4r — 36/36 native CTests and the frozen import corpus passed. native_raster matched ten maps before and after reload for a legacy stamp, including reoriented height and normal, rectangular emission image with strength, opacity, IOR, coat tint and a custom scalar. Unpacked emission refused. Live shader output chains, independent extra painted canvases and baked AO backdrops still require support.

15.4s — native_raster and native_paths passed. A legacy stamp with 37.5% pressure kept identical vertex indices, double-precision weights, pressure, profile, width and adjusted layer opacity on reload. Damaged JSON refused before allocation. The original and native layers remain independent.

17.3x — Rebuilt Gu. All 10 designer_test cases passed, including 15 math modes on shared 51×37 branches versus reference, invalid arithmetic, working memory refusal and forward reference rejection. designer_groups and designer_paint passed file roundtrips. Only complete eligible pointwise plans use the fused evaluator so far. Custom callbacks, profiling, cancellation and unsupported nodes retain the prior execution path.

17.3y — Rebuilt Gu. designer_test matched seven noise families, all four periodic patterns and directions, cell edges and integer IDs on 137×79 grids with four large seeds. designer_groups, designer_paint, native_patterns and native_surface_patterns passed. Native paint and Designer share the periodic signal function.

17.3z — Rebuilt Gu. Twelve Designer tests, group roundtrip and graph painting passed. A shared fractal branch through seven tone and color operations matched the reference at every intermediate output at 120×63 within 1e-5. Global histogram work remains outside this pointwise program.

19.2f — Five alternating runs at 2048×2048 on 12 threads gave a 115.90 ms median for the eight-node native graph versus 1468.71 ms reference, exactly equal RGBA. See materials/NATIVE_BASELINE.md. This is full graph evaluation, not tablet latency or visible preview timing.

18.2k — Rebuilt Gu. native_designer and designer_paint passed. Controls, erasures with replay history, painted masks and signed height survived regeneration, undo, redo and reload. Repeated refresh held image count steady and retained a user-kept signal on sparse tiles 1001 and 1003. A height-only fill initially obscured color, fixed by setting missing channel alpha to zero. This step supports four standard channels and explicit refresh. Graph masks, filters and extended channels are separate. Python still stages the graph output images.

15.4t — native_raster copied a nested Designer definition and exposed control, matched four channels, regenerated a local override and rechecked the original maps exactly. Frozen import corpus passed. Mesh-dependent definitions, filters, masks and optional output graphs still require integration. Conversion refuses to detach unsupported instances.

19.1n — Seed 22491. Four independent offline factory processes created a compressed hidden graph and erasure, replaced a parameter with one of identical label, attempted regeneration, saved uncompressed, checked the new file and regenerated the prior .blend1. Identity, local value, history and all pixels matched. Unresolved controls now block refresh without allocating or overwriting images. native_designer also passed.

18.2l — Rebuilt Gu. native_designer, native_designer_recovery and designer_paint passed, including mask control edits, strength, unchanged local material control, missing control refusal and sparse tile reload. The pre-mask broader suite passed 155/155. Corrected the 18.2k checkbox label to match the graph material commit. The broad workflow gate 18.2j remains open.

15.4u — native_raster and frozen import corpus passed. Independently copied a Designer material and a Designer mask bound to it, checked all outputs, changed just the mask override, regenerated and verified all original maps were untouched.

17.3aa — Rebuilt Gu. All 13 designer_test cases passed, including repeated and clamped 9×7 to 35×23 sampling, reversed strides, sculpt mask levels, exact nearest IDs, missing maps, non-RGBA and nonfinite inputs. designer_groups, designer_paint, native_designer and native_raster passed. This step accepts supplied images and maps, with automatic native mesh bindings still pending.

18.2j — Rebuilt Gu. native_designer and designer_paint passed. Straight linear filter inputs matched partial coverage math, repeated regeneration avoided feedback, edits below propagated while layers above stayed isolated, and empty input refused without leaking scratch images or replacing a prior revision. Filters currently need top-level placement.

15.4v — native_raster and frozen import corpus passed. The legacy insertion operator makes a new material with new lower layer IDs, so the test captures the actual conversion source after insertion. Converted and reopened filter results matched the legacy composite, including regeneration and a subsequent lower opacity edit.

18.2m — Rebuilt Gu. native_designer applied every optional built-in output in one graph, refreshed controls, sampled scalar, tint, emission and normal channels and rejected a missing output with unchanged images and results. designer_paint passed.

15.4w — native_raster rejected a renamed coat output, copied nested definitions and regenerated normal, emission and coat independently of the original. Frozen V1 and V2 import cases passed.

17.3ab — Built Gu. native_designer sampled both halves of a packed SCULPT_MASK, refused stale input and regenerated after reopening. designer_paint passed. Bindings use saved bakes, with no automatic rebaking after mesh edits.

15.4x — native_raster converted SCULPT_RELIEF inputs for 1001 and 1003, refused stale tile 1003 and reproduced both tiles after clearing legacy maps, saving, reopening and regenerating. native_mesh_maps and frozen import passed.

17.3ac — Built Gu. native_style matched reference edge light, cavity shading and tinted lighting within 1e-6 for full and quarter size. Stale light input failed explicitly. Brush, undo and migration cases passed.

15.4y — native_style rejected stale LIGHT, preserved original pigment and settings and reproduced recalculated pixels after a lighting edit and restore. Saved pigment reopened exactly. Frozen import corpus passed.

18.3l — Built Gu. native_style bound and replaced packed light maps, rejected wrong-sized input without changing selection or previous image and passed undo and redo. Both Designer tests and isolated paint panel smoke test passed.

18.2n — Built Gu. native_asset appended a live library immediately after a fill, verified independent colors after edits on both materials and checked for leaked image IDs. native_publish passed including Cycles render and reload.

18.2o — Built Gu. browser_test passed twice-cancelled and applied shelf trials with independent live outputs, retained stroke history, original selection, unchanged image counts after cancellation and four-channel insertion below another layer. shelf_apply and native_designer passed. Unported legacy recipe insertions now refuse instead of silently assigning a new stack.

18.2p — Built Gu. native_mesh_maps compared four channels to the legacy steel recipe within 1e-5, rejected missing maps, exercised painted scratch borders, attached wear and reopened the history exactly. browser_test and shelf_apply passed. Uses the existing geometry baker for absent single-tile inputs. Sparse stacks require bound maps.

18.3m — Built Gu. native_mesh_maps verified locked dirt refused a combined wear and dirt edit before mutation. Changing seed preserved the custom scale and threshold. A later wear edit updated only wear and retained the painted scratch history. Foreground panel smoke passed.

15.4z — native_mesh_maps compared a converted weathered group including artist-painted scratches against all four legacy channels, then changed wear, dirt, scale and seed and compared again. Frozen import corpus passed. Isolated or externally managed recipe groups still require separate conversion.

19.1o — 155/155 broad CTests passed before registration, then both recovery CTests passed. The full five-process --character run in work/native14/facial-recovery retained the sculpted head, visible and hidden projects, backup, EXRs and Cycles frames. A real Soft Clay stroke was still editable after reopening. First visibility toggle captured sparse offsets, basis plus offsets reconstructed all positions exactly. Snapshot and subsequent paint edits preserved the captured layer. No spare GPU or physical latency rig is available. Device loss and pen-to-display timing remain unverified.

17.3ad — Built Gu. All 14 Designer CTests passed. The foreground workspace pinned an output and retained a native cache hit after another branch changed, paused and resumed correctly. Profile tests counted native calls and verified scalar and vector parity. Unsupported node families and explicit unprofiled cancellation still use the reference path.

19.2g — Rebuilt Gu. All 14 designer_test cases passed, including colliding seeds and scale changes. Matched all pixels in five 2K and seven 1K runs. Full-size median fell from 240.38 to 215.63 ms, preview computation median 56.27 ms. See materials/NATIVE_BASELINE.md for the slower starting point compared with 19.2f and exclusions.

17.3ae — Built Gu. All 15 designer_test cases passed, including nine blend modes, six mask modes, transparent and HDR pixels, RGBA rearrangement, fused execution and exact preview parity. designer_groups, designer_paint, native_eval and native_raster passed.

17.3af — Rebuilt Gu. All 16 designer_test cases and 14 Designer CTests passed. A single native program evaluated sparse bundles, single-sided emission and roughness, signed heights, overrides, tint, a neutral absent normal and packed ORM. Per-node preview and fused results matched reference within 1e-6.

15.4aa — native_raster copied a nested sparse material bundle, refused duplicate opacity, regenerated local weather strength and used a single bundled roughness channel as a fill. native_designer and the frozen import corpus passed.

18.2q — Native Designer, graph, incremental and foreground workspace tests passed. Repeated dirty tile edits invalidate previews independently, filters sample only preceding layers and map replacements refresh the workspace.

17.3ag — Native evaluation, raster conversion and incremental suites passed with independent alpha, missing lower roles, mask, clipping, HDR scale and normal coverage.

15.4ab — Painted IOR, emission and normals matched reference pixels before and after reload. Independent selection, altered shader input refusal and frozen import suite passed.

18.2r — All 25 optional scalar and color Principled inputs passed publication, coverage, export independence and disconnect after reload. Foreground sparse job publication and the Cycles and EEVEE adapter suite passed. Vector and Boolean inputs require distinct adapters.

15.4ac — Native raster and immutable corpus passed, including altered weight rejection, range and energy, independent shader publication and artist link restoration. Unsupported socket types refuse conversion.

17.3ah — All 17 graph unit tests, group round trip, graph paint and 14 Designer CTests passed. Nine rectangular mappings matched the reference with clamping and wrapping to 1e-5. Spatial stages consume a full input field.

18.2s — 28 optional Principled routes passed live publication and restoration after reload, including tangent, subsurface radius and Thin Wall. Disconnect refused a fractional Boolean base without losing the connection.

15.4ad — Raster migration and immutable corpus passed with painted tangent, subsurface radius and Thin Wall pixels, typed base restoration and fractional Boolean refusal.

18.2t — Normal and coat publication, repeated connect, underlying bump order, geometry fallback and artist link restoration passed across reload. Cycles, EEVEE, live animation, asset and native evaluation suites passed. Layer normals composite in texture space before shader conversion.

15.4ae — Live normal and coat canvases retained coverage and upstream normal wiring, altered strength was rejected and immutable corpus passed. Refuse legacy DirectX textures with conflicting live shader and export conventions.

18.3n — All 31 optional channels passed fill and canvas creation, selection, packed format checks and duplicate refusal. Native Designer, raster, UI menu and both foreground export and inspection dialogs passed.

15.4af — Packed AO over white and authored AO matched legacy evaluation on single and sparse tiles before and after reload. Stale inputs refused on both paths. Native mesh maps, raster and evaluation passed.

19.1p — Seed 29103 passed four offline processes. Compared metadata and exact pixels before saving, after saving and after reopening compressed hidden and uncompressed current revisions. All 34 live shader images agreed within 1e-6. Four-stage Designer recovery also passed.

15.4ag — Native animation passed keys at frames 1 and 9 plus interpolated frame 6 in reverse order after reload. Matched legacy IOR range, painted emission strength, specular scalar, coat tint and opacity amount.

15.4ah — Different size 11×9 and 13×8 packed EXRs on 1001 and 1003 matched at 64 square after compressed reload. Missing tile rejected before allocation. Native raster, Designer and evaluation passed.

17.3ai — 18 Designer tests, group round trip, graph paint, native evaluation, raster and normal refresh passed. OpenGL and DirectX, meter scaling, wrap and clamp and 13 pixel AO matched reference within 1e-5.

17.3aj — 19 unit tests and 15 Designer CTests passed. Seventeen filter cases at 33×17 covered radius zero, color alpha, pixel and physical scaling, each slope mode, clamp and wrap. The extra separable buffer counts against the program budget.

17.3ak — 20 graph unit cases and 15 Designer CTests passed. All ten distortion variants matched at 1e-5 with and without wrapping, including signed displacement and a 16384 pixel vector warp.

17.3al — 21 graph tests and 15 Designer CTests passed. Seven mask operations matched reference at 1e-6 for uniform, random and sparse shapes on 33×17 with periodic and clipped edges.

17.3am — 22 graph tests and 15 Designer CTests passed. All labels, dtypes and selected regions matched exactly with four and eight neighbors, seam wrapping, empty masks and a seed on the upper boundary.

17.3an — 23 graph tests and 15 Designer CTests passed. Compared wrapped and unwrapped island outputs, seam crossings and empty labels. Random values matched exactly for adjacent labels above 2^24 and the maximum uint32 label.

17.3ao — 24 Designer cases and 15 CTests passed. All three histogram modes and both output ports matched exactly on flat and signed data with 2, 17 and 1024 bins.

17.3ap — 25 graph tests and 15 Designer CTests passed. All shape mask and distance outputs matched within 1e-5 for rotated, off-center and wrapped primitives, union, intersection and subtraction.

17.3aq — 26 unit cases and 15 Designer CTests passed. Seven placement recipes across wrapped and clamped edges, including randomized overlap, masking, weave direction and pattern sampling, matched all IDs exactly and other fields to 1e-5.

17.3ar — Initial 51×37 warped motif comparison exceeded 1e-5 with a peak 6.27e-5 near angular centers. Explicit quadrant reduction and fused float warp steps restored parity for all 58 profiles at 51×37 and 157×131 across four warp configurations. 27 unit cases and 15 Designer CTests passed.

17.3as — All 98 registered operations have native dispatch. Seven painterly stages matched reference pixels within 1e-5 with exact alpha on 1×21, 83×47 and 37×115 images. The frontend supplies seeded NumPy samples for compatibility. Shared orientation and stamping passed native_style, 28 Designer cases and 15 Designer CTests.

17.3at — 28 Designer tests passed including two native calls without profiling, one before cancellation and none after. The test suite and benchmark explicitly disable native_fields for reference comparisons. Group and paint tests passed.

15.4ai — Factory native_animation passed active actions plus two retimed NLA clips sharing one independent action. The original 15 curves stayed unchanged and opacity matched at six frames in reverse order after reload. Frozen import corpus passed. Active tweak mode remains refused.

15.4aj — A paint property driving another on the same material produced a dependency cycle. Refuse that case, implicit self expressions and unresolved targets. Simple keyed-frame expressions with a local custom property retained independent input and output paths and exactly tracked three frame changes after reload within 1e-6. native_animation and frozen import passed.

17.3au — The broad run passed 157/158. Four Oil components exceeded the existing 2e-6 threshold with peak 9.45e-6. Restored two-pass tensor rounding and matching axis trigonometry in Designer. integrations_style, 28 Designer tests and native_style then passed with unchanged tolerances.

15.4ak — Independent RGB and energy keys from zero to four matched legacy frames 9, 1 and 6 after reload. Existing baked constant colors use unit energy. native_animation, native_raster, four-process native_output_recovery and the frozen corpus passed.

15.4al — Native animation passed non-unit signed normal controls with fractional amount and interpolated frames after cold reload. Existing encoded channels retain their representation. Native raster, asset versioning and immutable import comparisons passed.

19.1q — Reproduced three shared output images and stale colors for both copy modes. Shared snapshot remapping now preserves recorded originals and independent live images. Three separate colors and single-user images passed after reload. Native asset, custom channel and sparse rollback tests passed.

19.1r — Reproduced transparent emission on Merge. Native copies now preserve 25% shader coverage and full export values across reload. Mixed live and export-only IOR stayed at 2 with 25% coverage and 2.5625 opaque respectively. Differing composites are locked as a pair, with further painting on new layers. Native flatten, custom, asset, raster and publish passed.

19.1s — Native flatten and animation passed. Unrelated material keys survive, opacity animation remains valid on hidden merge sources and animated visibility is refused before allocating images. Tested active actions, NLA strips and drivers.

18.2u — Core contrast, palette, edge, bands, grain and rake filters matched the reference on fractional coverage with Python filtering disabled. Regeneration at zero amount and empty input cleanup passed. 28 Designer tests, both style integration tests and 15 Designer CTests passed. The preceding wide run passed all 158 cases.

17.3av — Rebinding object and triplanar patterns on 1001 and 1003 matched known coordinates and normals. Deformation changed pigment. Repeated binds initially leaked an unused image, now only unshared generated inputs are retired. Missing UVs preserved existing planes and cold reopen matched both tiles exactly. native_patterns, native_surface_patterns and native_record passed. Binding samples covered centers without a Cycles margin.

18.3o — Isolated foreground native_ui drew the new commands on the shader-free patterned layer, without Python errors. Inspect and export dialogs passed cancellation and confirmation.

19.2h — Six isolated event runs passed pixel assertions on Vulkan. Median callback rates ranged from 111.83 to 210.38 per second. Worst p95 event to draw was 8.28 ms. See materials/NATIVE_BASELINE.md. Physical device timing remains unverified.

18.2v — All 16 shelf patterns produced varying signals within the low and high color range on a 128 px cube without shader nodes. An invalid sibling after coordinate generation left no new images or entries. At 32 px the sparse fur footprint missed the cube samples. Native surface bindings and layer commands also passed.

18.2w — library_motifs loaded a 32 px packed map set into a shader-free 64 px project. All four outputs matched before and after the asset was moved offline and the file reopened. Regeneration after a local metallic override reached 0.25.

18.2x — All 12 shelf masks matched reference alpha within 1e-5 on a rotated, mirrored and non-uniformly scaled cube. Selection was preserved without shader nodes. native_mesh_maps passed the existing sparse, world-space, UV and steel checks. The command consumes the existing geometry bake service or prebound packed maps.

18.2y — All four fields of brass, leather, stone, pottery and wood matched CPU references within 1e-5 on mirrored, rotated and scaled geometry. Group order, names and changes to base opacity passed without shader nodes. native_mesh_maps and generators_test also passed the steel and mask cases.

15.4am — Converted all five transformed core presets with changes to base roughness and second-layer opacity. Group role, layer identity and all four outputs matched within 1e-5. Native mesh map and frozen corpus tests passed.

18.3p1 — native_default passed with no shader. native_artist_live passed automatic UV creation and simulated 3D and 2D strokes with matching live coverage on a fresh profile. Split remaining work and record the paused 18.2z recipe scope.

18.3p2 — Built Gu. native_organize and native_layer passed including cycle and reference rejection. Foreground native_ui and native_artist_live passed pinned editor, mask, reselection, shader-free controls and export dialogs. Deletion refuses animated paint stacks.

18.3p3 — native_finish passed two resolutions, live height connection, fill, filter, stock steel, Cycles render and exact EXR comparison for five maps.

18.3p4 — Replaces the separate painting workspace from A1 after artist feedback. Start Painting keeps the workspace and editors unchanged. The Material Paint Workspace command, the editor header buttons and the Image Editor Layers popover are removed. Files saved with that workspace keep it as an ordinary one. One native list handles selection, visibility, names, masks and opacity. Selecting a fill keeps the last canvas visible in the Image Editor but blocks strokes on it. A 3D stroke on a fill or group offers a mask or a paint layer. All 42 native, paint stack and stylized CTests passed, plus foreground native_ui with every section open and native_artist_live. Drag reordering and a right-click palette are not implemented. Unregistered foreground tests that call the removed workspace command need porting in B1.

18.3p5a — One move rule now backs dragging, the arrows and Move to Group. It refuses a group in itself or its contents, locked layers or destinations, unchanged positions and moves that put an anchor's source after its consumer, before changing anything. Collapse state is a separate UI field on the item, outside paint cache keys and asset baselines. An edit that is undone can also restore the collapse state from that step. New CTest native_move covers order, nesting, refusals, undo, redo and reopen.

18.3p5b — Material Properties draws the stack with Blender's tree view, as Grease Pencil does. Layers and groups drag to reorder and nest. Collapse state survives save and reopen, and a dot marks a collapsed group that holds the selected layer. Row controls, double-click rename, the layer menu and the arrows remain. The old Python list is removed. Painting CTests: 46 of 47 passed. bl_material_library_ledger fails because launch_report.py imports material_pack, which 19.4b moved to tools/painting/phase_b. Foreground native_tree_live (two processes), native_ui and native_artist_live (two sessions) passed on a private virtual desktop with simulated input. The tree also drew in a menu, popover and panel opened from a timer. Physical mouse and pen input, a real double-click and dragging in a scrolled list are not tested.

19.4a — Fresh startup, native_default, native_finish, native_ui and native_artist_live passed without registering the old modules. Native batch, steel and shader channel controls are independent. Designer authoring, library panels, sculpt paint transfer, custom tile setup and delivery templates deferred to B.

19.4b — Removed the legacy stack, compositor, shader construction, registrations, obsolete sculpt callbacks and installed modules. 54/54 Phase A CTests passed, plus foreground native_ui and native_artist_live. Five-process full native_recovery passed. Native-only startup rejects old stack creation on existing legacy data. Phase B source references and 92 previous test registrations are tracked outside the runtime in tools/painting/phase_b. These are excluded from the Phase A count.

19.1t1 — Phase A complete. Two fresh Gu sessions with Developer Extras off and synthetic UI events passed new material, unwrap, 3D and 2D strokes, live output, pinned image, Ctrl-erase mask, two material selection, hidden layer, save and exact cold pixel and settings comparison. Reveal, new stroke, undo, redo and five EXR readbacks passed. Also clicked duplicate, delete, confirm, undo and redo in a factory window. native_save verified failed writes and retained revisions. Installed scripts match the checkout. See the artist guide and B1 inventory. No physical pen or device-loss claims.

## Part II — Harden and optimize native sculpt layers

Keep the existing C++ implementation in `mesh/sculpt_layers.cc`, `sculpt_undo.cc`
and `sculpt_layer_undo.hh`. Separate storage changes from evaluation changes so
geometry regressions can be isolated. Preserve sparse rest-space offsets and
Multires grid frames throughout.

### 24. Protect existing projects

- [ ] 24.1 Freeze mesh and Multires fixtures from the existing `_bp_sculpt_layers` IDProperty format. Record basis, sparse data, masks, order, groups, active layer, signed influences and evaluated geometry. Include replace layers and mixed paint projects. Reproduce the 19.2 timing baseline.
- [ ] 24.2 Reproduce the background reload crash with no undo stack. Guard missing undo state before brush lookup and capture. Verify a safe first stroke or an explicit refusal without mutation, and test foreground undo and redo separately.
- [ ] 24.3 Validate topology identity, index bounds, offset lengths, finite values, grid levels and references before applying data. On mismatch preserve the stored stack and current mesh, disable unsafe edits and offer recovery on a copy. Test equal vertex counts with changed connectivity.
- [ ] 24.4 Introduce typed, versioned Mesh DNA storage behind a native access API. Convert legacy stacks in memory, compare all layers and recomposed geometry, then save to a new file. Verify duplication, remapping, undo, old files, unknown versions and lossless rollback before retiring legacy writes.
- [ ] 24.5 Protect layered originals during Dyntopo, voxel remesh, subdivision and shape-key conversion. Test projected copies, Multires level switching, seams, masks, symmetry and detail preservation. Require explicit destructive bake and a verified undo.

### 25. Reduce work per sculpt edit

- [ ] 25.1 Profile capture, full composition, topology checks, PBVH updates, normals, undo allocation and redraw separately. Compare local strokes with full-layer sliders on sparse and dense stacks.
- [ ] 25.2 Track touched PBVH regions and affected sparse blocks. Recompute the necessary layer range for additive, replace, masked and grouped edits. Invalidate on topology or grid changes. Compare against full composition across randomized edits and undo.
- [ ] 25.3 Share unchanged blocks across undo revisions, measure copy-on-write costs and test lossless compression where memory savings justify it. Account for basis, masks, scratch buffers and history. Verify cancellation and memory pressure never discard authored detail.
- [ ] 25.4 Optimize influence dragging and visibility updates with bounded temporary storage. Commit one undo entry per gesture. Verify exact cancel, final precision, protected points, disconnected surfaces and Multires boundaries.

### 26. Qualify the combined system

- [ ] 26.1 Run 1M and 5M points with 1, 10 and 32 layers. Stress 10M and 20M where memory permits, reporting skips and peak usage. Target 60/30 FPS at 1M/5M for normal brushes, preview under 8 ms and visibility and redo under 100 ms. Measure picking through redraw and keep legacy regression under 5%.
- [ ] 26.2 Repeat the recovery matrix with both stacks active. Sculpt under painted masks, refresh dependent maps, undo across mode changes, save with hidden layers and reopen in a clean process. Verify paint pixels, original basis, individual layer contributions, combined geometry and final renders independently.
- [ ] 26.3 Publish measured limits, unresolved cases and recovery instructions. Complete the artist acceptance test on editable stylized and realistic projects with actual tablet input. Record untested devices explicitly.

## Recovery matrix for both parts

Use disposable copies and a separate process for each failure injection. Retain the
seed, operation log, last good checkpoint and first differing pixel, tile or vertex.
Never target an artist's working file.

| Scenario | Required evidence |
| --- | --- |
| Save, overwrite, Save As, compressed and uncompressed, quit and cold reopen | Exact committed source data and identities, editable hidden layers, matching current and previous backup revisions |
| Autosave and recovery, interruption during packing, writing or replacement | Last complete checkpoint opens independently. Report the recovery point and any later unsaved edits at risk |
| Disk full, denied write, missing external source, corrupt tile or malformed stack | Visible failure, preserved good copy and recoverable source data, no silent blank replacement |
| Undo, redo, cancel, duplicate, append, link, make local and alternate files | No cross-file state, unintended sharing, stale jobs or changes to unrelated sources |
| CPU-only, GPU reset, empty caches and missing asset library | Authored data survives. Identify unresolved external dependencies explicitly |

Start with `tests/python/sculpt_paint/stylized/stack_stress.py` and
`tests/python/sculpt_paint/sculpt_layer_stress.py`. Extend them with fresh-process
comparisons and register short deterministic cases in CTest. Keep large benchmarks
and interruption runs separate. Report skipped tests and unsupported configurations
alongside passes. Timings alone cannot qualify persistence.
