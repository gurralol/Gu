# Native liquid physics for BlendPhys

**Phase 6 complete.** The Liquid modifier runs on CPU or CUDA in the
[shared character solver](PHYSICS_PLAN.md). Fluid (Mantaflow) remains available for
existing liquid scenes, smoke and fire. Preserve its Python API, files and caches.
Native Liquid must work in builds without Mantaflow.

**First scene.** Fill a tank with a closed mesh, click Liquid, add an ordinary
Collision tank and a light active rigid cube, then play. The cube displaces
water, bobs and settles. Pushing it down makes a wave. Bake the group once,
scrub backwards and render the same motion.

**Character scene.** A soft ball splashes beside a hanging sleeve and hair
guides. The sleeve moves, darkens where it gets wet and hangs heavier. The
guides gather and drip. Moving either the ball or the cloth moves the water.

## Follow the other physics modifiers

| Where | Behaviour |
| --- | --- |
| Physics Properties | Add and remove Liquid on a mesh beside Cloth, Tetrahedral Soft Body and Strand. Reuse the stack's viewport and render toggles. Keep the existing Fluid entry distinct and explain both in tooltips. |
| Preset and Material | Lead with the shared preset selector. Default to Water. Show Density in kg/m³ and other physical properties as they become functional. Presets affect material only and show Custom after edits. |
| Shape | Start with the evaluated closed volume entering the modifier at the group's start frame. Show particle spacing in scene units and an estimated particle count. Configure continuous emission and drains here. |
| Collisions | Reuse Object Collisions, the built-in floor and existing filtering where applicable. Ordinary Collision objects are one-way boundaries. Enabled bodies in the same group exchange forces. Liquid density constraints remain active when object contacts are off. |
| Advanced | Keep local solver iterations here. Omit pins, attachments and self-collision controls that have no equivalent for moving liquid particles. |
| Simulation Group | Reuse the group footer, baked-state locks and assignment UI. Respect scene and group switches, inherited settings and group overrides. |
| Scene → Simulation | Follow [world settings](WORLD_SETTINGS_PLAN.md) for quality, substeps, device, range, collider collection, baked inputs, storage, slots, bake and free. No extra domain object, per-liquid timeline or second bake. |
| Receiving bodies | Add Liquid Interaction only where supported. Put absorption, drying and wet response on the material getting wet. Reuse property weights where available. Leave dry behaviour unchanged. |

For the first release, one Liquid volume owns the water in a group. Use separate
groups for independent tanks. Diagnose a second volume in the same group or
conflicting simulation modifiers on the source. Never silently pick a winner.
Use the scene's existing unit and timestep conversions. Particle spacing sets
spatial resolution independently of the group's time quality.

## Implementation rules

Work on `blendphys`. Never push to `origin`. Make one buildable, tested commit
per numbered step with a title such as `Liquid: 1.1 Add tank fixtures`. Tick its
box in that commit and record measured results or limitations here. Keep new
controls hidden until the corresponding behaviour works.

- Start with `MOD_strand.cc` and `MOD_physics_world.cc` in
  `source/blender/modifiers/intern/`. Keep `MOD_liquid.cc` a thin adapter.
  The scene evaluates the group once and publishes geometry to the modifier.
- Keep the CPU reference in `source/blender/simulation/` beside
  `SIM_xpbd_world.hh` and `intern/xpbd_world.cc`. Keep DNA, RNA and depsgraph
  access outside the solver. Use separate liquid particle storage so particle
  counts can change without renumbering pins, attachments or body points.
- Extend `PhysicsMaterialPreset`, `PhysicsGroupFooter` and collision helpers in
  `scripts/startup/bl_ui/properties_physics_common.py`. Check preset operators,
  modifier registration, DNA/RNA, file I/O and both add paths together.
- Add `physics_liquid_*.py` in `tests/python/modeling/modifiers/` and register
  as `modifier_physics_liquid_*` in `tests/python/CMakeLists.txt`. Run focused
  solver tests and the existing suite after each step. Include the Mantaflow
  cache test when enabled. Confirm the new tests appear in CTest.

```sh
ctest --test-dir ~/Projects/build_blendphys -C Release \
  -R '^(modifier_(tetrahedral|physics)|physics_cuda_drop|physics_fluid_cache)' \
  -j 4 --output-on-failure
```

## 1. Prove the solver before adding public settings

