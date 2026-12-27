# Physics-assisted keyframing and balance in Gu

**First priority.** Make a jump feel heavy and a standing pose feel supported
while the animator keeps control of the performance. This replaces the earlier
trick-specific proposal. Skateboarding belongs in the later Gnarly extension
(Gnarly repository, docs/to-do/GNARLY_EXTENSION_PLAN.md). No game assets,
game timing rules or external service should be needed here.

## The first animator trial

Key a standing character pushing off, landing and recovering. Select the two
airborne boundaries and choose **Physics Between Keys → Flight**. Scrub or
play backward. Show the estimated center of mass and the path it should follow.
At the apex, pull the knees sharply toward the chest. Compare the original,
pelvis flight and whole-body flight. In the last version the trunk should
settle lower as the knees rise, without losing the tucked pose.

Then reach sideways while standing, lift one foot and put it down elsewhere.
See the supporting area change, keep the planted foot still, and allow the
animator to lean deliberately. Cancel the preview and recover the keyed shot.
These two short exercises are the release criteria for the first iteration.

## Start with the existing tools

[Unified physics steps 11.1–11.2g](PHYSICS_PLAN.md) document earlier work.
Follow that plan's working rules for unified physics changes. Before implementing,
allocate matching step IDs there and tick each completed step in the same
commit as its code and tests. The trial log records the completed steps.

| Existing implementation | Extend it here |
| --- | --- |
| [Armature preview](../../scripts/startup/armature_preview.py) | Physics Between Keys currently adds follow-through at selected anchors. Ballistic Jump separately solves a pelvis or control path. Share the selection and comparison workflow while retaining both behaviors. |
| [Balance](../../scripts/modules/armature_balance.py) | Live Foot Balance anticipates keyed lifts. Auto Balance Pose compensates toward a captured projected center. Expose the 3D estimate and add a support-area option. |
| [Ground phases](../../scripts/modules/armature_ground.py) | Reuse support timing, local control conversion, preparation and recovery. Keep grounded pins off during flight. |
| [Preview regressions](../../tests/python/bl_armature_physics_preview.py) | Extend the existing demo and generic rig checks. Verify the installed build actually loads the matching startup scripts. |

## Phase 1 — Establish a trustworthy comparison

- [x] **1.1 Reproduce the current workflow.** In a disposable shot run the
  existing preview tests, then try the jump, Live Foot Balance and Auto Balance
  Pose interactively. Record the build, controls selected, click sequence,
  before/after motion and any confusing or failing step. Distinguish a missing
  script or rig mapping from a solver error. Retain the same shot for comparison.
- [x] **1.2 Measure mass in 3D.** Extract the world-space weighted center from
  projected_center before projection. Normalize weights, identify contributing
  segments and expose exclusions and per-segment overrides. Keep the existing
  midpoint and humanoid weights as estimates. Label the generic length-cubed
  fallback as approximate. Test unequal masses, a rotated parent, duplicate
  mappings, zero total weight and an excluded helper with a very long bone.
- [x] **1.3 Draw diagnostics first.** Show the measured center, gravity direction,
  trajectory and error at the playhead. Show a floor projection only when
  defined. Compare a rigid pose and a knee tuck with identical pelvis keys.
  Toggling the overlay must leave all animation data unchanged.

## Phase 2 — Physically constrained keys and airborne compensation

- [x] **2.1 Unify the editor entry point.** Keep Follow-Through as the existing
  default. Add Flight for exactly two selected times on a movable control,
  with Control and Whole Body targets. Store settings per source Action slot,
  preserving subframes. Explain extra anchors, locked channels and unsupported
  constraints before solving. Treat interior limb keys as authored poses.
- [x] **2.2 Solve translation.** Extract the existing constant-gravity math as
  a deterministic function, independent of the UI. With endpoints p0 and p1,
  elapsed seconds t and duration T, use
  `p(t) = lerp(p0,p1,t/T) + g*t*(t-T)/2`. Convert scene units and effective
  frame rate once. Default to fixed endpoint times and report apex and launch
  velocity. If height drives timing later, show the proposed landing time before
  retiming any keys. Reject incompatible fixed height and timing. Do not bend
  the arc through a third point unless a new physical event splits the flight.
- [x] **2.3 Correct the moving body.** Sample evaluated source poses first.
  Fit the trajectory through the measured endpoint centers. At each sample
  translate the common movable parent by target minus measured center. Include
  independent airborne IK targets in the same translation exactly once.
  Re-evaluate the rig and measure residuals. If a world constraint prevents
  correction, name the affected control and show the error. Never silently
  move pinned targets or alter limb rotations. Preserve authored endpoints.
- [x] **2.4 Connect push-off and landing.** Derive boundary velocities from the
  flight and feed them into the existing support preview. Release contacts on
  takeoff and restore them at the authored landing, respecting staggered feet.
  Inspect velocity across both joins. Keep intentional impact deceleration
  inside the supported interval. Flag unreachable leg lengths.
