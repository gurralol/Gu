# Gu character tools

Build in this order on `gu`. Finish and verify one phase before starting the next.

1. **Physical hair grooming** — comb a lock around an ear, release it, save the style and play a head turn.
2. **Animation layers** — add breathing and a gesture over a walk, then edit either independently.
3. **Muscle activation** — paint where a biceps contracts, drive it from a pose and refine it with a layer.

## Working rules

- Take one numbered checkbox per commit. Include its tests, tick it and record measured results or limitations in the same commit. Split oversized steps into smaller checkboxes before implementing them.
- Build in `~/Projects/build_gu`. Use the built Blender with factory settings and a nonzero Python exit code on exceptions. Register automated tests with the existing suites. Keep reproducible scene builders in the tests.
- Keep solver math in plain C++ under `source/blender/simulation/`, scene translation in the modifier adapter, interactive operations in editors and layout in `scripts/startup/bl_ui/`. Use DNA and RNA for persistent, scriptable settings. Keep temporary interaction state out of saved files.
- Keep existing files and tools working with new features off. For each data change test undo/redo, save/reopen, duplication, linked data and library overrides. Explain unsupported edits before changing data.
- For each phase record the build, hardware, scene size, median and 95th percentile timings and peak memory. Compare against the same scene before the change. Set tolerances from the baseline before tuning. Report unavailable CUDA or tablet coverage explicitly.
- Run the relevant sections of `PHYSICS_PLAN.md`, `WORLD_SETTINGS_PLAN.md` and `LIQUID_PLAN.md` as regressions. Preserve scene ownership of playback quality, cache, frame range and colliders.

## UI consistency across all three phases

An artist switching tools should be able to predict where a familiar control lives and what the next stroke or keyframe will change. Use [Gu consolidation](CONSOLIDATION_PLAN.md) as the reference for brushes, layers, masks and physics panels. Compare against the current UI before laying out each feature. Reuse shared drawing helpers, labels, icons, shortcuts and control order wherever the actions match.

- **Brushes and masks** — For grooming and activation painting, follow Sculpt and Texture Paint for Size, Strength, pressure toggles, stroke settings and falloff. Reuse `brush_shared_settings` where supported. Show the active target and whether marked areas are protected or affected. Hide settings that do not apply.
- **Layers** — Match the Sculpt and Texture Paint layer lists for active row, visibility, add, duplicate, reorder and remove. Keep the amount beside the layer name. Retain animation terms such as Mute and Solo where their behaviour differs. Make the current keying target clear even when several layers contribute to the pose.
- **Physics** — Extend the existing Strand and Tetrahedral Soft Body panels in `properties_physics_common.py`. Preserve the preset selector, Material and Advanced grouping, units, keyframe controls, baked-state restrictions and simulation group footer. Keep scene-wide settings in the scene. Reserve new panels for controls unique to the task.
- **Review** — Include the comparison below in H20, A13 and M11 respectively. Capture side-by-side screenshots at matching panel widths, repeat at a narrow width and check undo and mode switching. Record any intentional differences and why they help the artist before ticking the step.

## Phase 1 — Physical hair grooming

### Where it lives

Use a **Physical Groom** toggle in the 3D Viewport header in Sculpt Mode on a hair Curves object (`SCULPT_CURVES`). Keep ordinary curve sculpting as the default. Put brush choices in the existing brush asset shelf, actions such as Pin and Release in the toolbar, and radius, strength, falloff, pressure and selection in Active Tool settings. Place **Layers** in the same viewport location as Sculpt and Texture Paint. Use a **Groom** sidebar panel for preview, styling tools and Apply/Cancel. Keep material and attachment settings in **Physics Properties → Strand**. A Hair workspace can arrange those existing editors later.

Start at `source/blender/modifiers/intern/MOD_strand.cc`, `MOD_physics_world.cc` and `tests/python/modeling/modifiers/physics_body_hair.py`. Follow guides into `source/blender/editors/sculpt_paint/curves/sculpt_comb.cc`, `sculpt_brush.cc` and `sculpt_ops.cc`. Check `space_toolsystem_toolbar.py`, `space_view3d_toolbar.py` and `properties_physics_common.py` for UI integration. Reuse oriented rods, rest curvature, twist, clumps, root profiles and wet interaction already present in Gu.

### First usable version — one comb and a safe way to keep the result

