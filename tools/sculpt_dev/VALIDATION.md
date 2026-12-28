# Sculpt Dev validation · 15 December 2026

This is a development branch. The checklist tracks verified work. Some tools cover a subset of longer term goals.

## Installation

The Release build uses the pinned Linux libraries and the existing developer SDKs, with Cycles, sm_89 CUDA binaries, OptiX, XPBD CUDA and DLSS enabled. Both processes ran concurrently in background mode. Daily used ~/.config/blender/5.3/config and Sculpt Dev used the build's profile/config and profile/temp. The foreground development window loaded Soft Clay on factory startup. The old prototype was removed separately. Existing daily binaries and the original studies remain unchanged.

## Measurements

The benchmark uses a regular grid, a 0.11 radius on a four-unit surface and 43 explicit ray-cast samples per measured stroke after warmup. These are elapsed operator times per sample, and separate layer hide and show times in milliseconds. Visibility measurements include delta capture and the sculpt undo record. Timings exclude viewport display and real tablet input. Peak resident memory is process-wide. The benchmark must not be interpreted as viewport FPS.

| Points | Brush | ms/sample | Hide ms | Show ms | Peak MiB |
|---:|---|---:|---:|---:|---:|
| 100,489 | Soft Clay | 0.279 | 1.1 | 0.99 | 394 |
| 100,489 | Ribbon | 0.28 | 1.36 | 1.07 | 394 |
| 100,489 | Soft Tissue | 0.962 | 1.12 | 1.22 | 394 |
| 1,000,000 | Soft Clay | 0.437 | 14.06 | 7.48 | 1,340 |
| 1,000,000 | Ribbon | 0.441 | 10.44 | 8.0 | 1,340 |
| 1,000,000 | Soft Tissue | 6.675 | 18.42 | 14.15 | 1,340 |
| 4,999,696 | Soft Clay | 0.791 | 80.17 | 59.29 | 4,975 |
| 4,999,696 | Ribbon | 0.788 | 84.62 | 60.34 | 4,975 |
| 4,999,696 | Soft Tissue | 16.662 | 88.89 | 67.08 | 4,975 |
| 9,998,244 | Soft Clay | 0.984 | 160.9 | 124.28 | 9,580 |
| 9,998,244 | Ribbon | 0.858 | 161.12 | 131.85 | 9,580 |
| 9,998,244 | Soft Tissue | 27.413 | 172.83 | 146.2 | 9,580 |

These stress numbers come from the background run before dense connected clustering. The ten-million-point case is beyond the interactive acceptance range. It used swap on this workstation. Visibility includes residual capture, connectivity checks and undo. Normal mesh edits reuse the existing PBVH and tag changed leaves. Multires and deformed meshes can require a full refresh.

## Foreground measurements

The foreground probe sends a 30-event stroke through the window manager and records the next draw callback for the test region. It verifies the geometry changed. These measurements include event handling, picking and redraw submission. They exclude hardware input sampling, GPU completion and display scanout. They are latency samples, not sustained FPS guarantees. The wide brush run below followed the dense local constraint change.

| Points | Brush | Median ms | P95 ms | Undo ms | Redo ms |
|---:|---|---:|---:|---:|---:|
| 1,000,000 | Clay | 6.28 | 7.4 | 69.39 | 2.47 |
| 1,000,000 | Soft Clay | 2.79 | 3.34 | 58.6 | 2.34 |
| 1,000,000 | Ribbon | 6.07 | 7.05 | 55.04 | 2.37 |
| 1,000,000 | Soft Tissue | 18.22 | 25.1 | 58.1 | 2.55 |
| 4,999,696 | Clay | 10.48 | 11.35 | 400.83 | 12.48 |
| 4,999,696 | Soft Clay | 9.28 | 10.51 | 309.09 | 13.23 |
| 4,999,696 | Ribbon | 9.97 | 10.85 | 307.51 | 13.18 |
| 4,999,696 | Soft Tissue | 60.32 | 85.24 | 309.51 | 13.01 |

Legacy factory comparison used nine timed strokes per brush after warmup. Daily and Dev had matching peak height and integrated displacement on Clay, Draw and Inflate. The median time difference was under 1.2% on this fixture. The script is in legacy.py.

## Limits

- **Physical tablet verification is pending.** Scripted tilt, pressure and timing tests passed. Foreground mouse simulation at 100% and 165% UI scale exercised guides, Escape, replay, coordinated paint undo, layer visibility and Multires.
- The guide models one cross-section on a flat sampled plane. Actual masked surface displacement, texture and local physics can differ. The replay buffer is tied to a single native undo entry and a matching view.
- CPU constraints are local to the footprint. A dense patch can use a reduced surface of connected clusters. Self-contact uses full-resolution triangles. Five-million-point physics and large undo operations can exceed a frame budget.
- Mesh array payload displayed by the layer controls excludes undo storage and allocator overhead. Visibility is a discrete change. A new stack records connectivity. Older projects acquire a signature on first edit. Changes outside supported paths can still invalidate correspondence.
- Subdivision of additive Multires stacks transports each channel separately. The full-strength comparison against an independently subdivided control differed by at most 0.00035 model units on the test fixture. Transfer onto arbitrary unrelated Multires layouts is outside this workflow.
- Combined paint uses non-fill byte coverage on regular meshes and commits at stroke end. Pack dirty images before saving. UV overlap shares pixels. Guide, stroke and transfer tests do not guarantee that all user materials, rigs or meshes will behave identically.
- Sunstone and Sienna adapt the original portraits and preserve separate editable copies. Palm is a brush fixture. Visual review of individual strokes still benefits from artist feedback.

## Verified cases

- **1.4** Scripted mouse and pressure ramps produced different Ribbon strokes. The same ramp repeated within 1e-5.

- **1.5** Flat, masked, ridged, separated sheet and sphere fixtures exercised deposition, smoothing, protection and transfer.

- **1.10** Mesh and Multires monkey fixtures changed under Crease and Tissue. Dyntopo retained a finite displaced surface after returning to Mesh.

- **2.6** Halving the Ribbon replay spacing changed its integrated relief by less than ten percent.

- **3.12** Inverted Chisel Cut produced positive relief on the flat fixture.

- **3.13** Synthetic stroke events carry pressure, time and tilt. The pressure ramp changed output, with physical tilt validation still open.

- **4.2** Edge Aware softened the relief fixture with smaller normal shifts than Volume Smooth at their shipped settings.

- **4.6** Directional Smooth modified both positive and negative relief on the test ridges.

- **4.7** Planar Polish reduced the ridged fixture in the replay.

- **7.1** The mesh stack persisted with no shape keys. The first regular mesh layer captured its rest coordinates.

- **7.3** Hiding every layer restored the starting points exactly. Showing both restored the sculpted composite.

- **7.5** Successive native strokes on separate active layers survived visibility changes and reopening.

- **7.6** Duplicating and replacing preserved the shape, then negative additive influence canceled the original relief.

- **7.7** A point mask restricted relief to the right half of the grid. Clearing coverage restored both halves.

- **7.9** Merge Down preserved the visible result. Baking removed the stack and retained the composite.

- **7.10** Erase Masked removed the right half of the relief and left the left side intact.

- **7.11** Two X reflections on a symmetric UV sphere restored the original stroke within 1e-6.

- **7.12** The converted mesh had a basis and one relative key with value one. The source retained its independent stack.

- **7.14** The fast path reused the sculpt tree. Visibility on the five-million-point fixture took less than 80 ms with undo.

- **7.16** The stack test saved, reopened, merged and baked the visible composite within 1e-6.

