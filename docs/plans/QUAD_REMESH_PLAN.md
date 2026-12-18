# BlendPhys quad remeshing

Build a native quad remesher for organic and stylized sculpts. Choose the algorithm by comparing the quality of finished meshes before building the full interface. Make the on-demand modifier the primary workflow and retain Quad Copy for standalone results.

## Working rules

Work on `blendphys` and use `~/Projects/build_blendphys`. Preserve unrelated work, including any edits already present in CMake files and sculpt code. Use a fresh output directory for each comparison. Never overwrite the original studies.

Follow the existing sculpting convention of one tested commit per numbered step. Use `Quad Remesh: <step>` and tick the checkbox in the same commit once verified. Record failures and checks that could not run. Keep comparison-only dependencies outside the normal build.

Run the solvers locally. Keep geometry, background work and drawing in native code. Use Python for panel layout, test scenes and comparisons. Keep existing QuadriFlow, Voxel Remesh and Uniform Triangles behavior unchanged.

## 1. Establish a fair baseline
- [x] **1.1 Record the starting state.** Capture the revision, existing edits, build options and hardware. Rebuild and run the existing remesh and sculpt tests. Save any failures so the new work can be judged against the same starting point.
- [x] **1.2 Prepare repeatable inputs.** Use a copy of Sienna with the lower eyelid layer visible, a stylized lock of hair and an open folded sleeve. Reserve Sunstone’s portrait for final confirmation. Freeze transforms, triangulation, camera views and reference contours. Confirm that the exports show the intended folds and openings.
- [x] **1.3 Check the measurement tools.** Measure valid quads, connected pieces, open borders, surface distance in both directions and edge alignment along marked folds. Run known good and intentionally broken examples. Catch repeated corners, folds through a face, flipped faces, new bridges and missing openings.
- [x] **1.4 Capture stock QuadriFlow.** Run each input without artist controls at a coarse and a finer target. Record settings, actual counts, elapsed time, memory, failures and the result before and after two levels of subdivision. Repeat a fixed seed to check variation.

Use `~/Documents/ChatGPT/BlendPhys/Native Studies/Sienna.blend` and `Sunstone.blend` as read-only local references. Verify their geometry first. Use small generated meshes for automated tests so the suite runs without these private files.

## 2. Compare candidate algorithms
- [x] **2.1 Define a common test interface.** Give each method the same surface, target, symmetry request and optional controls. Collect output geometry, timings, errors and unsupported settings. Pin versions and check build, dependency and distribution requirements. Verify a round trip on a known mesh.
- [x] **2.2 Evaluate openclare.** Test the standard C interface with weights, unlocked curves and triangle groups. Compare actual edge alignment at different strengths. Inspect lips, recesses and small components. Record the work needed to integrate its Rust library.
- [x] **2.3 Evaluate QuadWild with Bi-MDF.** Try the open solver configuration. Compare the prepared surface with the source and check both patch edges and interiors. Test a painted area smaller than one patch. Include preparation in timing.
- [x] **2.4 Evaluate extended QuadriFlow.** Keep stock behavior available. Supply directions from broad folds and variable spacing after the working mesh is subdivided. Verify the effect of guide weights through coarse levels and inspect the resulting quads. Test the cuff against unwanted hole filling.
- [x] **2.5 Collect an Instant Meshes reference.** Include the conversion to all quads in the output count and timing. Record unmatched results separately if conversion prevents a fair comparison.
- [x] **2.6 Run automatic comparisons.** Use fixed settings per method and no guide inputs. Aim for final counts within 5% of the baseline using at most two calibration retries per case. Label misses. Hide solver names in matching wireframe and shaded views. Keep reference contours out of the solvers.
- [x] **2.7 Test the controls separately.** Compare off, medium and strong guide settings, Face Set borders alone and equal areas with swapped density paint. Combine the controls on a symmetric example with an odd strict limit. Record unsupported controls separately from failures.
- [x] **2.8 Choose a method from the evidence.** Repeat the finalists on the reserved portrait. Save comparison views, quality measures, failures, dependency costs and the reason for the choice. Confirm a repeatable local build of the candidate before integration.

**Proposed selection rule.** Require valid all-quad output and preserved openings. Look for better automatic flow than stock on the portrait and at least one other case without a material loss on the third. Check surface error and pinching after subdivision. Require a demonstrated route to adjustable guides and local density. Prefer the better topology over a faster solve.