- [x] **H1** Establish fixtures. Extend the moving head and shoulders scene with a scalp-bound curved lock, ear collider, masked guides and a nonuniformly scaled parent. Record guide lengths, root drift, contact depth and replay error. Include an unbound Curves object and a mesh cord as controls.
  - Verified with the existing Gu 5.3.1 build `c91a0f3641cc`, factory settings and four threads. Run `physics_body_hair.py` with `-- CUDA` after the Blender arguments for the optional two-device comparison. The unbound hair and `physics_body_strands.py` mesh cord controls passed.
  - Two 16-point guides (one unselected), 24 frames, 30 mm head translation, 5 mm scalp lift and 0.85 Y scale. Guide lengths stayed within 78.676–78.701 mm. Maximum root drift was 0.014 µm. Minimum centerline clearance from the spherical ear was 4.853 mm (zero penetration). Replaying frames 1, 6, 12 and 24 gave zero error. Removing binding caused 5 mm drift and removing ear collision caused 4.92 mm penetration in separate negative tests.
  - CPU and CUDA positions differed by at most 0.8 nm. Frame evaluation plus guide readback on frames 2–24 took 5.98 ms median / 10.18 ms p95 on Ryzen 9 3900X and 15.75 / 424.71 ms on RTX 4070. Combined test process peak RSS was 418,100 KiB. An earlier CUDA run had a 421.60 ms median. Investigate stalls and profile realistic guide counts before choosing a preview device. These timings cover scene playback only.
- [x] **H2** Add entry and validation. Offer Add Strand when missing. Check editable guides, surface binding where needed and stack order. Support stable guide correspondence through Deform Curves on Surface → Strand → generated hairs. Identify the offending modifier when topology changes upstream. Never reorder a stack silently.
  - Curves Sculpt header and Tool → Groom share the toggle. Add Strand acts on the active object only. Setup is temporary and blocks ordinary brush strokes until exit. The preview and physical strokes follow in H3 and H4.
  - Validation uses the geometry entering Strand. The upstream Geometry Nodes check accepts direct, known index-preserving operations and rejects unverified paths, including nested groups, by modifier name. Surface deformation requires valid root UVs on both original and evaluated scalp. Standalone guides can enter without a surface.
  - Built in `~/Projects/build_gu`. CPU hair, mesh Strand and liquid Strand tests passed. Checked mode exit, file reopen, linked guides, invalid UVs, disabled modifiers, equal-count reversal and two guides generating six downstream curves. Headless UI smoke test passed on Empty Hair. No visual or CUDA test in this step.
- [x] **H3** Create a paused preview session. Snapshot source guides, evaluated roots, rod frames, material and collider geometry at the current frame. Step a private XPBD preview at fixed intervals with bounded catch-up. Freeze other bodies as sampled colliders. Never advance scene time, write playback caches or feed evaluated output back into the source.
  - Physical Groom now displays the live CPU preview as an overlay in the selection color. The regular hair stays visible. Enter with playback paused. Exit to discard the snapshot. Physical brushes and Apply Style remain H4 and H6.
  - The private world runs at 60 Hz with scene or group preview substeps. Each callback solves at most four intervals. It takes rest geometry at Strand input, starts at the paused guide pose and samples the material and collider surfaces once. Live rods retain their frames and twist. Point-only bakes reconstruct frames from the incoming guides.
  - Built in `~/Projects/build_gu`. CPU hair, mesh Strand and liquid Strand tests passed. Checked fractional ticks, a five-second stall, moving scalp, ear clearance, material and cloth snapshots, generated children, live playback and a 12-frame bake. Baked coordinates stayed identical at frames 1, 4, 12 and 6. In a separate llvmpipe viewport run, six 16-point guides moved with frame 1 held, the source stayed fixed and changing frames closed the preview. No hardware GPU testing.
- [x] **H4** Implement physical Comb. Hit-test visible guide segments, interpolate stroke samples in world space and weight temporary compliant targets by selection, distance, pressure and strength. Preserve root bindings and segment lengths. Release targets smoothly on pen-up. Compare identical paths sampled at different input rates.
  - Use the existing Comb brush with Physical Groom enabled. A depth snapshot filters occluded segments. The preview uses the brush's radius, pressure toggles, strength, radial and along-guide falloff, and point or guide selection. Temporary XPBD pins fade over six ticks (100 ms). Exit still discards the preview.
  - CPU replay in `physics_body_hair.py` dragged 30 mm over 0.2 seconds. Maximum coordinate differences from 60 Hz were 0.614 mm at 15 Hz, 0.326 mm at 30 Hz and under 0.012 mm at 120 and 240 Hz. Slower events sample the moving guides less often. Also checked a sparse segment, a masked neighbor, scaled scalp binding, root and length preservation, release and untouched source positions.
  - Built in `~/Projects/build_gu`. Hair, Groom controls, mesh Strand and liquid Strand checks passed. In a separate llvmpipe viewport test a perspective drag moved the tip 32 mm and it relaxed to within 0.2 mm after release. An occluding cube blocked the stroke. No hardware GPU or physical tablet test.