- **8.1** The two-level Multires fixture stored tangent grid displacements. Hiding and restoring a layer matched evaluated samples within 2e-5.

- **9.4** Soft Tissue on the protected plane formed both an indentation and a raised rim.

- **9.5** Flesh Grab produced lateral motion without moving protected points.

- **9.6** Compress produced finite signed displacement and respected the protected half.

- **9.7** Gather moved points in-plane and preserved the mask.

- **9.8** Fold raised a crease while keeping the masked region fixed.

- **9.9** Stretch changed the surface tangentially and preserved the mask.

- **9.10** Settle moved the unmasked surface under the projected down direction.

- **9.11** Contact ignored the unselected target, responded to the selected target and left that target unchanged.

- **10.1** Ribbon produced matching Y-mirror passes on the grid within 2e-5.

- **11.1** Muscle changed 3,430 points on the Sienna brow stroke.

- **11.2** Fat Pad changed 2,100 points on the Sunstone cheek stroke.

- **11.4** Wrinkle produced signed relief on the masked grid and changed 911 points on Sienna.

- **12.1** Ridge and cavity masks selected separate regions on the relief fixture.

- **12.10** Combining the saved ridge mask by maximum retained the ridges. Replacing with the saved mask recovered the original values exactly.

- **13.3** The packed floating-point relief image retained a 0.1-unit test displacement.

- **13.6** The sculpt mask transferred into the active paint layer mask with expected alpha.

- **13.7** Composite paint coverage produced full sculpt protection on the test grid.

- **15.5** Legacy Clay retained its standard profile and remained available alongside the custom assets.

- **17.3** Each study has independent Original forms and Native strokes groups. Toggling the latter twice restored the saved mesh within 1e-6.

- **17.8** Sunstone reopened with three editable paint layers and Sienna with four.

- **17.9** Both study copies rendered as textured portraits and separate clay inspection images.

- **18.1** The integrated native sculpt test passed alongside the existing sculpt suite.

- **18.2** The 31-case selection passed, including texture, paint stack, remesh and eight tetrahedral soft-body cases.

- **18.6** Neither installation exposed the retired prototype in its startup scripts.

- **18.8** Logged the benchmark method, measured times, implementation limits and verification coverage.

- **3.4** Fast Ribbon samples attenuated more than the same path at 30 ms per step in test_dynamics.

- **3.5** Entry and exit taper reduced displacement at their respective ends of the same line.

- **3.6** Alternating jitter produced different geometry with heading smoothing at 0.9.

- **3.7** Simulated tilt changed orientation and reduced footprint area with tilt aspect enabled.

- **3.9** test_dynamics checked stationary taps and repeated holds.

- **3.10** Skipping the middle of a path left the central strip untouched.

- **3.11** All four Shift overrides modified relief and returned to Ribbon.

- **4.1** test_forms compared one and four weighted passes and full detail protection.

- **4.5** Surface Relax changed relief and worked as a temporary Shift brush.

- **4.8** Boundary protection left the open edge stationary. The unrestricted control moved it.

- **4.9** Edge, directional, relax and volume presets each passed the Shift replay.

- **4.10** Two independent Volume Smooth replays matched within 1e-6.

- **5.1** Soft Clay, Clay Buildup, Crisp Strips and Thumb Smear each displaced the relief fixture.

- **5.2** Round Draw and Fine Incision changed relief with peak displacement 0.262 and 0.152.

- **5.3** Changing Sculpt Crease shoulder from zero to one changed the displacement field.

- **5.5** Form Inflate displaced relief by up to 0.110 units.

- **5.6** Surface Flatten, Plane Scrape and Hollow Fill each changed the relief geometry.

- **5.8** Elastic Move and Surface Move each displaced the native replay surface.

- **8.3** Subdivided basis and per-layer grids using Multires tangent conversions. Masked composition matched a native control within 0.0002 units and full strength within 0.0005.

- **8.8** Grid transfer carried two displacement channels and a half-strength mask from level two to three.

- **9.13** Stretch differed between zero and full anisotropy on the same stroke.

- **9.14** Soft Tissue on the second Multires layer could be hidden separately after subdivision and restored after reopening.

- **10.3** Chisel Cut, Soft Bevel and Edge Define displaced relief in test_forms.

- **10.4** Hair Clump, Hair Groove and Ribbon each produced distinct peak displacement on the relief fixture.

- **10.5** Stylized Fold produced a 0.126 peak in test_forms.

- **10.7** Rake, bristle and broken footprints each reduced integrated Ribbon displacement without erasing it.

- **11.3** Skin Tension modified the relief fixture with a 0.038 peak.

- **11.5** Wrinkle branching at 0.9 differed from the unbranched control.

- **11.7** Fine Grain produced shallow measurable displacement on relief.

- **12.2** Reversing the facing vector switched the entire planar mask from one to zero.

- **12.4** A selected offset surface produced median proximity between 0.45 and 0.55.

- **12.5** test_surface checked material, four face-set points, connectivity and geodesic distance.

- **12.8** Growth expanded a seed to five points, erosion restored one and feathering softened it.

- **13.1** test_maps generated four geometry maps on the paint stack.

- **13.5** Cavity and wear were included in packed two-tile map generation.

- **13.8** Height only displaced vertices in the intended tile and material slot.

- **13.9** Padding expanded two pixels without wrapping to the opposite border.

- **13.10** Stale map export was rejected after geometry changed.

- **13.11** Refreshing kept the existing image references.

- **13.14** Four packed maps with two tiles each exported eight EXRs.

- **15.3** Three procedural tip patterns were exercised with native brush strokes.

- **1.1** SculptPaintStroke::test_start begins the native undo step. update_step dispatches symmetry and PBVH work before flush_update_step. done restores canceled tetrahedral edits, closes completed undo and refreshes the viewport. The foreground tests exercise Escape, undo and redo.

- **1.2** clay_surface.cc integrates front-facing face areas for plane height and normal with separate radii. Its angular ramp suppresses back surfaces. clay.cc applies the transformed brush on Mesh, Grids and BMesh nodes.

- **1.3** BrushSculptSettings is stored on the brush. The factory library generator copies Essentials and assigns profiles. test_library activates every added asset and checks that original Clay uses STANDARD.

- **2.3** Triangle and quad area accumulation in clay_surface.cc was exercised by native mesh, grid and BMesh strokes.

- **2.5** test_grids and test_dyntopo exercised separate grid and BMesh neighborhoods in addition to the mesh relief tests.

- **2.7** Three patterned footprints passed test_dynamics with simulated tilt and pressure.

- **2.12** Clay dispatches per-node computations with thread-local storage for each PBVH backend. Native and advanced suites passed under UBSan.

- **3.8** Ribbon replay at 0.06 and 0.12 radius spacing passed the 10% integrated variation bound.

- **4.3** Closed icosphere volume drift fell from 0.0499% to 0.000019% with correction over three passes.

- **9.2** Closed-surface fixture used a linear mask transition. All fully pinned vertices remained bitwise unchanged after three tissue passes.

- **9.3** Four local stretch and bend iterations with volume redistribution kept measured Soft Tissue volume drift at 0.033% over three passes.

- **9.15** Material output clamps each particle delta to one quarter radius per dab and rejects nonfinite lengths. Three successive tissue strokes passed the closed mesh displacement and volume bounds.

- **10.2** Planar Polish ran on the relief fixture through the sampled-plane brush path.

- **11.9** Four weighted passes with detail preservation produced a different result from four ordinary passes while fully protected boundaries remained fixed.