**If no method qualifies**, isolate where it fails. Check the input analysis, placement of edges and final construction of faces separately. Try a focused correction and repeat the affected comparisons before selecting a solver. A failed trial is useful evidence. It does not justify shipping a weaker result.

## 3. Integrate the solver in BlendPhys
- [x] **3.1 Separate the solver from Blender state.** Pass an owned surface snapshot, settings, guide data and cancellation signal into the selected method. Return geometry, diagnostics and the actual count. Verify the same case through the comparison tool and native path.
- [x] **3.2 Capture regular meshes and Sculpt Layers.** Take a snapshot of the current layer mix after a stroke finishes. Check influence, masks, hidden layers and solo mode. Toggle an eyelid layer and verify the input changes. Block active Dyntopo with an explanation and verify it stays enabled.
- [x] **3.3 Capture Multires at the active sculpt level.** Copy the displayed surface on the main thread. Check a fresh ridge across a grid seam with different viewport, sculpt and render levels. Repeat with a layer hidden. Verify the input matches the visible detail, retains open borders and leaves the source levels and layers intact.

**Multires capture for 3.3.** When sculpt grids are active, read displaced positions from `SubdivCCG::positions`. Reconstruct grid faces and use the shared topology in `BKE_subdiv_ccg_neighbor_coords_get` to join duplicate samples. Preserve the link to Face Sets through `grid_to_face_map`. Keep close but separate lips or fingers apart. See `source/blender/blenkernel/BKE_subdiv_ccg.hh`.

At level zero, use the displayed regular mesh. If expected grids are missing, report that capture failed. Verify the unhidden grid fixture has `grid_count × (grid_size − 1)²` faces before triangulation. Compare the snapshot with the displayed stroke using the pattern in `tests/python/sculpt_paint/native_sculpt_ui.py`.
- [x] **3.4 Validate inputs.** Separate genuine open borders from broken geometry. Exercise open sleeves, multiple parts, zero-area faces, inconsistent winding and edges shared by more than two faces. Preserve valid inputs and explain any rejection without modifying the source.
- [x] **3.5 Reproduce the winning automatic result.** Follow broad folds while avoiding excessive density on fine noise. Compare the native result with the selected candidate on the same fixtures, including smooth shading and subdivision.

## 4. Control the layout
- [x] **4.1 Add symmetry.** Use the requested sculpt symmetry settings and show which side supplies the shape. Apply the same mapping to controls. Test a centered head, an asymmetric input and a cuff crossing the mirror plane. Verify matching quads and one welded seam.
- [x] **4.2 Implement adjustable strokes.** Sample curves on the surface, then blend their influence with the natural edge directions. Compare successive strengths at fixed density. Check that influence stays off nearby disconnected surfaces.
- [x] **4.3 Use Face Set borders.** Read the source regions and smooth the sampled border direction where needed. Check an irregular eyelid region with the option on and off. Verify the original Face Sets remain unchanged.
- [x] **4.4 Implement density painting.** Combine painted weights with automatic spacing and smooth the transition. Swap high and low weights on equal areas. Measure quads per surface area and verify the change follows the paint.
- [x] **4.5 Enforce the count modes.** Apply one target across all components and symmetry copies. For Strict, check after mirroring and final cleanup. Retry a limited number of times at lower targets. Reject impossible limits explicitly. Verify that every accepted strict result is within budget.
- [x] **4.6 Validate the finished mesh.** Reuse the comparison checks for damaged faces, missing pieces, collapsed borders and seam errors. Exercise deliberately invalid output. Never present it as an acceptable result.

## 5. Preview, retry and accept
- [x] **5.1 Add a cancellable job.** Solve on the snapshot away from the interface thread. Return results to the main thread. Cancel during preparation, solving and finalization. Check that outdated jobs cannot replace a newer result.
- [x] **5.2 Add the temporary wireframe.** Let the artist switch between the original and the preview, orbit the view and inspect the actual quad count. Check that previewing creates no saved object and leaves the original unchanged.
- [x] **5.3 Connect the sculpt controls.** Place Quad Copy in the Sculpt Mode Remesh panel. Expose budget, symmetry, adjustable guide strokes, density paint and Face Sets. Check drawing, erasing and clearing with mouse and pen. Keep sculpt masks and existing paint separate.
- [x] **5.4 Implement Retry and Discard.** Retry from the same source with the edited controls. On failure, retain the previous preview and label stale results. Invalidate outdated input when the sculpt, visible layers or Multires level change. Check that discard, mode changes and closing the file release temporary data.
- [x] **5.5 Implement Keep Copy.** Accept only the current valid result. Create one independent quad object with the correct placement and combined shape. Verify that one undo removes it and redo restores it. Save and reopen. Editing layers or changing Multires on the original must leave the copy unchanged.