- [x] **H5** Add Settle, Reset Preview and Cancel. Stop settling below a measured velocity threshold or a time cap. Handle Esc, mode exit, frame changes, object deletion, external edits and undo without leaving constraints or timers behind. Verify an abandoned session leaves source data and existing bakes unchanged.
  - Tool → Groom shows Live, Settling or Held. Settle releases brush targets and holds after all guide points stay below 1 mm/s for six consecutive 60 Hz ticks, or after three simulated seconds. Reset Preview restores the entry pose, spin and transported rod frames. Comb resumes motion from either held pose. Cancel or Esc discards the session.
  - The CPU controls fixture stopped at tick 6 at rest and tick 180 with an undamped 12-point guide. Reset reproduced the same drag exactly. Resetting a paused bake at frame 6 and running 12 ticks reproduced the original preview. Baked frames 1, 4, 12 and 6 stayed identical after Cancel. Source point edits, root UV changes and upstream modifier reordering discarded stale previews.
  - Built in `~/Projects/build_gu`. Hair, Groom controls, mesh Strand, liquid Strand, shared world and liquid cache tests passed. Ran `tests/python/sculpt_paint/physical_groom_ui.py` with simulated input and llvmpipe at 800 × 600. Checked Esc during and between strokes, frame change, point edit, mode exit, undo, redo and deletion. No hardware GPU or tablet test.
- [ ] **H6** Add Apply Style. Transfer the intended shape into root-local rest coordinates through a verified inverse deformation mapping. Restrict Apply to a supported rest frame when the inverse is ambiguous. Exclude transient velocity and avoid applying gravity sag twice. Save the original groom as a recoverable base. Invalidate affected live caches once and require explicit handling of protected bakes.
- [ ] **H7** Prove the first workflow before adding tools. Comb around the ear, settle, cancel, repeat, apply, undo, redo, reopen and play a head turn. Check the style follows the scalp without a first-frame jump. Verify one undo per stroke inside preview and one undo for the committed style. Document a short artist walkthrough.

### Editable styles and brushes

- [ ] **H8** Store a base groom and named, ordered style layers with stable guide IDs, root-local changes, masks, strength, mute, solo, duplicate and merge. Migrate H6's saved style. Reconstruct valid rod frames and lengths after blending. Test zero weight and repeated evaluation for drift.
- [ ] **H9** Add Grab, Pin, Release and Relax. Support multiple pinned locks, smooth release and a clear overlay distinguishing roots, pins and affected guides. Test gathering a ponytail without moving neighbouring hair.
- [ ] **H10** Add Part, Clump, Fluff, Flatten and Smooth using the same falloff and masking. Separate permanent clump membership from temporary brush attraction. Check part boundaries and scalp clearance on straight and tightly curled hair.
- [ ] **H11** Add Twist, Curl and Straighten. Edit rest bend and twist along arc length. Expose radius, pitch, handedness and retention. Test mirrored styles, short guides and repeated curl/straighten operations.
- [ ] **H12** Integrate Cut, Grow and density edits. Pause preview during topology changes. Remap masks, layers, pins and attachments by guide ID and normalized arc length. Offer a reversible duplicate before edits that cannot be remapped. Test deleted, split and newly grown guides.
- [ ] **H13** Organize Strand presets for fine, coarse, straight, wavy, coily and stylized locks. Distinguish rest shape from mechanical properties. Show before/after previews and ensure a material change preserves the authored cut and curl.

### Styling tools, wetness and delivery