- **14.1** Symmetrize, destructive Multires operators, voxel replacement and Dyntopo can invalidate correspondence. Source guards plus the winding-change test prevent applying offsets to changed topology. Bake preserves current geometry.

- **14.7** Voxel copy retained the Sample attribute and sculpt stack. Temporary channel attributes are checked for collisions before projection.

- **14.10** test_topology checked the point-domain Sculpt Transfer Error metric. The largest distance was 0.0476 voxels on the sphere and the rejection threshold is two voxels.

- **14.13** test_isolation checks disconnected sheets and rejects motion on the disconnected surface.

- **2.4** Sampled planes use angular rejection and distance based smoothing. Alternating jitter and crossed and reversing Ribbon strokes passed numerical replay checks.

- **2.11** Ridge and cavity use incident edge directions against normals with valence normalization. The relief test found disjoint positive responses.

- **6.2** The active guide projects the simulated tilt into the sampled plane and orients its axes by the current heading. Hair Clump ran with guides enabled in foreground.

- **6.4** The guide draws every valid mirror pass from the primary frame. Mirrored Ribbon geometry agreed within 2e-5 and the foreground grid test ran with guides enabled.

- **6.5** Guide ring opacity uses sampled tip distances, hardness and the brush curve. This is a planar falloff preview before masking and texture factors.

- **6.9** Input is retained only with the sculpt undo step. Up to 4096 samples include local coordinates, pressure, tilt and gain. Replay passed with pen input.

- **6.10** Changing object transform or active brush canceled replay and left coordinates unchanged. The guard also compares viewport matrices and dimensions.

- **6.11** Guided and unguided Ribbon replay were bit-identical. Foreground Hair Clump canceled and undid cleanly with guides on.

- **7.2** Sorted sparse channels use block capture and changed positions are compacted into consecutive runs for undo. A two-layer 4225 point fixture used 64684 bytes of array payload.

- **7.15** The layer panel reports basis, mask and sparse channel payload in MiB. The stack test checks array lengths and payload against dense storage.

- **8.2** Level one visibility changes restored the full level three evaluated surface within 2e-5.

- **8.4** test_grid_refine switched sculpt levels from three to one and back with a layered surface.

- **8.9** After synchronizing Multires data the smoothing test checked exact equality on all four borders of every 5 by 5 grid.

- **8.10** Saved and reopened a subdivided masked stack. Foreground undo, redo and a second undo preserved all grid offsets exactly.

- **12.6** Paint coverage and sculpt masks round trip in test_masks_and_paint, with tile and slot restrictions checked by test_maps.

- **12.12** The Mask menu exposes geometric sources and saved point masks in VIEW3D_MT_surface_mask. Native mask storage, recall and deletion passed.

- **16.2** Material strokes gather vertices and faces only from nodes intersecting the brush on mesh, Multires and BMesh. Disconnected-sheet and masked strokes passed.

- **16.4** Clay uses per-thread scratch vectors and node-local arrays on the three tested backends.

- **16.5** Local material deformation updates changed PBVH bounds and tags affected nodes. The foreground cancellation and undo suite passed.

- **16.9** Repeated simulated pen strokes and repeated weighted smoothing produced the same positions within the numerical test tolerances.

- **5.4** Pinch Edge moved only the front sheet. The disconnected sheet 0.04 units behind it was unchanged.

- **5.10** Brow, cheek and smile strokes were run at portrait scale and reviewed on the Sunstone and Sienna renders.

- **9.16** Foreground Soft Tissue at one million points fell from 48.12 ms to 18.22 ms median with connected clusters. Retain the CPU solver to share native deformation, undo and mask semantics. Five million point physics remains expensive.

- **10.8** Reviewed Sunstone front with shaped fringe, stylized folds, smile creases and cheek transitions. The finish remains editable on separate objects.

- **11.6** The jittered three-dimensional pore field is anchored in object coordinates and sampled on the surface without UV seams. The temporal detail pass changed 187 points on Sienna.

- **11.8** Micro Polish moved 486 points at the palm knuckle. Its two passes use edge, volume and boundary protection.

- **11.11** Reopened both portrait projects and the seven-layer hand. The palm retained its exact saved coordinates.

- **12.7** Point attributes and vertex groups can supply simulation weights. test_thin read Stiffness weights of 0.75 on the back sheet and zero elsewhere. test_surface read Compliance.

- **14.2** Coarse Areas returned 0.5 for a grid with 0.125 edge length and 0.25 reference distance.

- **14.3** test_adaptive retained all original points and split only eligible edges inside the unprotected strip.

- **14.4** All 140 new points had mirrored counterparts and none lay on the open border.

- **14.9** Transferred two layer channels and coverage across Multires subdivision and compared with unlayered control copies. Arbitrary unrelated grid layouts remain unsupported.

- **14.11** Show Transfer Error uses the point error metric through the native mask overlay. test_adaptive read it on the new object and then toggled the layer.

- **15.2** Generated 256 square shaded previews from actual strokes. Every non-mask preview required measurable geometry movement. The mask preview reads its coverage.

- **15.7** The generator verified every asset catalog ID after library write and reload. Six presets share the existing Anatomy, Detail and Stylized categories.

- **15.8** The replay menu is limited to form brushes. The paint slider is limited to eligible mesh paint layers. Grid layers expose mask and smoothing tools without incompatible mesh-copy controls.

- **15.11** Named assets explain specific uses for palm creases, tendon, eyelid, hair and silhouette work. The native operators include descriptions for paint flow, replay and copy controls.

- **16.1** viewport.py measures simulated input injection through the next region POST_PIXEL callback on a fixed path and verifies geometry actually moved. It excludes device sampling and monitor scanout.

- **16.6** Current background peak RSS was 1340 MiB at one million points and 4975 MiB at five million. Undo records account for changed runs, recording samples and coverage bytes. Foreground redo stayed below 16 ms through five million.

- **16.8** Keep dense local solves on CPU for this release. The measured one million point target is met, and GPU readback, grid seams and determinism require separate validation before enabling an accelerator.

- **16.10** All three brush families completed 43-sample strokes on 9998244 points with finite results. Process peak reached 9580 MiB. Layer visibility exceeded 100 ms at this stress size.

- **17.2** The gallery retains original forms in the sculpt stacks, plus brows, cheeks and a hand with a separately shaped thenar mass.

- **17.4** Reopened the face studies with active paint stacks and reviewed front and three-quarter views after additional eyelid and cheek work.

- **17.5** Applied Hair Clump, Hair Groove and Hair Rake on both fringe pieces, two Stylized Fold passes on the cape and a Chisel Cut on the brooch.

- **17.6** Soft Tissue shaped the malar transition and the palm heel. Each pass changed coordinates and remained a separate layer.

- **17.7** Skin Pores, Wrinkle and Lid Fold made measurable small-scale changes on Sienna. Palm Crease and Micro Polish were checked on the hand.

- **18.3** Soft Clay and Ribbon medians were 2.79 and 6.07 ms at one million and 9.28 and 9.97 ms at five million. Soft Tissue was 18.22 ms at one million and 60.32 ms at five million. The 30 FPS physics target applies at one million.

- **18.5** Factory comparisons loaded both separate executables. Clay, Draw and Inflate had identical measured peak and volume, with respective daily versus Dev medians of 67.46 vs 66.70, 57.74 vs 57.85 and 55.48 vs 55.81 ms.

- **5.7** Form Grab translated a raised ridge sideways by more than 0.1 units while retaining its individual vertex heights within 2e-6.

- **8.7** Sculpted Wrinkle at level three and Soft Clay at level one on independent layers. Hiding the coarse pass restored the detailed surface within 3e-5. Showing it restored the shaped result.