- [x] **1.1 Establish repeatable measurements.** Build small CPU fixtures for
  still water, a dam break, a translating wall and a floating cube. Specify
  dimensions, particle spacing, timestep and fixed sampling order. Record
  reference dry-body trajectories and the cost of an empty liquid path.
  Define the occupied-volume estimator independently of particle mass and
  render meshing. Compare a matched Mantaflow tank where practical.
- [x] **1.2 Solve a closed tank.** Prototype [Position Based Fluids](https://mmacklin.com/pbf_sig_preprint.pdf)
  inside the shared substep. Sample equal-mass particles, build a deterministic
  spatial neighbour index, predict motion, project density with boundary
  contributions and update velocities. Handle isolated particles and zero
  neighbours. Test rest, release and settling at two spacings and two group
  qualities. Measure interior compression separately from free-surface error.
- [x] **1.3 Prove two-way displacement.** Couple sampled rigid boundaries to
  the density and contact solve. Apply reaction impulses and torque at the
  contact points. Test a half-density cube, a sinking dense cube and an
  off-centre impact. Compare with a prescribed moving wall. Avoid adding a
  separate buoyancy force on top of pressure. Check momentum in a gravity-free
  isolated pair and ensure retries restore both sides.
- [x] **1.4 Decide whether to proceed with PBF.** Publish results for the same
  fixtures, including particle counts, memory and median and slow-frame times.
  Proposed targets over 10 seconds at the documented reference settings are
  zero escaped particles in a sealed static tank, under 5% settled volume
  drift, and a half-density cube resting 40–60% submerged by volume. Require
  finite results, repeatable replay and no measurable dry-scene regression.
  If these fail, isolate boundary, resolution and convergence errors. Compare
  a particle/grid pressure solve on the same fixtures before choosing the
  production method. Record the decision before exposing solver-specific UI.

## 2. Make Liquid a normal simulation group member

- [x] **2.1 Evaluate a liquid source.** Add internal modifier data, defaults,
  copy/free, serialization and scene membership. Handle liquid-only and
  liquid-plus-rigid groups, keeping rigid-only worlds unchanged. Sample the
  incoming mesh once in world space. Check open meshes, empty fills, excessive
  counts, non-uniform transforms and upstream edits. Publish a diagnostic
  vertex mesh with stable particle IDs and velocities. Test undo, duplication,
  disabled modifiers and evaluation order without dependency cycles.
- [x] **2.2 Integrate collisions.** Support the floor, static and animated
  Collision meshes, group filters and live rigid bodies. Use swept tests or
  bounded retries for thin moving walls. Verify disabled contacts, collider
  collection overrides, moving containers and one-way baked solid inputs.
  Report insufficient resolution with the affected object and a remedy.
- [x] **2.3 Extend group replay and baking.** Version the liquid records.
  Store member identity, particle IDs, positions, velocities and restart state
  in the same group sample as the bodies. Test live rewind, retries, memory
  and disk bakes, saved slots, rename, reopen, free and rebake. Reject missing
  or incompatible samples without displaying a stale frame. Preserve unrelated
  bakes and old dry caches. Initially report unsupported liquid-as-input
  requests explicitly. Follow existing group device policy and report the
  actual device for a CPU-only liquid group.
- [x] **2.4 Expose the workflow.** Implement the panels above. Verify preset
  isolation, baked locks, inherited quality, group switching and narrow layouts
  alongside Strand and Cloth. Show estimated memory and spacing before play,
  then live count and actual device. Run the first scene from a fresh file.

## 3. Deliver renderable water and character contact

- [x] **3.1 Reconstruct the surface.** Generate a mesh from cached particles
  with consistent normals, material assignment and interpolated velocity.
  Offer a particle preview and independent surface detail. Changing display
  or meshing must preserve the physics bake. Check still-water flicker, thin
  sheets, disconnected drops, empty frames and viewport/render agreement.
- [x] **3.2 Couple flesh and cloth.** Distribute boundary reactions through
  triangle weights to the existing simulation points. Handle embedded skin,
  pinned vertices, two-sided cloth and fast motion. Test a soft ball splash
  and a hanging sleeve, both free and pinned. Check equal and opposite
  reactions on free bodies and unchanged dry motion.
- [x] **3.3 Couple strands and hair.** Use segment radius and relative
  velocity for submerged drag and displacement. Preserve roots and taper.
  Check a swinging cord and Curves guides entering and leaving water.
  Verify that motion reaches attached bodies through existing constraints.
- [x] **3.4 Add material behaviour.** Implement and validate viscosity with
  a flow test and surface tension with a resting drop. Add Oil and Syrup
  presets only for supported ranges. Repeat tests at two spacings and frame
  rates, and document approximations in tooltips.

## 4. Wet surfaces and moving sources

- [x] **4.1 Track surface wetness.** Accumulate contact and drying over
  simulation time on receiving meshes and curves. Publish an optional 0–1
  point attribute for shaders with an explicit name-conflict policy. Preserve
  existing Dynamic Paint outputs. Cache wetness, test scrubbing and show a
  sleeve darkening and drying. This first effect transfers no water mass.
- [x] **4.2 Support changing particle counts.** Add animated inflow, inherited
  velocity and drains. Persist emission remainders and ID allocation. Define
  birth and death during interpolation. Test empty-to-full-to-empty playback,
  render subframes, restart and a mass balance against sources and sinks.
- [x] **4.3 Absorb and release water.** Track retained mass separately from
  visual wetness. Transfer momentum, update effective masses without changing
  dry presets or pins, and release drops when saturated. Account for evaporation.
  Test a soaked towel against a waterproof one and balance free, retained,
  emitted, drained and evaporated mass across save and replay.
- [x] **4.4 Add wet hair cohesion and fabric adhesion.** Bound clumping and
  sticking, release as surfaces dry and guard against self-contact instability.
  Run the character scene. Compare [wet hair](https://uwspace.uwaterloo.ca/items/8daab7dd-fcb3-44a8-b9d7-7c195b286448)
  and [wet fabric](https://www.cs.columbia.edu/cg/wetcloth/index.html) examples.

## 5. Scale up after profiling

- [x] **5.1 Profile full shots.** Separate neighbour search, density, boundary
  coupling, meshing, transfers and cache I/O. Compare tank and character scenes
  at three resolutions. Record hardware, time per frame and peak memory.
- [x] **5.2 Accelerate measured bottlenecks.** Follow the existing CPU, Auto
  and CUDA paths. Keep coupled bodies synchronized through each substep.
  Compare conservation, motion tolerances, device reporting, replay and
  low-memory behaviour against CPU. Evaluate sparse tiles for surface
  extraction only if dense grid allocation dominates.
- [x] **5.3 Evaluate secondary effects.** Derive optional spray, foam and
  bubbles from recorded motion without changing the primary bake. Test stable
  IDs, reproducible playback and bounded memory. Document final shot settings.

Separate future proposals include multiple interacting liquids, Mantaflow
field sampling and gas solver changes. The first release can ship after
phase 3 with a single initial volume, two-way contact and a renderable surface.

## 6. Native CUDA Liquid

Reuse Scene → Simulation → Device, the existing CUDA driver and the group
cache. Keep the CPU reference available. Expose a CUDA result only when the
backend can execute the requested shot. Keep particle state on device between
substeps where possible and synchronize before host operations and checkpoints.

- [x] **6.1 GPU storage and device selection.** Allocate particle buffers per
  world, integrate a free drop, check CPU motion and report the active device.
- [x] **6.2 Parallel neighbour search.** Hash occupied cells on device, check
  exact coordinates and preserve deterministic traversal across collisions.
- [x] **6.3 Density and materials.** Implement prediction, density projection,
  viscosity and surface tension. Compare closed and free water against CPU.
- [x] **6.4 Boundaries and rigid bodies.** Handle swept collision meshes, floors
  and two-way pressure and impulse exchange with moving rigid bodies.
- [x] **6.5 Character coupling.** Synchronize cloth, soft bodies, strands,
  wetness, absorption, release and evaporation during each shared substep.
- [x] **6.6 Changing counts.** Support moving emitters, inherited velocity,
  drains, stable IDs, bounded allocation, checkpoints and replay.
- [x] **6.7 GPU surface and whitewater output.** Accelerate reconstruction
  and secondary classification from recorded positions and velocities.
- [x] **6.8 Tune and validate.** Compare CPU, Auto and CUDA, memory pressure,
  subframes, restarts and the full shots. Measure 1k, 10k, 50k, 100k and
  500k particles on the RTX 4070. Document limitations and fallback.

## Phase 1 measurements

**1.1** Configure with `-DWITH_XPBD_LIQUID_TESTS=ON`, build
`xpbd_liquid_test` and run `ctest -R modifier_physics_liquid_cpu`. The prototype
has no Python interface. Release on Ryzen 9 3900X, dry rigid integration and
velocity reconstruction with trajectory checks took 120–127 ns/step over
1.2 million steps. From 0.45 m at 120 Hz the cube reached −4.495875 m at 1 s.
Tank side 0.6 m, fill depth 0.3 m, dam half-width and full height, wall travel
0.06 m in a one-second cosine cycle, cube side 0.3 m. Sample cell centres in
x-fastest order at 75 and 50 mm. Compare the union of circumspheres on a
quarter-spacing grid to its initial value. This measures changes in the
occupied envelope, including gaps and surface roughness, independently of mass.
Mantaflow has no matching two-way rigid fixture. Keep its cache regression.

**1.2** Release CPU, five pressure iterations, two seconds per case. All twelve
closed-tank runs retained every particle. Largest absolute envelope change at
rest was 2.08%, after release 1.99%, moving wall 2.58%. Peak sampled interior
compression in the 50 mm dam fell from 5.80% at 120 Hz to 1.71% at 240 Hz.
These are short tests. The ten-second decision uses separate results below.

**1.3** The original Poly6 prototype could support the dense cube too high
(81% submerged at 75 mm). Increasing its radius to 1.7 and 2 spacings gave
10% and 21% short resting volume loss. The reference now uses a Wendland C2
kernel with two-spacing support and a quarter-spacing hard contact limit.
The pressure layer accounts for the rest of the displacement. No buoyancy
term is added. In the 120 Hz, ten-second test the 500 kg/m³ cube settled
44.84% and 48.57% submerged at 75 and 50 mm. The 1500 kg/m³ cube reached
98.60% and 100%. A layer of particles still separates it from the bottom.
The estimate uses the mean perimeter waterline and 32³ samples of the rotated
cube. Off-centre impact, prescribed boundary, shared world advance and
checkpoint retry passed. Coupling currently covers one oriented box only.

**1.4 Decision. Continue with PBF for Phase 2.** All reference thresholds
passed on the small CPU tanks. Retain the five-iteration Wendland solver as
the comparison point for future work. Revisit the pressure method if larger
fills, thin moving colliders or deformable contacts fail these checks.

Release on Ryzen 9 3900X. Each run covers ten seconds at 120 Hz, five
substeps per 24 fps frame. Times are median / 95th percentile milliseconds
per simulated frame, excluding diagnostics, meshing and Blender evaluation.
The table reports final envelope change for the open water tests and the
submerged volume fraction for the cube tests.

| Fixture | 256 particles, 75 mm | ms/frame | 864 particles, 50 mm | ms/frame |
| --- | ---: | ---: | ---: | ---: |
| Still tank | −2.14% | 2.66 / 3.17 | −2.24% | 12.67 / 13.31 |
| Dam break | −2.38% | 3.05 / 3.58 | −2.52% | 16.68 / 17.47 |
| Moving wall | −2.35% | 2.57 / 2.82 | −2.39% | 16.75 / 17.32 |
| Light cube | 44.84% | 3.19 / 3.36 | 48.57% | 15.55 / 15.85 |
| Dense cube | 98.60% | 2.94 / 3.27 | 100% | 16.86 / 17.84 |

Particle count stayed constant with no escapes. The largest sampled interior
compression was 4.73% in the fine dam break. At 240 Hz the two-second
comparison gave 1.28% in that case. The test process peaked at 9,884 KiB
RSS including the executable and fixtures, measured with `/usr/bin/time -v`.
The original dry integration loop took 118 ns/step. Interleaving 20 runs of
the rigid world with no liquid and an empty tank gave identical motion and
median times of 47.52 and 47.66 µs per 120 ticks. Timings are indicative
because other physics tests were running.

The closed tank clamps particles to its walls. Its containment result says
nothing about thin triangle meshes or high-speed tunnelling. The envelope
estimate includes surface roughness. The coarser cube floats too high by about
five percentage points. Keep the finer run for comparison when integrating
scene collisions.

## Phase 2 results

- **2.1** A closed fill publishes a vertex per particle with point attributes
  `id` and `velocity`. The source test covers non-uniform transforms, mesh edits
  earlier in the stack, disabled output, duplicate objects, undo and file I/O.
  The sampler limits the bounding grid to one million cells. Start playback at
  the group start frame for animated inputs. A cold live evaluation samples the
  mesh available on the first evaluation and refreshes it at the start frame.
- **2.2** Tests exercise the floor, swept moving walls, a moving container,
  contact filters, a baked cloth boundary and a live rigid cube. Triangle
  contacts scan faces after a collider bounds check. Detailed collision meshes
  and large fills need further performance testing.
- **2.3** The group stores a versioned `@liquid_v1` member. Each particle's
  fixed index identifies a pair of world-space position and velocity records.
  Memory and disk replay, partial rebake, missing frames, slot switching and
  reopening after rename are covered. Liquid groups use the CPU and cannot yet
  provide baked motion to another group.
- **2.4** In a fresh scene, 256 particles at 75 mm spacing support a 13.5 kg,
  30 cm cube in an open Collision tank. Its center falls from 0.45 m to
  approximately 0.295 m by frame 48. Replaying frames 48, 12, 27 and 1 from
  the group bake matches live particle and cube positions within 0.00001 m.
  The UI test also checks an invalid bake followed by a corrected fill, presets,
  group overrides and baked locks. Checked the panel at 179 and 310 pixels.
  State memory excludes neighbors, solver scratch space and cache history.
  Renderable surfaces and live deformable coupling remain in Phase 3.

The Release build with Mantaflow enabled passed all 90 tests in the suite
above across batches, including all five Liquid tests. The CUDA jiggle
stability test passed in isolation after the combined run was interrupted.
A separate build without Mantaflow has not been tested.

## Phase 3 results

- **3.1** Particle output remains the default. Surface, Fine and High sample
  a compact world-space density field at two, three and four samples per
  spacing. Shared tetrahedron edges give a closed mesh using the first
  material slot and interpolated point velocity. The surface test covers
  stationary sheets, two separate drops, empty frames, switching detail
  on a bake, replay and matching render and viewport positions. The Phase 2
  tank at frame 12 rendered with 23,524 triangles from 256 cached particles
  at Fine. Surface topology can change between frames. Grids exceeding four
  million occupied samples fall back to particles with a modifier error.
- **3.2** Live triangle contacts use swept barycentric weights and inverse
  masses. Embedded point reactions use the existing attachment transfer.
  Tests cover free and pinned balls and sleeves, including edge-first entry.
  Contact from either side conserved free-body momentum within 1e-12 in the
  isolated triangle fixture. Rim contact uses the closest edge at the end of
  each substep, so thin, fast features can still need more substeps.
- **3.3** Strand segments use the closest point, local radius and relative
  displacement. Taper follows rod-chain rest length. The 11 focused tests
  passed, including immersion and exit of a cord and Curves guide, anchored
  roots, and motion reaching a cloth tag with its own collisions disabled.
  Drag is a bounded substep approximation across one particle spacing.
  Segment contact is discrete. Use more substeps for fast, narrow guides.
- **3.4** Water, Seawater, Oil and Syrup are illustrative presets. Symmetric
  velocity diffusion approximates dynamic viscosity, and bounded pairwise
  attraction approximates surface tension. These are resolution-dependent
  models. Pre-existing files load the new fields at zero to retain their
  original behaviour. Apply a preset to opt into the new material response.
  A counter-flow test at 10 and 20 mm, each at 24 and 48 fps with five
  substeps per frame, retained the most shear energy for Water and the least
  for Syrup. A 27-particle drop at 6 Pa·s and 0.072 N/m contracted to
  91.8–97.2% of its initial RMS radius after two seconds, with peak final
  speeds under 0.0006 m/s. The shader is assigned separately in Material
  Properties and is independent of the physics preset.

Focused tests ran at each step. The final Release build passed 93 distinct
tests across batches, including eight Liquid tests and Mantaflow cache replay.
CUDA regressions that ran out of device memory passed on individual retries.
Liquid itself still runs on the CPU.

## Phase 4 results

### 4.1 — Track wetness on receiving surfaces

Cloth, Strand and Tetrahedral Soft Body opt in independently. Contact accumulates
once per tick and dries linearly. Existing attributes win on a name conflict.
No mass changes. Wetness, the eight preceding liquid tests and group compatibility
passed after fixing evaluated Cloth copies and sampling the short contact at frame 5.
The guided sleeve bake rendered with Cycles CUDA on an RTX 4070. Peak wetness
was 0, 1, 0.705 and 0 at frames 1, 17, 30 and 62 respectively.

### 4.2 — Support animated inflow and drains

All ten Liquid tests passed. At 24 fps a 36 particles/s tap filled a six-particle
budget in four frames, drained and restarted with new IDs. Inherited velocity
was 4.8 m/s for a 9.6 m/s source at 50%. Memory and disk replay, render
subframes and partial rebakes agreed. Birth and death take effect at the
later cached sample. Live sources transform their start mesh, with a horizontal
world drain. Each variable frame reserves the full budget. Excess births are
discarded with a warning and IDs stop at 2²⁴ for exact float storage.

### 4.3 — Transfer water mass and momentum

All 11 Liquid tests passed. A five-particle tap left five free particles
on the waterproof trial. The absorbent towel held up to four at once and
evaporated all five. At capacity one, five reached the drain. Released
drops can touch a surface again. Each point stores whole particles of mass
density × spacing³ and publishes liquid_retained_mass in kg. A full point
sheds a particle on losing contact, others evaporate one per configured
interval. The native test checks momentum, drop speed, dry mass recovery
and pin invariance. The towel balances all five categories across replay.

### 4.4 — Add wet guide cohesion and fabric adhesion

Wet Clumping and Wet Adhesion default to zero. Both pieces must opt in.
Each point can attract one point on a different connected piece within half
a particle spacing. The correction scales with wetness and closes at most
10% of the available gap per tick. The test compares enabled and disabled
guides and patches, checks drying and excludes a single folded guide.
Saturated drops take 0.1 seconds off contact to form, reducing repeated
capture between neighboring guides.

The [hair study](https://uwspace.uwaterloo.ca/items/8daab7dd-fcb3-44a8-b9d7-7c195b286448)
models film transport along strands and liquid bridges. The
[fabric study](https://www.cs.columbia.edu/cg/wetcloth/index.html) models
flow through porous fabric. Here wet points approximate gathering and
dripping. There is no film transport, pore pressure or wicking. Coarse
particles can stretch light guides. The example uses stiffer, heavier guides.

The baked 36-frame soft ball, sleeve and nine-guide scene reopened with
133 free + 79 retained + 31 evaporated = 243 initial particles at frame 36.
Cycles rendered the splash on the RTX 4070. The final Release build passed
97 distinct tests across batches, including 12 Liquid tests, CUDA regressions
and the Mantaflow cache test. The coupled solver still uses the CPU.

## Phase 5 results

### 5.1 — Full shots before optimization

Linux Release, Ryzen 9 3900X, 32 GiB RAM, six Blender threads. RTX 4070
available, CPU solver, no GPU transfers. One fresh process per run.
Use a single Liquid in the first simulation group. The driver frees its
bake in memory, checks particle balance, hashes positions across all frames
and replays Surface output. It does not save the opened file.

```sh
BLENDPHYS_LIQUID_PROFILE=1 ../build_blendphys/bin/blender -b -t 6 --factory-startup \
  --python-exit-code 1 --python tests/performance/liquid_shot.py -- "Liquid - Phase 4.blend" .05 CPU
```

Tank is the 48-frame Phase 2 scene. Character is the 36-frame Phase 4 scene.
Times are ms per frame. RSS is peak process memory in MiB on Linux.

| Shot | Spacing | Initial | Bake | Surface replay | RSS | Search | Pressure | Contacts | Mesh | Copy | Read | Write |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Tank | .100 | 108 | 8.51 | 5.75 | 381 | 2.54 | .22 | 5.13 | 2.41 | .002 | .004 | .002 |
| Tank | .075 | 256 | 22.26 | 11.12 | 404 | 9.08 | .62 | 11.82 | 4.84 | .004 | .007 | .004 |
| Tank | .050 | 864 | 84.82 | 24.26 | 443 | 43.95 | 2.34 | 37.22 | 13.75 | .010 | .019 | .010 |
| Character | .100 | 72 | 80.87 | 1.99 | 306 | .88 | .04 | 56.81 | 2.23 | .007 | .012 | .006 |
| Character | .075 | 128 | 129.10 | 2.62 | 308 | 1.72 | .08 | 103.34 | 2.90 | .008 | .013 | .008 |
| Character | .050 | 576 | 489.86 | 9.61 | 329 | 12.45 | .55 | 454.51 | 9.84 | .018 | .026 | .016 |

Bake and surface replay are wall times. Stage counters cover the whole process,
including setup, validation and both playback passes, so they need not sum to
wall time. Search includes the fused density kernel. Pressure measures density
projection. Copy covers packing and publishing liquid records. Read and write
measure group point-cache calls. All 12 Liquid tests passed. Prioritize swept
surface rejection and neighbour lookup. Meshing did not dominate these shots.

### 5.2 — Reduce CPU contact and neighbour costs

Check swept intervals against the current triangle and particle endpoints
before finding cubic roots. Use a power-of-two hash table while checking exact
cells and retaining pair order. No new per-face workspace or device buffers.
All six full-shot hashes of particle positions matched 5.1 bit for bit.
At .100, .075 and .050 the character averaged 39.07, 48.10 and 120.02 ms
per bake frame. Tank times were 7.28, 21.76 and 73.48 ms. These are single
runs with tests running concurrently. At .050, character contact time fell
from 454.51 to 78.28 ms/frame. Search still costs 45.96 ms/frame on the
fine tank, so a separate lookup speedup has not been demonstrated.

All 12 Liquid tests passed. CPU, Auto and CUDA requests keep coupled groups on
the CPU throughout each tick and report CPU. A five-particle budget under
continuous inflow produced identical IDs, velocities and positions across
devices and replay, also with CUDA devices hidden. This exercises the allocation
limit and device fallback. Actual host exhaustion was not forced. No GPU solver
kernels or sparse mesh changes were introduced.

### 5.3 — Evaluate secondary effects

Choose **Liquid → Output → Whitewater Points** on a bake. Instance on the
vertices or use Mesh to Points with the point attribute `radius`. The point
`id` and `velocity` follow the parent. Filter integer `whitewater_type`
for spray (1), foam (2) or bubbles (3). Switching back to Surface reuses
the same bake. The Liquid particle count always describes the primary water.

The evaluator searches within two spacings. Fast isolated particles produce
spray. High relative motion produces foam near an exposed surface and bubbles
in the interior. The speed threshold is √(9.81 × spacing in meters). This
is a visual heuristic using Earth gravity, independent of the scene gravity.
There is no independent lifetime, buoyant bubble transport or feedback.
A point can change class or disappear between frames. Memory is linear in
the current primary count, with at most one secondary point per parent,
no pair list and no secondary frame history.

The Phase 5 example uses the Phase 4 bake, 243 initial particles at 0.06667 m,
three group substeps, 24 fps and 36 frames. A Geometry Nodes modifier displays
points with a material keyed by type. The opening frame was empty. Frame 9
gave two spray, 17 foam and three bubble samples. Reopening and switching to
Surface produced 12,420 faces, then switching back restored the point display.
The separate combined preview overlays a snapshot of the same frame's surface.
The native test includes a still grid, an agitated interior, exposed points
and 8,192 widely spaced drops. Animated inflow and drain tests verify surviving
parent IDs, fractional playback, save/reopen and unchanged primary positions.
All six shot trajectories also matched the original CPU hashes when requesting
CUDA with the final evaluator.

The full suite passed 98/98, including CUDA and Mantaflow cache replay.
All 13 Liquid tests also passed separately after tuning the foam threshold.

## Phase 6 results

### 6.1 — Allocate CUDA liquid state and integrate a free drop

The RTX 4070 passed the ten-frame single-drop CUDA test with three substeps,
including evaluated device reporting and CPU position and velocity agreement
within 1e-6. The first dispatch is restricted to an isolated particle.

### 6.2 — Build deterministic CUDA liquid neighbourhoods

Parallel cell insertion and ordered hash chains feed density and Jacobi
projection without storing all pairs. The 216-particle fall crossed grid
planes, matched CPU within 1e-6 and repeated exactly on CUDA.

### 6.3 — Solve density, viscosity and surface tension on CUDA

The RTX 4070 matched a 64-particle floor test with viscosity 6 Pa·s and
surface tension 0.072 N/m within 1e-5 over ten frames. Prediction, pressure,
projection, floor friction and velocity updates execute on device. Pointer
swaps retain state between ticks of each advance, with host checkpoints for
seeks and retries.

### 6.4 — Project swept walls and couple rigid bodies on CUDA

The RTX 4070 passed a plane sweeping through the fill in one frame and
a dynamic 13.5 kg box over 256 particles. Box height and minimum particle
height agreed with CPU within 1e-5. The GPU uses analytic rigid contact
geometry with a fixed-order force and torque reduction. Recursive compounds
and host-only rigid BVHs are outside this geometry path.

### 6.5 — Exchange CUDA liquid impulses with character surfaces

The CUDA contact pass evaluates moving faces, edge contacts and tapered
segments. One warp rejects disjoint faces and serializes conflicting updates
in particle order. The shared world receives positions and exposure before
material constraints. CUDA deformable, strand, wetness and comparison tests
passed, including a one-particle towel with matching retention, release and
evaporation counts. The ordered contact pass favors reproducibility over
throughput.

### 6.6 — Compact, retain and emit CUDA water in stable ID order

All nine CUDA cases passed. The ordered exchange kernel captures momentum,
updates effective inverse masses and accounts for release, evaporation,
drainage and transformed source samples. Variable groups reserve capacity,
synchronize counts and material state each tick, and replay using the same
host records as CPU. Tests include empty frames, a saturated five-particle
budget, disk and memory playback, subframes, save/reopen and partial rebakes.
The general CPU tests no longer request CUDA implicitly.

### 6.7 — Reconstruct liquid surfaces and classify whitewater on CUDA

All 11 CUDA Liquid cases passed on the RTX 4070, including surface and
whitewater playback. Reopened CUDA bakes can reconstruct from cached position
and velocity pairs without advancing the simulation. CUDA evaluates the field
and emits triangle edges. The host welds shared vertices and builds the Blender
mesh. Above four million grid samples or on allocation failure, a modifier
warning explains the switch to sparse CPU reconstruction.

### 6.8 — Select CUDA for large fills and validate full shots

Choose **Scene → Simulation → Device**. CPU keeps the reference solver.
Automatic tries CUDA for fixed fills of at least 4,096 particles without
other bodies or sampled colliders. The built-in floor is supported. Small,
coupled and variable-count groups stay on CPU in Automatic. Explicit CUDA
also runs these groups and reports unsupported rigid shapes or device
failures. The group device indicates the active solver during live evaluation.
Bakes still use the shared cache and can be replayed without a GPU.

The threshold is a conservative choice between the two smallest measurements.
Timings below are Linux Release on a Ryzen 9 3900X and RTX 4070, six Blender
threads. The scale case is a falling block, 0.03125 m spacing, one scene
substep and particle output. Values are median evaluated frame time in ms for
frames 3–5, excluding startup. They include host and dependency graph work.

```sh
../build_blendphys/bin/blender -b -t 6 --factory-startup --python-exit-code 1 \
  --python tests/performance/liquid_scale.py -- CUDA AUTO CPU
```

| Particles | CPU | CUDA | Auto | CPU time / CUDA time |
| ---: | ---: | ---: | ---: | ---: |
| 1,000 | 10.67 | 9.88 | 10.69 | 1.08× |
| 10,000 | 149.79 | 23.22 | 23.50 | 6.45× |
| 50,000 | 743.12 | 79.00 | 78.69 | 9.41× |
| 100,000 | 1,607.95 | 142.20 | 141.25 | 11.31× |
| 500,000 | 8,171.93 | 638.81 | 638.86 | 12.79× |

Full shots used the Phase 5.1 driver, with the live device checked before
baking. The entries give bake / surface replay in ms per frame.

| Shot | Initial | Spacing | CPU | CUDA | Auto (CPU) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Tank, 48 frames | 256 | .075 | 15.94 / 10.56 | 50.32 / 8.13 | 15.99 / 10.69 |
| Character, 36 frames | 243 | .06666667 | 49.48 / 4.37 | 118.80 / 8.06 | 49.13 / 4.54 |

All frames balanced the water counts and produced finite positions. Both
CUDA shots repeated with identical position hashes across fresh processes.
Auto matched CPU exactly. CUDA and CPU differed over the full trajectories.
Short comparisons use tolerances. The ordered contact and exchange passes
and host synchronization cost time on coupled scenes. The host still solves
the other bodies' constraints, integrates wetness and assembles meshes.

Auto also selected CPU with CUDA hidden and when the startup particle
allocation was denied. To reproduce the latter, set
`BLENDPHYS_CUDA_LIQUID_LIMIT_MB=0`. The limit applies only to initial particle
buffers. At 500k particles those buffers require about 80 MiB, excluding
the CUDA context, collision data, reconstruction and host cache. Physical
VRAM exhaustion was not forced. Later solver failures report an error.
Sparse reconstruction was checked with widely separated drops.

The Phase 6 example uses the Phase 4 character scene with 576 particles,
0.05 m spacing and High surface detail. A 36-frame CUDA bake reopened with
identical surface coordinates at frames 1, 36 and 10. Frame 10 rendered
with 82,996 liquid faces. With CUDA hidden the reopened bake also
produced 82,996 faces at frame 10.

All 109 tests in the implementation rules passed in 788.36 s, including
24 Liquid tests, CUDA jiggle stability and Mantaflow cache replay.