- [x] **2.5 Review the knee-tuck trial before expanding scope.** At equal
  heights, 0.6 s under 9.81 m/s² gives a 0.44145 m rise. Check unequal heights,
  zero gravity, fractional endpoints, 24/60/120 fps and reverse scrubbing.
  Proposed tolerance on a human-scale unconstrained test rig is 1 mm at keys
  and half frames against the analytical center path. Report the worst frame.
  Compare full correction to the original and pelvis-only previews by eye.

## Phase 3 — Automatic balance for poses and keyed motion

- [x] **3.1 Describe contacts.** Capture sole heel and toe regions in world
  space with editable support intervals. On a common flat plane form the convex
  hull of active patches. Display both feet, one foot or no support distinctly.
  Allow manual overrides for ambiguous lifts. Test heel rise and replanting.
- [x] **3.2 Add Keep Within Support alongside the captured-center mode.**
  For slow standing poses leave a projected center inside the support margin
  alone. Outside it, aim for the nearest safe point. Reuse pelvis and chest
  calibration, preserve selected controls, limit correction and report remaining
  error. Allow intentional off-balance poses with influence and mute controls.
  A projection inside the hull is a static estimate, not proof of dynamic stability.
- [x] **3.3 Carry balance through a step.** Reuse keyed lift anticipation.
  Shift weight toward the next support before liftoff. Blend corrections across
  contact changes, release selected feet during posing and recapture on confirm.
  Suspend standing corrections with no support. Never run two writers on one
  channel. Test a sideways reach, single-leg hold, step, hop and cancelled drag.
  Check planted landmarks for less than 1 mm drift on the reference rig.
- [x] **3.4 Animator review.** Compare live posing and playback of the same
  keyed step. Verify there is no pull toward center during a safe lean, no
  snapping at support changes and no correction left after cancel. Record
  response time on the test machine before considering native optimization.

## Phase 4 — Reliable editing and reuse

- [x] **4.1 Protect the source.** Use disposable previews and explicit rebuild
  for flight initially. Preserve live balance. Confirm undo, slot isolation,
  repeated rebuild, save/reopen, error cleanup and bake to a separate editable
  Action. Check original curves, handles, modifiers, frame, constraints and
  helper cleanup. Run existing armature and required physics regressions.
- [x] **4.2 Offer a small optional Python interface.** Document capability
  detection, world-space samples, seconds, gravity vector, contact times,
  residuals and cancellation. Test a script with no editor selection. Bake to
  ordinary keys for consumers that lack Gu. Keep internal helpers private.

Defer torque-free multi-axis rotation, inverse contact forces, moving supports,
muscle simulation and full dynamic balance. A positional flight correction
does not enforce conservation of angular momentum. Revisit these only after
the two animator trials identify a concrete need.

## Trial log

- **30.1 baseline.** Gu 5.3.1 (9c10439b3113), isolated startup scripts.
  The original 17 background checks passed, including the Live Foot Balance
  pin/lift exercise, Auto Balance Pose chest/hip handoff and grounded jump
  (0.443 mm foot drift). Foreground review is recorded under 30.7.
  Generate Hopper with [legged_ball.py](../../tools/armature_preview/legged_ball.py).
  Select Flight in Pose Mode, then Armature Physics → Ballistic Jump →
  Rebuild Preview. At frame 18 of 36 the control rises 0.44145 m, but the
  estimated mass center rises 0.5603 m because the legs tuck. Use this same
  shot for the corrected trial. In Armature Data → Armature Physics Setup,
  adjust a selected bone's mass factor before starting balance or rebuilding.
  Zero excludes a segment. A factor of one keeps the estimated weight.

- **30.2 Flight.** Select two keys and use Key → Physics Between Keys in
  the Dope Sheet or Graph Editor. In Object Mode this follows the origin.
  In Pose Mode select Flight in the dialog and enable Whole Body to use
  the estimated center instead of a single control. Use a common parent.
  For several independent roots, use the armature in Object Mode and the
  Animation sidebar with a manual takeoff and landing range. External pins
  that prevent translation cause a diagnostic and restore the previous Action.
  In Pose Mode use Armature Physics → Ballistic Jump to rebuild. Repeat Flight
  uses the last range for the source slot. Height-driven retiming is deferred.
  Tested the two modes on Hopper, a parented plain sphere and an armature
  object with a separate IK root. Bake, restore and save/reopen passed.