## 20. Primary sculpt shelf · 15 December 2026

- **20.1–20.2** Verified the inventory against the 50 installed assets. Captured direct strokes on build a214063d37af and repeated them with pressure and tilt, a curved surface for grabs, a selected contact target and point weights for Soft Mask. Silhouette Grab needs a directional start on the curved surface. Every fixture produced a measurable change. The reference includes the asset file SHA-256 and per-point output for each original name.
- **20.3–20.4** The picker matched all 50 pre-change results within 1e-6 absolute and 1e-5 relative tolerance, with an unchanged library digest. The regression test also compares direct and picker activation on the same build. Reproduce the cross-build comparison with `-b --factory-startup --python-exit-code 1 -P tests/python/sculpt_paint/sculpt_families.py -- capture /tmp/reference.npz` on the reference executable and replace `capture` with `picker` on the candidate.
- **20.5–20.6** Tested all six Shift choices, mask smoothing, M toggling and previous brush restoration. Foreground input verified deferred selection after cancelling a stroke, replay, coordinated paint undo, layer visibility and Multires undo/redo. The pre-change file opened on Palm Crease in the original shelf. Enabling primary brushes retained Palm Crease. A saved local copy retained strength and Micro Polish after reload. Original library paths remain available for saved shortcuts and favorites. Individual user keymaps and favorites were not edited.
- **20.7** Daily Release passed all 33 tests in `tools/sculpt_dev/test` and seven brush asset tests. The foreground factory session started on Soft Clay. Pointer clicks selected brushes at 100% and 160% scale in a 1350 × 780 window, with ten columns and five columns respectively. Searching for Ribbon activated it. Sunstone, Sienna, the fringe pieces, cape, brooch and seven-layer palm passed through the picker with temporary output directories. Fixed an unescaped gallery link that prevented the hand fixture from importing its helpers.
- **Hardware** Pressure and tilt were simulated. Physical pen pressure, tilt, lift and Shift on a real tablet remain unverified.

Foreground event dispatch to viewport draw, in milliseconds, using `viewport.py -- 1000 2236`. Each row includes 30 movement events. The timing includes redraw and can vary with display load.

| Points | Brush | Median | 95th percentile | Redo |
| ---: | --- | ---: | ---: | ---: |
| 1,000,000 | Clay (Essentials) | 5.43 | 6.88 | 2.99 |
| 1,000,000 | Soft Clay | 4.27 | 5.26 | 3.02 |
| 1,000,000 | Ribbon | 4.67 | 7.01 | 3.90 |
| 1,000,000 | Soft Tissue | 27.11 | 39.29 | 4.67 |
| 4,999,696 | Clay (Essentials) | 11.78 | 13.38 | 23.27 |
| 4,999,696 | Soft Clay | 10.68 | 11.97 | 16.71 |
| 4,999,696 | Ribbon | 23.19 | 25.07 | 20.66 |
| 4,999,696 | Soft Tissue | 14.52 | 18.62 | 21.48 |

Median timings met the frame budgets at the target densities. Soft Tissue exceeded 33.3 ms at the 95th percentile at one million points. The faster five-million-point Soft Tissue result is a single measurement and should not be used to predict scaling. Undo at five million took 311–458 ms. Background layer visibility changes in `benchmark.py` took 9–18 ms at one million points and 53–85 ms at five million.

The separate Sculpt Dev build and daily build ran `legacy.py` with four threads. Median stroke times in milliseconds were 66.21 / 64.53 for Clay, 55.44 / 54.31 for Draw and 53.37 / 51.01 for Inflate. Integrated displacement matched for all three and peak differences were below 1e-8.

## 21. Standard sculpt library · 15 December 2026

- **21.1** Replaced the compact shelf with the native mesh sculpt shelf. The installed Gu file exposes ten public brushes under one catalog, each with a different 256 × 256 shaded relief illustration. The original modes remain loadable by name. The stock Essentials file was unchanged.
- Clicked the Gu tab in the daily build, selected Soft Tissue from its thumbnail and inspected the Variants menu. Verified All shows the ten tiles alongside stock brushes. The old file opened on Palm Crease and switched to Ribbon and Clay. The local-copy and reload tests passed. The preferences migration at file subversion 503.32 removes the retired Gu subcategory tabs and enables the combined tab.
- The 50 stroke and mask results matched the pre-consolidation fixture within the original tolerances. The library digest changed with the new catalog and previews, so this cross-build check compared the point arrays. The regular regression suite passed 33/33. Foreground M toggle, cancellation, deferred switching, replay, coordinated paint undo, layer visibility and Multires checks passed.

## 22. Enhanced MatCap

22.1. RTX 4070, Linux, factory session, 1200 × 900 window. Run with
`BP_TEST_MATCAP=clay_studio.exr blender --factory-startup --enable-event-simulate -p 0 0 1200 900 -P tools/sculpt_dev/viewport.py -- 1000 2236`.
The original installed daily build (b3e9d338931e, modified) measured these three
Clay stroke runs in ms from simulated input to POST_PIXEL, including redraw.
These are latency measurements, not displayed FPS.

| Grid points | Median | 95th percentile |
| --- | --- | --- |
| 1,000,000 | 5.40, 5.76, 5.34 | 6.46, 6.55, 5.99 |
| 4,999,696 | 19.44, 18.13, 18.21 | 22.21, 20.62, 21.05 |

Capture a sphere and subdivided Suzanne using
`blender --factory-startup -p 0 0 1000 800 -P tools/sculpt_dev/matcap_view.py -- /tmp/stock clay_studio.exr metal_bronze.exr`.
OpenGL stills test appearance. They do not measure interactive sculpt shadows.

22.2. Generated both layered half-float EXRs twice with identical SHA-256
results using the bundled Python with NumPy and oiiotool on PATH. OpenImageIO
idiff confirmed both installed maps matched. Captured 16 views with the
two new maps. Grey shares the brown lighting's linear Rec.709 luminance.
Use Single Color white and Specular Lighting for the intended appearance.
The original clay_brown.exr and the sculpting default remain unchanged.

22.3. The live probe placed a cube outside the camera above a grid. The center
sample fell from 0.467 to 0.239 with a shadow and recovered to 0.463 when
the light moved. Mesh, Multires and Dyntopo all passed. In the integrated
build, with BP_TEST_ENHANCED=1, three Clay strokes at 1M points had median
latencies of 5.48, 6.92 and 4.99 ms. At 5M the results were 20.53, 18.37
and 18.28 ms. These are within the 16.7 and 33.3 ms interaction budgets.
The shadow map uses a 1024 square depth texture while moving and 2048 at
rest. Only the first temporal sample redraws it.

22.4. Factory defaults, separate viewport settings, the unchanged scene
light and save/reopen passed in bl_sculpt_matcap_settings. Older files
initially loaded a zero vector. Shared scene and viewport loading now
restores the default direction. Run tools/sculpt_dev/matcap_live.py in a
factory foreground session with --enable-event-simulate to check shadows
without using the image-render path.

22.5. Workbench now requests CPU images for the array texture. This skips
two redundant 512 × 512 packed 32-bit textures per layered clay map, or
2 MiB of texel storage by format calculation. Driver allocation and first
selection latency were not profiled separately. OpenImageIO idiff found
31 of 32 standard captures pixel-identical to the earlier build. On the first
clay_studio head capture, the maximum difference was 4/255 and the mean
absolute difference 0.000035. No repeatable issue warranted changing the
stock MatCap filter. Cavity and curvature stay separately adjustable.
For the portrait comparison use Single Color white, Specular Lighting,
Shadow 0.62, Cavity Both and curvature ridge/valley 0.45/0.75.