- [ ] **H14** Add a temporary curling cylinder with wrap direction, affected length and retained curvature. Reuse H11 for the final shape. Test release with zero and full retention.
- [ ] **H15** Promote selected pins to persistent clips attached to an object or bone. Animate grip and release through the shared world. Check moving targets, deletion, replay and release velocity.
- [ ] **H16** Add a sliding hair tie with radius, grip and friction. Test gathering, sliding, tightening, removal and excessive tension. Bound correction forces and report unsatisfiable constraints.
- [ ] **H17** Build a three-lock braid from ordered guide groups with pitch, tightness and loose ends. Preview crossings, resolve contact, then save an editable style. Test undo and release of the end tie before extending to more groups.
- [ ] **H18** Connect painted and animated wetness to existing liquid contact and Wet Clumping. Define how manual and simulated values combine, saturate and dry. Test damping, weight, adhesion and recovery without overwriting the dry style. Extend `physics_liquid_strands.py`.
- [ ] **H19** Keep generated children downstream of simulated guides. Reduce displayed children during strokes, restore them on release and preserve render density. Profile 100, 1,000 and 10,000 guides at 16 points each. Target 33 ms or less per preview update at 1,000 guides on the recorded reference machine. Report the largest responsive scene and any preview approximations.
- [ ] **H20** Verify and document the full workflow. Run hair, strand, cloth contact and liquid regressions on CPU and available CUDA paths. Check mouse, pen, narrow layouts and high DPI. Ship a reproducible example of a styled ponytail following a head turn, releasing a clip and getting wet. Evaluate a Hair workspace preset after testing the existing layout.
  **UI check** — Switch between Sculpt, Texture Paint and Physical Groom. Adjust brush size and pressure, select a layer and make a stroke. Compare Strand presets and material controls with Cloth.

**Exit check** — A saved groom survives reopening, head motion, accessory release and playback without damaging the base hairstyle. Ordinary Curves sculpting and mesh Strand simulations still pass their baselines.

## Phase 2 — Animation layers

Start in `source/blender/animrig/ANIM_action.hh`, `intern/evaluation.cc`, `intern/keyframing.cc` and `source/blender/blenkernel/intern/anim_sys.cc`. The current Action API documents a single layer and strip assumption. An Action slot identifies an animated target, not a separate motion layer. Preserve existing slot assignments and NLA timing.

### Evaluation and authoring

- [ ] **A1** Inventory single-layer assumptions in evaluation, channel iteration, key insertion, RNA, undo, file versioning, NLA and exporters. Build a walk fixture with two slots, a shape key, a modifier channel and an NLA strip. Capture evaluated values at keys and subframes.
- [ ] **A2** Prototype two native Action layers with one keyframe strip per layer. Compare results with stacking existing Actions through NLA, including shared Actions and tweak mode. Record the chosen storage and compatibility strategy here before exposing UI. Require a single authoritative stack and no duplicated evaluation.
- [ ] **A3** Implement persistent layer identity, order, names, active edit target, mute, solo, lock and weight. Define shared versus per-editor state. Leave legacy Actions unchanged until edited. Test creation, copy, reorder, deletion of the active layer and save/reopen.
- [ ] **A4** Evaluate bottom to top. Override interpolates from the accumulated value to the keyed value. Additive uses a delta from an explicit reference pose. Missing channels and zero weights pass through. Specify discrete-channel behaviour and limit Multiply to supported scalar channels. Add numerical unit tests in `evaluation_test.cc`.
- [ ] **A5** Handle rotations and scale explicitly. Compose local rotation deltas in documented order, normalize quaternions, use shortest-path interpolation and preserve Euler continuity. Test 180-degree crossings, negative scale, zero reference scale and parented bones.
- [ ] **A6** Add bone and property masks with graduated weights. Resolve renamed bones and missing targets safely. Support keyed layer influence outside the channels it controls to avoid evaluation cycles. Verify an upper-body gesture leaves the walking legs unchanged.
- [ ] **A7** Route keying, auto-keying, deletion, paste and keying sets to the active unlocked layer. Solve for the editable contribution where possible. Explain zero influence, blocked channels or a fully overriding upper layer. Test that inserting a key preserves the visible pose.
- [ ] **A8** Add the layer list to the Dope Sheet Action Editor sidebar and share the active selection with the Graph Editor and Timeline. Show active channels by default, optional read-only context and an underlying-pose ghost. Verify keyboard navigation and multiple editors.

### Timing, reuse and simulation