- **30.3 comparison.** Switch on Show Flight Guide. The green path is the
  ideal arc for the estimated center, even during a control-only jump.
  The orange ring follows the measured center. The arrow shows gravity.
  The values describe the last rebuild. Return to Original to edit, then
  rebuild after changing poses, mass factors, timing or gravity.
  Hopper's control-only midpoint rises 0.56033 m. Whole Body gives
  0.44145 m over the same 0.6 seconds with the same tuck. The maximum
  3D error over 145 quarter-frame samples was 0.00036 mm at frame 25.
  This measures agreement with the estimated mass model, not its accuracy
  for a real character. The side-by-side review showed the shell moving
  down relative to the center as the knees rose.
  Verified the installed Gu sidebar, compare and repeat controls on both
  Hopper and a plain sphere. All 17 original preview checks and six flight
  checks passed. The 35 tetrahedral CTests passed across split runs.
  At this stage Whole Body covered only the airborne interval. Prepare and Land
  remains available on the original control path. No ground collision,
  angular momentum solve or new support-area balance behavior yet.

- **30.4 grounded flight.** In Pose Mode enable Whole Body and Prepare and
  Land on a common flight parent. Map leg chains and any writable ankle IK
  controls under Armature Physics Setup. The solver alternates mass and foot
  corrections on the support frames and checks both after solving. On the
  [Relay jump](../../tools/armature_preview/stance_demo.py), maximum drift
  was 0.042 mm over sixteenth-frame samples. The largest contact speed
  difference measured from either side at 0.01 frames was 0.0107 m/s.
  Confirmed early release and late planting on one foot. The static floor
  anchors come from the contact poses. Object Mode remains flight-only.

- **30.5 standing support.** In Pose Mode select Auto Balance Pose →
  Keep Within Support. Choose independent foot IK controls outside the hip and
  chest chains, with local Y toward the toes. Start on a common flat surface
  with both soles down. Set the distance from the targets to the soles under
  Soles and Contacts. White outlines mark contacts, blue the support boundary
  and green the safe inset. The orange cross is the projected mass center.
  Override First or Second foot contact over an inclusive frame interval
  if automatic heel/toe detection misses a roll. The last matching override
  wins. Both feet in the air suspend corrections. Muting or stopping restores
  the authored lean. The legacy captured-center mode is still available.

- **30.6 side step.** Live posing reacts to the current stance. Preview Keyed
  Balance reads ahead by Anticipation Frames, then eases the shift back out
  during replanting. The preview changes pelvis location only. Use independent
  foot IK and key any necessary knee bend or vertical reach. Stop live posing
  before building. Return to Original to edit or start another live session.
  On Relay the support foot stayed within 0.036 mm of its target. Largest
  projected error was 0.041 mm. Live and keyed poses agreed within 1 mm at
  frame 27. Local background timing was 3.4 ms for 15 live solver updates
  and about 71 ms for a 55-frame preview, excluding viewport redraw.
  Restoring a cancelled pose removed the correction. A two-foot hop received
  no standing correction in flight. These are quasi-static guides on a flat
  floor, not dynamic stability predictions.


- **30.7 lifecycle and scripting.** Verified [the optional Python API](../ANIMATION_PREVIEW_API.md)
  with no editor selection. An Action shared between two slots exposed a
  stale preview in the old switch and bake operators. These now require the
  same Action and slot. The sidebar retains the last flight per slot.
  Always return to Original before changing Actions manually, especially
  when a location channel is unkeyed. Switching via Blender's own Action menu
  bypasses restoration of the unkeyed components.
  In a disposable Gu 5.3.1 window, tested flight → undo → redo → bake →
  undo → Original. On Relay select Step L at frame 0, choose Live Foot
  Balance → Pin Foot and Start Live Balance, drag up, then Escape. Repeat
  under Auto Balance Pose → Keep Within Support → Balance From Current
  Stance. Both tests moved the pelvis during the drag, restored it within
  1 mm and removed the helper constraints on stop. Verified both demo files
  and their compare buttons after reopening in the installed build.
  The four background scripts passed 30 checks. The foreground
  [undo and modal drag test](../../tests/python/bl_animation_preview_undo.py)
  passed three more. All 35 tetrahedral CTests passed in one run.

## Reproduce the two review shots

Use the installed Gu executable from the repository root. Choose new output
paths for the examples below. Both files open on a physics preview. Press
Space to play. Select Original to change the performance, then Rebuild Preview
for the jump or Preview Keyed Balance for the step.

```sh
~/Projects/build_gu/bin/blender --background --factory-startup --python-exit-code 1 --python tools/armature_preview/stance_demo.py -- jump /tmp/RelayJump.blend
~/Projects/build_gu/bin/blender --background --factory-startup --python-exit-code 1 --python tools/armature_preview/stance_demo.py -- step /tmp/RelayStep.blend
```

The standing example uses a biped with independent ankle controls. No
Gnarly control rig or moving skateboard is required. Automatic stance
uses two foot targets on a common plane. Generalized flight still works
with a plain object or any number of mass-bearing segments.