22.6. Interactive results on the RTX 4070, measured as the median of the
three run medians in milliseconds. Use the same command as 22.1, adding
BP_TEST_ENHANCED=1 for the second mode. Navigation measures input to
POST_PIXEL for 12 events per run. These figures include normal timing
variation and must not be interpreted as GPU throughput.

| Points | Enhanced | Clay | Orbit | Zoom |
| --- | --- | --- | --- | --- |
| 1M | Off | 5.07 | 7.55 | 7.03 |
| 1M | On | 5.48 | 8.68 | 7.03 |
| 5M | Off | 18.85 | 7.24 | 3.20 |
| 5M | On | 18.37 | 9.30 | 4.54 |

The largest change in the disabled stroke median relative to 22.1 was
+3.5% at 5M points. Worst enhanced stroke p95 was 7.52 ms at 1M and
24.02 ms at 5M. Simulated strokes moved vertices and undo/redo succeeded.
No physical tablet, separate GPU timing breakdown or direct monitor FPS
measurement was available.

OpenGL passed 19/19 Workbench tests and Vulkan passed 20/20.
The sculpt/Multires group passed 14/15 initially. bl_sculpt_advanced
compared brush arrays for exact equality with a maximum difference of
2.38e-7. It passed both single-threaded and on the unchanged CTest rerun.
The Vulkan live test verified shadow direction during a half-turn, hidden
faces, all cavity combinations, X-Ray, MatCap flip and three sculpt backends.
The original Sienna study loaded with the expected direction and enhancement
off. Paired Workbench renders and a 60-frame orbit show the result.
Forced OpenGL foreground sessions timed out before reaching the test
script, including an X11 retry. The OpenGL background portrait renders
with enhanced shading and cavity completed. Live OpenGL behavior remains
unverified.

## 23.1a Clay reference benchmark

Gu 5.3.1 Release on `gu`, build `4cff72350886`, six background threads.
The [capture guide](CLAY_BENCHMARK.md) describes the input paths and units.
[Geometry CSV](clay_baseline.csv) records the trial at median volume for
each of 168 preset and gesture combinations. Five trials per combination
produced 840 runs on 193 × 193 grids. Center height varied by less than
0.0000001 between repeats. These measurements use explicit dabs, including
the two original Essentials presets and four Gu presets.

| Measurement | Gu Clay | Gu Clay Buildup |
| --- | ---: | ---: |
| Single-pass center height | 0.07489 | 0.09456 |
| Single-pass projected volume | 0.06780 | 0.14074 |
| Width at half height | 0.38535 | 0.59983 |
| Width retained at 25% pressure | 85.7% | 99.3% |
| Height retained at 25% pressure | 31.0% | 29.2% |
| Return pass / single height | 1.87× | 1.99× |
| Three-pass scrub / single height | 2.70× | 2.98× |
| Three separate passes / single height | 2.68× | 2.98× |
| Valley / ridge displacement | 2.79× | 2.28× |
| Tap and stationary one-second hold, both | 0.00616 | 0.00365 |

The 84 additional trials changed grid density, radius, spacing and the
second sheet. Single-pass volume range divided by minimum at 2%, 4% and
8% spacing was 2.16% for Clay and 1.53% for Clay Buildup. Doubling the
grid intervals changed the single-pass volume by less than 0.1% for each.

**Nearby surfaces.** A disconnected, parallel, same-facing sheet 0.04 units
behind the target stayed completely fixed with the two Gu defaults. The
front stroke lost 44.2% and 47.2% of its center height, respectively, at
radius 0.32. The result repeated on 385 × 385 grids. Reversing the rear
normals or moving the rear sheet one unit away restored the isolated
height within 0.01%. This points to the planes sampled in
`clay_surface.cc` before topology masking in `clay.cc`. Both Essentials
controls have topology automasking disabled and moved the rear sheet.
No brush code or defaults changed.

**Inputs.** Both Gu defaults enable strength pressure and disable radius
and offset pressure. The available Nomad installation's saved global
settings enable linear radius and intensity pressure. Per-tool overrides,
physical pen response and the actual stroke geometry in Nomad and ZBrush
remain unverified. No matched external captures were available.

**Foreground.** Simulated motion to the first viewport POST_PIXEL draw
in a 1200 × 900 factory window with a 38 px diameter. Each of three trials
used 30 motion events, then undo, redo and a checked reset to the original
flat surface. The table gives the median of trial medians and the largest
trial p95 in milliseconds. These timings exclude hardware input and scanout.

| Points | Brush | Median ms | Worst p95 ms |
| ---: | --- | ---: | ---: |
| 1,000,000 | Gu Clay | 5.42 | 6.89 |
| 1,000,000 | Gu Clay Buildup | 5.40 | 6.78 |
| 4,999,696 | Gu Clay | 19.28 | 22.90 |
| 4,999,696 | Gu Clay Buildup | 16.73 | 21.30 |

**Verification.** Both presets moved finite geometry on separate copies
of Sienna's cheek and Palm. Peak local 3D movement was 0.01627 and
0.04297 on Sienna and 0.02804 and 0.06727 on Palm. All 168 grid results
were remeasured from stored coordinates. Eight Gu control pairs exported
as transformed, triangulated OBJs reproduced all metrics within 3e-8.
Nine Python benchmark tests and CTest's `bl_sculpt_native`,
`bl_sculpt_families`, `bl_sculpt_advanced` and `bl_sculpt_brushes` passed.

## 23.2 Clay pressure and tablet dynamics

**Nomad reference (23.1b).** Recorded four Wacom CTL-4100 strokes in
Nomad Sculpt 2.13 on the flat 193 × 193 fixture. All 36,864 quad cells
and the border matched the original grid, which served as the rest surface.
The screenshot showed a 90 px hover radius over a 706 px square, or
0.510 units. Gu used 0.513 after rounding to whole pixels.

Normalized the 1,719 samples (including lifts) by 4,095 and mapped pen
positions through the tablet's clipped active area. Replayed each stroke
on a fresh grid to keep wider strokes from touching. Pressure and time were
interpolated by distance at 4% of the current diameter. Using the fixed
hover diameter for spacing instead gave the same width growth to one
decimal place. These explicit dabs from recorded physical input leave
live Gu tablet latency and application-specific filtering unmeasured.

| Stroke | Raw pressure | Nomad width | Gu width before | Gu width now | Nomad height | Gu height now |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Light, partial | 20.7% | 0.3013 | 0.5246 | 0.2939 | 0.01141 | 0.01069 |
| Medium | 33.2% | 0.3624 | 0.5425 | 0.3625 | 0.01620 | 0.01601 |
| Firm | 60.2% | 0.4963 | 0.5774 | 0.4941 | 0.02954 | 0.02958 |
| Varying pressure | 70.3% | 0.5407 | 0.5875 | 0.5091 | 0.03337 | 0.03237 |

Values are medians over 73 sections from X = −0.75 to 0.75. Width is the
interpolated span at half the local peak height. The first stroke began
before recording and ran along the tablet's clipping boundary. Only its
25 sections from X = 0 to 0.50 are included. Medium and firm averaged
1.25 and 1.30 units per second in the measured interval. The slower fourth
stroke rose and fell in pressure. This is one calibration take with unknown
Nomad intensity.

**Gu defaults.** Soft Clay now starts at strength 0.13, previously 0.38.
Radius affects the plane offset too, so a separate strength curve keeps
light marks visible. Medium-to-firm width growth went from 6.4% to 36.3%
against Nomad's 36.9%. Height rose 84.8% against 82.3%. Width at 75% height
still retains about 64% of the half-height width against Nomad's 77–78%.
Tip shape remains in 23.4.