## 6. Verify and optimize
- [x] **6.1 Register background tests.** Add generated geometry and source preservation tests in `tests/python/sculpt_paint/` with the prefix `bl_sculpt_quad_remesh_` in `tests/python/CMakeLists.txt`. Make tests independent of the study files. Confirm that the test filter finds and runs them.
- [x] **6.2 Drive the actual viewport.** Use event simulation for guide and density strokes, preview switching, cancel, retry, acceptance, undo and redo. Include regular and Multires sculpts with layers. Check the Dyntopo warning, narrow panels and high-resolution layouts. Record physical tablet checks separately.
- [x] **6.3 Measure and optimize.** Profile a dense sculpt from capture to first preview and on retry. Record peak memory, cancellation delay and retained memory after repeated runs. Optimize the measured bottlenecks. Repeat the quality comparison after each change.
- [x] **6.4 Run regressions.** Check stock QuadriFlow, Uniform Triangles, voxel remeshing, Sculpt Layers, masks, Face Sets, Multires, painting and physics. Compare with step 1.1. Report new failures separately from pre-existing failures.
- [x] **6.5 Complete the artist review.** Inspect the final portrait, hair and cloth in identical views. Confirm a fresh install can reproduce the chosen workflow. Document controls, unsupported inputs, measured tradeoffs and remaining limitations in the sculpt guide and validation log.

## 7. Use the result as a modifier
- [x] **7.1 Deliver the on-demand Quad Remesh modifier.** Add a dedicated Generate modifier. Capture the input at its stack position, run the selected solver only on request, and keep the last successful result through edits, failed solves, undo, duplication and file reload. Reuse the viewport guide and density tools. Keep the sculpt source editable, protect layer and Multires data from Apply, and verify both workflows.

- [x] **7.2 Use native controls and offer faster solves.** Match Blender's other modifiers. Replace the custom guide popup with a native viewport panel. Expose one Quality control for previews and accepted output, preserve the current solver at the default level and compare speed and mesh checks across levels. Check the controls in a running viewport and reopen an older saved result.

## Where to work

Start with `source/blender/modifiers/intern/MOD_quad_remesh.cc` and `tests/python/modeling/modifiers/quad_remesh.py`. The existing Remesh modifier and the Sculpt Mode Quad Copy operation remain independent.

Use `source/blender/editors/object/object_remesh.cc` for the existing job and symmetry patterns. Follow `source/blender/blenkernel/intern/mesh_remesh_voxel.cc` and `intern/quadriflow/quadriflow_capi.cpp` for the current solver boundary. Keep experimental changes distinct from the existing entry point.

Use `source/blender/editors/sculpt_paint/mesh/sculpt_layers.cc` for layer state and separate object creation, `scripts/startup/bl_ui/space_view3d_toolbar.py` for the panel and `tests/python/sculpt_paint/native_sculpt_ui.py` for event simulation.

## Verification commands

Run from the daily checkout. The new test filter and `quad_remesh_ui.py` apply once added. Require the foreground script’s explicit pass message and check the log for exceptions.

```bash
ninja -C ~/Projects/build_blendphys -j 10 install
ctest --test-dir ~/Projects/build_blendphys --no-tests=error --output-on-failure -R '^(modifier_quad_remesh|bl_sculpt_quad_remesh_)'
ctest --test-dir ~/Projects/build_blendphys --no-tests=error --output-on-failure -R '^modifier_remesh_(uniform|solidify)$'
tools/sculpt_dev/test
~/Projects/build_blendphys/bin/blender --factory-startup --enable-event-simulate -P tests/python/sculpt_paint/quad_remesh_ui.py
~/Projects/build_blendphys/bin/blender --factory-startup --enable-event-simulate -P tests/python/modeling/modifiers/quad_remesh_ui.py
```