- [ ] **A9** Add time offset, speed and loop ranges. Define scene-to-layer time conversion for editing, subframes, strip repeats and NLA tweak mode. Test boundary keys and reverse playback. Prevent applying time conversion twice.
- [ ] **A10** Add group, duplicate, mirror, extract, merge down and bake to a new ordinary Action. Preserve source data by default. Compare sampled poses and custom properties before and after baking, including masked layers and animated influence.
- [ ] **A11** Define physics boundaries. Evaluate authored motion and animated modifier inputs before simulation. Keep post-simulation corrections out of solver inputs. Invalidate dependent caches on upstream changes. Test the H20 clip release driven by a layer and verify deterministic replay.
- [ ] **A12** Capture named physics takes. Bake representable bone and property channels to editable keys. Keep dense hair and cloth motion in geometry caches with explicit topology checks. Warn that blending cached positions can introduce intersections. Test switching takes and restoring live playback.
- [ ] **A13** Run `tests/python/bl_animation_action.py`, `bl_animation_keyframing.py`, `bl_animation_nla_strip.py`, `bl_animation_bake.py` and driver tests. Benchmark 1, 8 and 32 layers. Document a walk with breathing, a masked wave and a correction, then export a flattened copy and compare playback.
  **UI check** — Repeat the same add, duplicate, reorder and hide or mute sequence in Groom and the Action Editor. Confirm which layer receives the next key after switching editors.

**Exit check** — An artist can independently edit and retime the wave, mute breathing, reopen the file and bake the visible result. Single-layer Actions, NLA playback and the hair example remain compatible.

## Phase 3 — Muscle activation

Start with `MOD_tetrahedral_softbody.cc`, `MOD_physics_world.cc`, `source/blender/simulation/intern/xpbd_tetrahedral.cc` and `tests/python/modeling/modifiers/tetrahedral_softbody_property_weights.py`. Existing fibers already have a local direction, axial stiffness and keyframeable contraction. Build regional control on that foundation.

- [ ] **M1** Reproduce the existing axial shortening and rotated-object tests. Build a small upper arm with two bone attachments, muscle, fat and bound skin. Record rest length, volume, shortening, contact penetration and frame cost at rest and during a bend.
- [ ] **M2** Add an opt-in Activation panel under Physics Properties → Tetrahedral Soft Body. Keep legacy contraction unchanged when disabled. In activation mode use the existing contraction fraction as maximum shortening. Multiply it by clamped activation and regional weight. Show the effective target and distinguish passive stiffness from active shortening.
- [ ] **M3** Support named activation regions with vertex group weights. Map rest weights to tetrahedra, define overlap normalization and preserve unpainted areas. Reuse the Volume brush and X-Ray workflow from `VOLUME_PAINT_PLAN.md`. Test fully painted, half-painted, empty and overlapping regions.
- [ ] **M4** Visualize fiber axes and effective activation separately. Add local direction painting and smoothing with the modifier direction as fallback. Treat opposite signs as the same fiber axis. Check rotated, mirrored and degenerate regions. Detect stale mappings after remeshing.
- [ ] **M5** Feed regional targets into the CPU fiber constraints. Preserve passive material behaviour, attachments and volume response. Test contraction, relaxation, opposing muscles and rapid changes. Measure inversion count and volume error against M1 before enabling stronger presets.
- [ ] **M6** Add manual keys, rig custom properties and pose-angle drivers. Calibrate relaxed and flexed angles with editable response curves. Sample the pre-physics pose and reject dependency cycles. Demonstrate elbow flexion and independent biceps/triceps activation at a fixed joint angle.
- [ ] **M7** Add optional rise and release times using simulation time. Store activation history in replay state. Test substeps, skipped frames, scrubbing, edits, rebakes and repeated evaluation. Zero delay must reproduce direct control.
- [ ] **M8** Author a Muscle Activation animation layer using Phase 2 masks and weights. Add a short contraction over an existing bend and fade it out. Verify that mute restores the base response and that editing the layer invalidates only affected simulation data.
- [ ] **M9** Verify transfer through fascia or fat, skin and clothing using existing attachments, contacts and Deform Points. Add overlays for target versus measured shortening and volume change. Check for double deformation when the armature and simulation both move.
- [ ] **M10** Implement matching CUDA inputs and kernels where needed. Compare CPU and CUDA on the weighted arm, then profile `tetrahedral_anatomy_benchmark.py`. Report upload costs and explicit fallback for unsupported configurations. Retest existing Muscle, Relaxed Muscle and Contracted Muscle presets.
- [ ] **M11** Deliver a reproducible character example with a layered arm gesture, painted activation, soft tissue, sleeve contact and groomed hair. Save, reopen, scrub, bake and render selected frames. Document setup order, troubleshooting, measured limits and remaining issues.
  **UI check** — Switch from Volume weight painting to activation painting and verify the affected region before the first stroke. Compare the activation controls with existing Tetrahedral Soft Body settings and check that baked controls stay locked.

**Exit check** — An artist can paint and animate a local contraction separately from joint rotation, see the result through the skin, and remove the activation layer without changing the underlying motion. Existing muscle scenes retain their original response.