Clay Buildup keeps strength 0.52 and a higher size floor. Medium and
firm widths changed from 0.9544 and 0.9587 to 0.6226 and 0.8068. This
preserves a broad strip while allowing a 29.6% width increase. No ZBrush
capture was available. All 50 other Gu presets matched their pre-change
stroke samples within the family suite tolerance.

**Verification.** All 38 tests in `tools/sculpt_dev/test` passed, along
with the nine Python [benchmark](CLAY_BENCHMARK.md#reproduce-in-gu)
tests and the standalone `bl_brush` test. The brush suite checks
the measured response with synthetic constant pressures, a rising and
falling pass, zero pressure and independent toggles. The family suite
checks pressure curves across file reloads and the private Soft Clay alias.
Deterministic parallel accumulation of the sampled clay plane eliminated
roundoff differences on 60 repeated pen comparisons across Clay, Clay
Buildup and Ribbon, with guides both on and off.

The final 168-case benchmark reproduced the recorded metrics for both
Essentials controls and Crisp Strips at CSV precision. Across 2%, 4% and
8% spacing, single-pass volume varied by 0.86% for Clay and 1.53% for
Buildup. In the 84-case sweep the nearby disconnected sheet still reduced
front height by 38.1% and 47.2% respectively, with no rear movement.
See the surface isolation results in step 23.4.

## 23.3 Clay deposition, accumulation and subtraction

The Step 2 build gave almost identical results for three passes with or
without lifting. The new **Stroke Limit** uses the surface at pen-down as
the reference for each point. A dab deposits at the previous rate up to
two thirds of the limit, then approaches it exponentially. Lowering
pressure can stop the next deposit without pulling back an existing one.
The signed brush axis applies the same rule to a cut. A lift resets the
reference. Values of 1.25 for Clay and 1.50 for Clay Buildup are Gu tuning
choices. The Nomad sphere shows a finished cut through the original
surface. No matched before-cut or repeated-pass reference was available.

**Matched paths.** Used `clay_compare.run` with `library='blendphys_sculpt.blend'`
on a 193 × 193 flat grid at full pressure, radius 0.32 and 4% spacing.
`scrub` goes right, left, right in one stroke. `lifted` follows the same
path with two lifts. The benchmark's older `repeat` goes right three times.
Heights below are center displacement divided by one pass.

| Brush | One pass in units | Continuous before | Continuous now | With lifts, both builds | Eight continuous passes now |
| --- | ---: | ---: | ---: | ---: | ---: |
| Clay | 0.03086 | 2.78× | 1.66× | 2.77× | 1.68× |
| Clay Buildup | 0.09456 | 2.98× | 2.46× | 2.96× | 2.64× |

Three continuous subtractive passes matched positive depth within 0.1%.
In `cut`, one horizontal ridge followed by a perpendicular subtractive
round trip ended at −0.01835 for Clay and −0.08714 for Buildup. Inverting
both operations filled the trench to +0.01835 and +0.08731. The untouched
parts of the ridge stayed fixed. Projected volume for three continuous
passes varied 0.30% and 1.03% across 2%, 4% and 8% spacing.

**Compatibility.** Setting Stroke Limit to zero reproduced all 94 Step 2
height fields exactly. The 168-case benchmark and 84-case sweep retained
the Essentials and Crisp Strips controls and the previous rear-sheet
behavior. All 52 single-stroke preset checks stayed within the family
tolerance. Replaying the four recorded pen paths preserved the median
width and height of both steady medium and firm strokes. For the varying
pressure stroke, Clay's median width grew 0.66% and height fell 1.16%
relative to Step 2. Live pen feel remains unverified.

**Backends.** The first Dyntopo run exposed an invalid undo lookup for
vertices created during a stroke. Splits and collapses now interpolate
the pen-down positions of edge endpoints in a temporary stroke map.
Tests exercise mesh, Multires, Dyntopo, symmetry feathering, masks,
projected cuts, pressure release, file reload and undo. All 38 tests
in `tools/sculpt_dev/test` passed, as did the nine Python benchmark tests.

## 23.4 Clay tip shape, surface interaction and responsiveness

**Defaults.** Both brushes now start with Stroke Limit at zero. They keep
the Step 2 pressure curves, strength, spacing and continuous accumulation.
The Step 3 limits of 1.25 and 1.50 remain available in Brush Settings.
With the new tips, three passes without lifting reached 2.81× the first
pass height on Clay and 2.97× on Clay Buildup. With those limits enabled,
the ratios were 1.65× and 2.52× on the same flat path.

**Nomad Clay.** Replayed the existing Wacom recording using the Step 2
procedure. Measured each section across the stroke at 10%, 50% and 75%
of its peak height. The crown ratio is the width at 75% divided by the
width at 50%. Values are medians over the same 73 sections per steady
stroke. Width and height are in fixture units.

| Pressure | Brush | Base at 10% | Width at 50% | Crown ratio | Height |
| --- | --- | ---: | ---: | ---: | ---: |
| 33.2% | Nomad | 0.4216 | 0.3624 | 77.4% | 0.01620 |
| 33.2% | Gu Step 2 | 0.5893 | 0.3625 | 63.5% | 0.01601 |
| 33.2% | Gu Step 4 | 0.4269 | 0.3650 | 78.3% | 0.01611 |
| 60.2% | Nomad | 0.5673 | 0.4963 | 77.7% | 0.02954 |
| 60.2% | Gu Step 2 | 0.7943 | 0.4941 | 63.9% | 0.02958 |
| 60.2% | Gu Step 4 | 0.5711 | 0.4941 | 78.7% | 0.02974 |

Clay's custom falloff holds across the center and drops over a shorter
distance. The steady strokes match Nomad within 1.3% at the base and
0.8% in height and half-height width. The varying-pressure stroke remains
4.8% narrower at half height and 1.8% lower. The partial light stroke is
5.8% lower. All four strokes come from one calibration take. The light
stroke was already underway when recording started.

**Gu Clay Buildup.** Changing tip roundness from 0.15 to 0.22 and using
Smooth falloff kept the broad top. At full pressure, radius 0.32 and 4%
spacing, the steepest cross-section slope fell from 3.43 to 2.09 on a
193 × 193 grid. Center height changed from 0.09456 to 0.09103 and width
at half height from 0.5998 to 0.5845. At 385 × 385 the new slope was
2.23 and the width was 0.5846. This is a Gu design choice. No ZBrush
capture was available.

**Surface isolation.** With topology auto-masking, plane fitting and
stroke picking follow the island selected at pen-down. Test a flat grid
alone and with a second sheet 0.04 units behind it. The previous losses
of 38.1% and 47.2% in center height disappeared. Across 36 paired checks
with different densities, radii, spacings, distances and orientations,
center heights matched within 0.0000001 and rear displacement was zero.
Mesh tests also cover sloping sheets, cuts through the rear plane,
projected strokes entering at the silhouette and disabling auto-masking.
Multires tests compare both sheets after applying the modifier. Active
Dyntopo retains its existing auto-masking restrictions. The native island
cache uses 8-bit IDs, so meshes with over 256 islands can share IDs.

**Contact.** In an isolated viewport on 99,856 points, Gu Clay Buildup
previously moved zero points before the first mouse motion in three
trials. With Dab on Contact enabled it moved 5,714. The press and release
gave the same geometry and undo restored the flat surface. Disabling the
option, using a Rake texture, and selecting Essentials Clay Strips each
preserved the wait for movement.

**Regression checks.** Ran the 168-case benchmark and 84-case sweep on
the installed library. Changing spacing from 2% to 4% to 8% varied
projected volume by at most 1.84% on the straight, light, reverse and
relief strokes. All 56 Essentials geometry rows matched Step 2. Crisp
Strips changed only on the two-sheet fixture, where it also requests
topology auto-masking. Of 52 Gu preset stroke samples, only Soft Clay
and Clay Buildup changed beyond tolerance. All 38 sculpt, paint and
physics tests in `tools/sculpt_dev/test` passed. The nine Python
reference tests passed as well.

**Viewport timing.** Used `BP_TEST_GU_CLAY=1` with `viewport.py -- 1000 2236`
in separate 1200 × 900 factory sessions. Simulated mouse events run through
picking and the viewport POST_PIXEL callback. Each trial checks for geometry
before the first move and restores the flat grid after undo and redo. The
table reports medians of three trials before and six trials after, in ms.
Each move column summarizes 30 four-pixel motions per trial.

| Points | Brush | Step 3 move | Step 4 move | Step 4 move p95 | Step 4 press |
| ---: | --- | ---: | ---: | ---: | ---: |
| 1,000,000 | Clay | 5.98 | 5.14 | 6.00 | 17.89 |
| 1,000,000 | Clay Buildup | 5.50 | 5.50 | 6.65 | 17.09 |
| 4,999,696 | Clay | 17.00 | 19.24 | 21.32 | 80.41 |
| 4,999,696 | Clay Buildup | 19.50 | 18.70 | 21.13 | 79.70 |

Motion stayed within the 60 and 30 FPS budgets. At 5M, Clay's median
move took 2.24 ms longer than Step 3. Individual trial medians overlapped
(16.88–19.14 ms before and 16.98–19.64 ms after). The initial press
exceeded the motion budget, especially at 5M. It triggers a mark without
waiting for pen travel.

## 23.5 Clay integration, compatibility and production validation

**Preset compatibility.** Both brushes keep the Step 2 pressure response
and start with Stroke Limit at zero. Explicit Step 3 limits of 1.25 for
Clay and 1.5 for Clay Buildup survived a save and reload. Alternating
between files with and without those edits restored each file's limits,
pressure curves and toggles. Plane Offset pressure now persists too.
Gu identifies its installed brush library by file identity. Linking
archived Step 2 and 3 libraries with the same basename left the installed
presets and their saved overrides intact. Local copies stayed independent.

**Layered projects.** Ran `clay_production.py` on three editable gallery
projects. Each brush used a new sculpt layer. Buildup followed the Clay
path with both passes using a 25–100% pressure ramp at 120 Hz. The counts
and peak 3D displacements below measure each pass against the surface
immediately before it. Sunstone retained X symmetry.

| Study | Points | Clay moved | Clay peak | Buildup moved | Buildup peak |
| --- | ---: | ---: | ---: | ---: | ---: |
| Sunstone | 126,978 | 674 | 0.007498 | 1,426 | 0.034874 |
| Sienna | 115,200 | 636 | 0.005850 | 1,234 | 0.037782 |
| Palm | 70,484 | 730 | 0.011438 | 1,458 | 0.062845 |

Undo, redo and hiding each new layer restored the expected surfaces
within 0.000001. The largest coordinate change after recomposition was
5.83 × 10⁻¹¹ or less. Reopening the copies reproduced the composite
coordinates exactly. All 31 original sculpt layers, including nine on
other objects, matched. UVs and seven paint layers retained their content,
including packed coverage and decoded pixels. Source file hashes matched.

**Physical pen.** With `clay_viewport.py --pen` on an isolated Palm copy,
both shelf brushes accepted one variable-pressure stroke. The observer
counted positive pressure events received by Gu during contact. First
redraw measures from Gu's input handler to POST_PIXEL. Device latency,
OS event delivery and display scanout are outside that interval.

| Brush | Samples | Pressure range | Points moved | First redraw |
| --- | ---: | ---: | ---: | ---: |
| Clay | 851 | 6.1–83.9% | 2,277 | 2.60 ms |
| Clay Buildup | 769 | 2.4–89.4% | 3,914 | 2.13 ms |

The session reported no tilt. These two observations confirm pressure
delivery and mesh response. They cannot establish a typical latency or
a subjective match to another application. No ZBrush capture was available.

**Simulated contact.** In separate factory windows the shelf selected
each preset on each study. A simulated press had to deform the surface
before the first move. All six strokes passed undo, redo and a final
undo. From event handling to first redraw, Clay and Buildup took 2.63
and 3.29 ms on Sunstone, 2.78 and 2.74 ms on Sienna, and 2.05 and
1.62 ms on Palm. Each value represents one trial with symmetry off.

**Dense mesh response.** Topology auto-masking now skips the boundary
cache unless the auto-mask uses mesh edges. A connected surface needs
no island ID array. Fresh open-grid tests also exercised direct scene
edge protection and brush-level propagation.

Used the same 1200 × 900 foreground simulation as Step 4. Each cell is
the median of six trials in ms from simulated input to POST_PIXEL.
The first press follows mesh setup or undo. Separate processes measured
the next press on untouched geometry before undo, canceled that dab and
verified the first stroke, redo and final flat surface. Each motion trial
used 30 four-pixel moves.

| Points | Brush | Step 4 press | Step 5 press | Repeat press | Move | Move p95 |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 1,000,000 | Clay | 17.89 | 11.41 | 5.01 | 5.27 | 6.07 |
| 1,000,000 | Clay Buildup | 17.09 | 11.50 | 4.34 | 5.84 | 7.16 |
| 4,999,696 | Clay | 80.41 | 43.11 | 15.12 | 16.65 | 19.23 |
| 4,999,696 | Clay Buildup | 79.70 | 45.42 | 14.64 | 19.34 | 21.61 |

Initial press time dropped by 33–36% at 1M and 43–46% at 5M. At 5M
first contact still exceeded the 33.3 ms frame budget. Repeat presses
and motion were within the budgets at both sizes. Buildup's median move
took 0.34 ms longer at 1M and 0.64 ms longer at 5M than in Step 4.
Individual trial medians overlapped at both resolutions.

**Regression checks.** All 168 saved stroke coordinate arrays matched
Step 4 exactly. The geometry and 84-case sweep CSVs were byte-identical.
All 38 tests in `tools/sculpt_dev/test`, the separate `bl_brush` asset
test and nine reference tests passed. The foreground `native_sculpt_ui.py`
checks passed for stroke cancellation, brush changes, combined paint and
geometry history, layer visibility, masks and Multires.

## 23.7 SculptGL Clay

Compared the default brush with [SculptGL at 8e45daf](https://github.com/stephomi/sculptgl/tree/8e45dafc0f7906e5238dfffc1a2df742bd25f29d/src)
by Stéphane Ginier ([MIT license](SculptGL-LICENSE.txt)). Brush.js, Flatten.js and
SculptBase.js define the deposition and event sampling. Tablet.js and Picking.js
define the pressure response, unprojection and alpha lookup.

The separate Gu asset uses a nominal 50 px radius, a linear size multiplier
of 0.25 + 1.5 × pressure and constant 0.5 strength by default. Mouse input uses
half pressure. Each accepted segment longer than 15% of nominal radius gets
floor(distance / threshold) evenly spaced dabs at the incoming pressure.
Native replay accepts explicit dabs. The current mask weights the center and
summed vertex normals on front-facing points. The target lies 10% of the effective
radius along the normal, reversed for Ctrl. Each dab moves points on the depositing
side toward that plane with spherical falloff 1 − 4d³ + 3d⁴ about the pick.

Verified in the daily build on 28 December 2026.

- Native replay matched an independent NumPy calculation within 0.000002 on flat
  and partially masked relief fixtures. Tested pressures 0, 0.5 and 1, both signs,
  texture modulation on a local copy, mirror symmetry and disconnected sheets.
  Multires and Dyntopo passed addition and subtraction.
- Foreground simulated events left the surface unchanged at press and 7 px.
  At 8 px the peak matched 5% of the nominal radius within 3%. A 32 px jump
  matched four 8 px moves. Undo and cancellation restored the original mesh.
- All 11 public assets activated. The picker and direct paths agreed for all 53
  presets. The maximum absolute coordinate change across the 52 pre-existing
  fixtures versus the prior daily executable was 0.000000932. The native,
  families, advanced, brushes, automasking and brush curve preset CTests passed.
  The foreground native sculpt UI suite passed.

Gu uses its own picking, vertex normals, topology protection, symmetry, texture
mapping and remeshing. A linked shelf asset needs a local copy for a file-local
image. Physical pen hardware and side-by-side interactive comparisons with the
SculptGL renderer were not tested.

## 23.8 SculptGL Clay defaults

The 23.7 asset inherited an enabled Auto Smooth pen toggle from Essentials Clay,
even at zero smoothing. Only Size now uses pressure. The generator clears the
dormant Clay filters, stabilization and extra pressure channels. It also disables
the Gu topology mask because SculptBase.makeStroke calls Picking.pickVerticesInSphere.
The disconnected sheet test checks both the default spherical reach and protection
when Topology is enabled. Scene-level auto-masking still applies.

The previous preset saver checked a nonexistent use_pressure_smooth property.
The corrected SculptGL Clay controls include use_smooth_pressure. A saved override
of the smoothing amount can still apply. New edits to the pen toggle also persist.
Restart Gu to load the updated asset and scripts. In an edited file, set Auto
Smooth to zero and turn off its pen icon to preserve other brush edits.

On 28 December 2026 the daily build passed bl_sculpt_native, bl_sculpt_families
and native_sculpt_ui.py. Alternating between two saved projects restored the
default and edited Auto Smooth settings independently. Compared all 61 Gu brush
data blocks with 23.7. Only SculptGL Clay changed in the stored defaults and
preset controls. Catalog IDs and preview pixels matched throughout.

## 23.9 SculptGL Clay controls and Ctrl comparison

Ctrl + left mouse selects INVERT. The stroke toggle passes that sign to
brush_flip. Both directions use the same magnitude and a target offset of
0.1 radius on opposite sides of the fitted plane. No balance change was made.

On the daily build, replayed 33 equally spaced native dabs from x = −0.8 to
0.8 at y = 0 on a 193 × 193 grid of width 4, nominal radius about 0.32,
pressure 0.5 and strength 0.5. Each direction started from a fresh identical
surface. The ridge and groove each used one previous pass on the same path.
Height is the largest signed change from the starting surface of that pass.
The integral sums vertical changes times the original grid cell area, a volume
estimate that ignores lateral movement.

| Initial surface | Add height | Ctrl height | Add integral | Ctrl integral |
| --- | ---: | ---: | ---: | ---: |
| Flat | +0.073996 | −0.074272 | +0.052383 | −0.053028 |
| Ridge | +0.053074 | −0.103559 | +0.040699 | −0.065217 |
| Groove | +0.103266 | −0.053943 | +0.065346 | −0.042058 |

One flat dab gave ±0.015981. Successive hits sample the changing surface
and unproject at its depth. The flat pass differed by 0.37% in peak and
1.23% in integrated magnitude. The larger effect on relief reversed in the
groove because the starting distance to the target plane reversed.

With the new controls at their defaults, all six passes reproduced the
pre-change vertex coordinates exactly. A pressure ramp in a 23.8 file also
matched exactly after reloading. A foreground simulated Ctrl stroke matched
the opposite of the additive dab within 0.000002. Inspected the original and
Custom Shape popovers, including the rounded cursor. Roundness 0, 0.5 and 1
affected 3273, 3089 and 2593 vertices on the flat tip fixture. Both plane
sampling and deposition use the rounded footprint. Hardness remaps distance
before the analytic or selected native curve. The radial boundary and the
plane offset are independent of hardness. Physical tablet input was not tested.

The native, families, advanced, brushes, brush curve presets and automasking
CTests passed, along with native_sculpt_ui.py. Alternating saved files restored
the edited curve, preset, override switch, hardness and roundness independently.

## 23.10 SculptGL Clay surface alignment

For non-round tips, sample a mask-weighted local normal, project the stroke
heading into the tangent plane and smooth changes of direction over travel as
in Clay Buildup. Each symmetry pass keeps its own heading. Fit the target plane
and calculate displacement with the same oriented footprint. A fully round tip
still uses the original single spherical sample.

Compared the 23.9 executable with the updated daily build using native strokes
on a 193 × 193 plane and cylinder. The first small dab set the heading outside
the measured region. Repeated the second dab at the same local hit and radius
after tilting the object 0.97 radians and rolling it 0.68 radians relative to
the camera. Hardness was 0.98. Tested stroke angles 0 and 0.55 radians.

| Surface | Roundness | Previous maximum coordinate difference | Updated maximum |
| --- | ---: | ---: | ---: |
| Plane | 0 | 0.030000 | 3.73e-9 |
| Plane | 0.45 | 0.030000 | 3.73e-9 |
| Cylinder | 0 | 0.063284 | 1.50e-8 |
| Cylinder | 0.45 | 0.060507 | 0 |

All six fully round add and Ctrl passes from 23.9 matched vertex for vertex.
The foreground simulated first square dab spanned 2.725 units horizontally
and 3.75 on a diagonal drag. Ctrl, cancellation and undo passed. The native,
families, advanced, brushes, brush curve presets and automasking CTests passed.
The comparison held the object-space radius and hits fixed. Live picking,
perspective and front-facing selection can still vary with the view. Physical
tablet hardware was not tested.

## 23.11 Optional SculptGL Clay stabilization

Compared the 23.10 executable to the daily build on a 129 × 129 relief grid.
Replayed the same pen ramp at hardness 0.95 and roundness 0, 0.45 and 1, with
both additive and inverted strokes, native strength pressure on and off, and
custom falloff on the intermediate tip. All 12 outputs matched vertex for
vertex after enabling, editing and disabling stabilization. An older project
retained its edited tip and strength pressure with the master off.

With stabilization on, changing each filter independently changed the measured
stroke. The 0.35 roundness pen ramp produced the following maximum absolute
coordinate changes compared with the starting settings, in object units.

| Change | Maximum difference |
| --- | ---: |
| Stabilize Normal to 0 | 0.00996 |
| Stabilize Height to 0 | 0.22848 |
| Normal Limit to 0.18 rad | 0.16753 |
| Pressure Smoothing to 0 | 0.01459 |
| Strength Pressure off | 0.14144 |

Normalized first-dab strengths at simulated pressures 0.2, 0.5 and 0.8 matched
the Clay Buildup asset curve within 0.000001. Add and Ctrl heights on a flat
grid mirrored within 0.000002 with identical hits and radius. Perspective
recasting can produce different hits as each stroke alters the surface.
Physical tablet hardware was not tested.

Inspected the Brush popover with the switch off and on. Foreground mouse
tests passed for neutral radius, strength, spacing, Ctrl, cancellation and
undo. All six CTests passed (native, families, advanced, brushes, brush curve
presets and automasking), including reopening alternating projects with
different filter values and independent strength pressure choices.
