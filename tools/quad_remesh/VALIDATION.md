# Quad remesh validation

## 1.1 Baseline

Started on blendphys at 7f898bb900e6 with 62 modified and seven untracked files
including unrelated changes in the sculpt editor and CMake lists. No staged files.
Ryzen 9 3900X (12 cores), 31 GiB RAM, Linux x86-64. Ninja Release daily build,
Python, MOD_REMESH and QUADRIFLOW enabled, GTests off. Rebuilt and installed with
four build jobs. Both modifier_remesh tests passed.

The existing tools/sculpt_dev/test suite passed 32 of 33 tests. Before changing
any Blender source, bl_sculpt_advanced failed test_dynamics at line 54 comparing
ordinary and guide replay with exact array equality (638 / 28,227 values differ,
maximum absolute difference 2.3841858e-07). Keep this separate from new failures.

## 1.2 Inputs

Run fixtures.py in the daily build with -- followed by a fresh output directory and
the Native Studies directory. Frozen object-space triangle inputs (vertices / faces,
SHA-256 prefix) were Sienna 115200 / 230396 da89c1e91c3d, Sunstone 126978 /
253952 9b5741d40f0b, hair 4162 / 8320 99267c3e1bd7, sleeve 4160 / 8192
9faed4f5562b. Sienna includes the Lower lid layer. The synthetic ridges follow
the swept sections of fixtures.shape. Sunstone stays out of tuning.

## 1.3 Geometry checks

Run measure.py in Blender with -- followed by the inputs directory and one or
more output OBJs. Built-in tests detected crossing surfaces, unexpected bridges,
invalid indices, folded faces and duplicate edges. A unit square gave zero
surface and alignment errors. Compare the output topology against each fixture
(one closed sphere-like component for hair and portraits, one tube with two
openings for the sleeve).

Report the larger directed 95th percentile distance from sampled vertices to the
other surface in object units, before and after two Catmull-Clark levels. The
angle in degrees measures the nearest face's best aligned edge at samples
along the original lid and brow strokes or synthetic ridges. It is an alignment
proxy, not a measurement of uninterrupted edge loops. Check wireframes too.

## 1.4 Stock QuadriFlow

Seed 1, boundary preservation on, symmetry off. First automatic runs including
Blender startup. Time in seconds and peak RSS in KiB from GNU time.

| Case | Target | Actual | Time | RSS |
| --- | ---: | ---: | ---: | ---: |
| Hair | 500 | 530 | 0.75 | 304212 |
| Hair | 1000 | 472 | 1.03 | 321716 |
| Sleeve | 800 | 756 | 0.94 | 317944 |
| Sleeve | 1600 | 1508 | 1.31 | 349684 |
| Sienna | 2500 | 2023 | 4.71 | 615524 |
| Sienna | 5000 | 4276 | 4.65 | 622096 |

Repeating hair at 500 produced a byte-identical OBJ. Calibrated stock
results on the portrait at 2620 and 5343 faces measured 0.005142 and 0.002170
surface error before subdivision, 0.007807 and 0.003691 afterward.

## 2.1 Comparison protocol

From tools/quad_remesh in a fresh directory ROOT with inputs from fixtures.py:

    python3 compare.py ROOT baseline
    python3 controls.py ROOT/inputs/portrait.obj ROOT/controls
    python3 compare.py ROOT SOLVER

Replace SOLVER with the candidate. Keep timing logs and any unsuccessful
attempts. Use --holdout only after selecting settings. The command interface is
source triangle OBJ, destination OBJ, target faces, optional controls JSON.
For the stock reference set BLENDER to the executable if using a different build.
Run Blender in background with --factory-startup --python-exit-code 1 -P measure.py
-- ROOT/inputs followed by the selected result paths. Never mix a solver's attempts
with its final output. Compare final counts within 5%, otherwise mark them unmatched.
Retries calibrate by the ratio of requested to actual count. The automatic path
was exercised end to end on all six baseline and Instant Meshes inputs.
Solver builds and binary packages used by these tools are local comparison
dependencies. Check the upstream licenses and transitive dependencies before redistribution.

## 2.2 Openclare

Used the organic preset of the [0.44.0 C library](https://github.com/marcgardent/openclare/releases/tag/v0.44.0)
via openclare.py. The release includes the Rust solver, C header and GPL-3.0-or-later
license. Loading the verified shared library needs no Rust toolchain. Check the
archive hash in the driver before extracting it. Build from the same tag using
Cargo and the upstream C API instructions if modifying the library.

All six automatic outputs preserved components and openings. Sienna had fewer
damaged quads at the lips than stock. Guides, triangle groups and point density
are supported. An unlocked curve at full strength can change the layout. At
intermediate strengths the prototype fits a connected edge row with movement
limited to 35% of the shortest adjacent edge. The observed response is in 2.7.

## 2.3 QuadWild-BiMDF

Used version 0.0.2 with the organic preset and LEMON. See quadwild.py for
dependencies and build flags. The first run aborted after writing the mesh.
The local comparison patch fixes the missing success return. Complete times
including preparation and calibration were 7.95 / 12.84 s on hair, 4.20 / 4.56 s
on sleeve and 32.63 / 16.93 s on Sienna, coarse / fine respectively.

Maximum of directed p95 distances on Sienna rose from 0.001469 after remeshing
to 0.002562 after tracing. At the finer target, p95 edge midpoint error at
patch seams / interiors was 0.005290 / 0.003296 on Sienna (23 patches),
0.005415 / 0.006930 on hair (8) and 0.002511 / 0.006315 on sleeve (2).
Doubling density on 183 vertices inside Sienna patch 11 shortened that patch’s
target spacing by only 1.22%. The output remained byte-identical.

## 2.4 Extended QuadriFlow

Run extended.py from the daily checkout. The driver applies the trial patch in
a temporary tree. It links the existing static libraries and does not change
stock QuadriFlow. Directions and area-normalized spacing feed the subdivided work
mesh. Hierarchy weights change the resulting mesh at each tested guide setting,
but the measured lid angle does not improve consistently with strength.
The extracted sleeve retained both openings, including a separate small-rim
test at 60 quads. Untangling still left crossings in the finer portrait.

## 2.5 Instant Meshes

Used [Instant Meshes](https://github.com/wjakob/instant-meshes) at
7b3160864a2e1025af498c84cfed91cbfb613698 with its pinned recursive
submodules. With CMake 4 set CMP0042 to NEW in ext/nanogui/ext/glfw/CMakeLists.txt.
Configure with the following options and build with Ninja.

    -DCMAKE_POLICY_VERSION_MINIMUM=3.5 -DCMAKE_BUILD_TYPE=Release
    -DCMAKE_CXX_FLAGS='-include cstdint -include limits -include stdexcept -include algorithm -fpermissive -w'

Set INSTANT_MESHES to the executable and use compare.py ROOT instant. The first
500-face hair request yielded 2,000 quads after conversion. Recalibrating
against the converted result reached 494. All six final results were within
5% of the requested count. Some contained concave or folded corners.

## 2.6 Automatic comparison

Each row lists the measured output. An asterisk marks a count more than 5%
from the request. Stock sometimes missed too. Error columns use the 1.3
definitions. Faults are bad corners / intersecting pairs. Seconds and peak
RSS (MiB) include startup of each driver and its solver, excluding calibration
retries. These are different processes with different dependencies. Blender's
stock process starts with a much larger memory footprint. Compare topology
and shape at similar counts first.

| Case | Method | Quads | Angle ° | Raw | Subdivided | Faults | s | MiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| hair-1000 | baseline | 1010 | 5.28 | 0.01385 | 0.02198 | 0 / 0 | 1.29 | 347 |
| hair-1000 | extended | 777\* | 1.99 | 0.010584 | 0.016948 | 0 / 0 | 0.50 | 41 |
| hair-1000 | instant | 1022 | 8.5 | 0.009233 | 0.014631 | 1 / 0 | 0.09 | 10 |
| hair-1000 | openclare | 1015 | 2.95 | 0.006877 | 0.009021 | 0 / 0 | 1.46 | 85 |
| hair-1000 | quadwild | 1034 | 7.99 | 0.012619 | 0.019747 | 0 / 0 | 12.84 | 44 |
| hair-500 | baseline | 530\* | 5.67 | 0.014366 | 0.022556 | 0 / 0 | 0.74 | 297 |
| hair-500 | extended | 625\* | 7.33 | 0.017651 | 0.026428 | 0 / 0 | 0.39 | 35 |
| hair-500 | instant | 494 | 8.26 | 0.016837 | 0.025092 | 0 / 0 | 0.09 | 10 |
| hair-500 | openclare | 503 | 3.13 | 0.010559 | 0.014082 | 0 / 0 | 1.54 | 84 |
| hair-500 | quadwild | 508 | 7.7 | 0.020465 | 0.034001 | 0 / 0 | 7.95 | 44 |
| holdout-5000 | baseline | 4972 | — | 0.000821 | 0.001183 | 15 / 138 | 4.47 | 590 |
| holdout-5000 | extended | 3943\* | — | 0.001112 | 0.001668 | 0 / 170 | 3.86 | 289 |
| holdout-5000 | openclare | 4935 | — | 0.00053 | 0.000543 | 0 / 0 | 6.99 | 234 |
| holdout-5000 | quadwild | 4974 | — | 0.001804 | 0.002445 | 0 / 0 | 14.95 | 235 |
| portrait-2500 | baseline | 2620 | 21.82 | 0.005142 | 0.007807 | 4 / 0 | 4.25 | 603 |
| portrait-2500 | extended | 2236\* | 15.56 | 0.005092 | 0.008159 | 0 / 0 | 4.28 | 326 |
| portrait-2500 | instant | 2556 | 19.21 | 0.004629 | 0.007369 | 2 / 0 | 1.79 | 79 |
| portrait-2500 | openclare | 2517 | 17.7 | 0.004048 | 0.003554 | 0 / 0 | 7.18 | 160 |
| portrait-2500 | quadwild | 2447 | 8.62 | 0.006011 | 0.00877 | 0 / 0 | 32.63 | 215 |
| portrait-5000 | baseline | 5343\* | 17.96 | 0.00217 | 0.003691 | 23 / 56 | 5.79 | 615 |
| portrait-5000 | extended | 4308\* | 16.64 | 0.002567 | 0.004233 | 0 / 40 | 4.05 | 329 |
| portrait-5000 | instant | 5080 | 16.55 | 0.002268 | 0.003941 | 1 / 0 | 1.72 | 81 |
| portrait-5000 | openclare | 5055 | 12.38 | 0.002031 | 0.001804 | 0 / 0 | 11.43 | 234 |
| portrait-5000 | quadwild | 5074 | 10.44 | 0.004237 | 0.005843 | 0 / 0 | 16.93 | 215 |
| sleeve-1600 | baseline | 1593 | 6.68 | 0.009576 | 0.01288 | 0 / 0 | 1.31 | 343 |
| sleeve-1600 | extended | 1647 | 9.08 | 0.009557 | 0.012355 | 0 / 0 | 0.99 | 76 |
| sleeve-1600 | instant | 1563 | 6.66 | 0.009977 | 0.013191 | 0 / 0 | 0.16 | 12 |
| sleeve-1600 | openclare | 1620 | 7.3 | 0.005456 | 0.008703 | 0 / 0 | 1.04 | 76 |
| sleeve-1600 | quadwild | 1586 | 4.28 | 0.009913 | 0.013477 | 0 / 0 | 4.56 | 44 |
| sleeve-800 | baseline | 820 | 7.61 | 0.01444 | 0.020762 | 0 / 0 | 0.87 | 311 |
| sleeve-800 | extended | 738\* | 7.84 | 0.0152 | 0.021262 | 0 / 0 | 0.40 | 34 |
| sleeve-800 | instant | 806 | 7.27 | 0.01636 | 0.022447 | 0 / 0 | 0.09 | 10 |
| sleeve-800 | openclare | 817 | 7.57 | 0.010099 | 0.013793 | 0 / 0 | 0.93 | 75 |
| sleeve-800 | quadwild | 792 | 4.62 | 0.015221 | 0.021005 | 0 / 0 | 4.20 | 43 |

Generate the blind sheets with review.py OUTPUT.png followed by the matching
OBJ paths. Read OUTPUT.png.key after scoring. In the 2,500 portrait sheet D
retains a distinct lower eyelid and nostril after subdivision. E has smooth
rows but loses the eyelid. A twists across the nose. D and B follow the hair
well. All five preserve the two rims, with E particularly regular on the cloth.
The key was A stock, B extended, C Instant, D openclare, E QuadWild.

## 2.7 Controls on Sienna

Use controls.py followed by each adapter with the fourth positional argument
set to a control JSON file. Run evaluate_controls.py for the surface statistics.
Guide numbers measure the lid alone. Density columns count faces in two equal
regions, first painting +X dense and then reversing the paint.

| Method | Lid at 0 / 50 / 100% (degrees) | Dense +X | Dense −X |
| --- | --- | --- | --- |
| Extended | 16.25 / 22.33 / 13.91 | 44 / 53 | 30 / 86 |
| QuadWild | 14.76 / 14.76 / 14.76 | 40 / 31 | 36 / 42 |
| Openclare | 13.76 / 8.29 / 2.89 | 99 / 31 | 49 / 83 |

QuadWild responded to region borders (26.33° to 23.71°) but its lid outputs
were byte-identical across the three strengths. Its strict run produced 4,908
quads under a 4,999 limit. Symmetry was unsupported. The extended experiment
only mirrors a prepared hemisphere. Stock and Instant were automatic references.

Openclare Face Set alignment improved from 28.12° to 24.46° and distance from
0.014345 to 0.010738. Full quality exceeded a 100 s timeout but finished in
240.67 s, matching the faster draft mode on those metrics. Strict produced
4,994 quads. The full X symmetry run also timed out at 100 s. Draft symmetry
and strict retried from 5,116 to 4,790. Merging density-positive, groups,
guide-100 and symmetry-strict with draft enabled yielded 4,442 quads after
retry under the same 4,999 limit in 14.89 s. This illustrates the cost of
strict whole-mesh budgeting and the need for cancellation.

## 2.8 Selection

Select openclare 0.44.0. It improved hair and portrait flow over stock, kept
the sleeve open at both targets and gave the lowest post-subdivision error on
all six cases. Fine sleeve alignment lost 0.62° to stock. QuadWild had better
angles on the sleeve and portrait but lost eyelid detail, responded poorly to
localized controls and was less faithful to the reserved portrait. On Sunstone
openclare had no crossings and p95 error 0.000543 after subdivision versus
0.002445 for QuadWild and 0.001183 with 138 crossing pairs on stock. This
comparison does not establish parity with commercial tools on other models.

Use prepare_sdk.py ARCHIVE BUILD_DIR for the pinned Linux x64 package. Tested
repeat extraction against the trial binary byte for byte. It requires glibc
2.28 or newer. Builds without the optional SDK retain stock remeshing. Keep
the license with the library and include corresponding source and dependency
notices when preparing a distribution. Only the local Linux build was tested.

## 3 to 6.2 Native integration and viewport

The linked solver reproduced the seven automatic openclare OBJ files byte for
byte, including the reserved portrait. Regular capture passed layer gain,
visibility, solo, mask, placement and save/reopen tests. Multires passed the
fresh open ridge with viewport/sculpt/render levels 1/2/3, a hidden layer and
level zero. The first asymmetric cuff differed by 2.19% against the library's
2% tolerance and was rejected. The centered cuff yielded 780 quads under 801
with a welded X seam and two openings. The two-part case yielded 798.
Standalone validation passed the six automatic outputs of each finalist,
including open rims, and synthetic broken cases. The original 4,442 combined
result from 2.7 contained two mirrored concavities. The native validator
rejects these and retries from the original surface at a reduced target.

All four background tests passed. The first UI check confused a splash screen
and then a blue brush cursor with the turquoise wire. Startup dismissal and a
color-specific assertion corrected the test. The next check exposed a missing
scene restore when undo followed a sculpt mask step. Grouped scene snapshots
fixed undo and redo. Full viewport tests passed at 1180 × 815 and 1760 × 1060
with the latter using 135% UI scale. Simulated mouse events exercised guide
draw and erase, density, retry, stale Keep, cancel, discard, Multires, layer
visibility and undo/redo. Physical tablet input remains unverified.

## 6.3 Performance

Run profile_preview.py in a fresh factory-startup test window with simulated
events, followed by --, the portrait OBJ and a new screenshot path. On the
230,396-triangle surface, capture and launch took 2–3 ms. Time to a visible
5,055-quad wireframe was 7.26 s, 6.08 s and 6.37 s on three launches. Retry
through acceptance took 6.17 s. Sampling resolution was roughly 0.3 s.
Process RSS began at 828 MiB, peaked at 1,330 MiB and settled at 1,180, 1,222
and 1,216 MiB after keeping one object then discarding two further previews.
The process retains memory after a solve. This short run cannot establish a
long-term bound. It includes the UI, GPU driver, accepted mesh and undo data.

Integer search limits alone left dense X symmetry and combined controls over
120 s. For segmented or symmetric inputs at 100,000 or more triangles, ask
openclare for its first layout (draft). This skips alternative layout searches,
retaining strict counts, geometry validation and a recovery attempt. At 4,999
requested on Sienna this gave 4,790 quads with X symmetry in 15.48 s and 4,410
with combined controls in 24.89 s. Groups alone in Adaptive took 6.79 s.
Automatic unrestricted results remained byte-identical across all seven cases.

Stopping the native portrait worker after 0, 25, 200 and 1,250 ms took a further
2, 35, 1,613 and 282 ms respectively. The stage callback cannot interrupt every
library operation. A nearly perfect unmarked sphere spent about 15 s finding
directions, even in draft. Equatorial Face Sets brought this under a second at
a small cost in shape error. Leave that choice to the artist. Esc requests
cancellation without blocking the modal timer. File or mode teardown can still
wait for the worker to return.

## 6.4 Regression run

Both modifier_remesh tests passed in 6.15 s. tools/sculpt_dev/test passed all
37 tests in 109.18 s, including the four new cases, native sculpt, masks, Face
Sets, voxel, Multires, painting, layer, cache and physics coverage. The exact
float comparison that failed in bl_sculpt_advanced at baseline passed this
time. No code change targeted it. A repeat stock QuadriFlow hair run at 500
was byte-identical to the 1.4 result. No new regression failures.

## 6.5 Artist review

The installed operator produced the original candidate OBJs byte for byte
on both portraits, hair and cloth. Sienna in Sculpt Mode gave 2,517 and
5,055 faces. Hiding Lower lid changed the source by up to 0.002467 per
coordinate and produced 4,926 faces. The study was closed without saving.
Sunstone gave 4,935. The fine hair and sleeve retained the ridges and both
sleeve openings. The wireframe comparison shows cleaner continuous rows at
Sienna's nose and a more distinct lower lid after subdivision. Inspect small
recesses by eye. A lower distance score cannot establish animation readiness.

Use review.py --named OUTPUT.png STOCK.obj INSTALLED.obj for matching
wireframe and subdivided front views after the blind comparison. A separate
portable installation into an empty prefix contained the solver and license,
opened the four-mesh review scene and passed the generated geometry and full
viewport tests at 1120 × 820. The normal install's solver reproduced the hair
reference using the pinned adapter. See the [artist guide](README.md) for
controls, supported inputs, version and build instructions.

## 7.1 Quad Remesh modifier

The Linux daily build passed the two new modifier tests, four Quad Copy
tests and both existing Remesh tests. The foreground modifier test ran from
Properties at 1360 × 920. It checked automatic completion, cancellation,
drawing guides and density, stale preview rejection, retry, undo and redo.
Another Update after redo reproduced all 488 edited quads. The original
Quad Copy viewport test also passed. The modifier source compiled with and
without the solver. End-to-end tests used the solver-enabled build.

On Sienna, an adaptive target of 5,000 produced 5,055 quads in 6.91 seconds.
The saved geometry matched the separate Quad Copy export byte for byte.
Reopening the example restored the result, the original 115,200 vertices
and all eight Sculpt Layers. A direct click on Update followed by Esc kept
the saved result. Entering Sculpt Mode showed the original mesh and returning
to Object Mode displayed the saved quads again.

The first link ran against an older build graph that omitted the new
modifier source. Regenerating the build files and reinstalling resolved it.
No tests failed on the installed build.

## 7.2 Native guide panel and quality settings

The pinned openclare C interface rejects an iteration count. The Quality slider
uses the supported draft and loop-closing search settings. A separate experiment
with a 40,000-triangle working copy was slower on both portrait fixtures and
increased the angular error on Sienna. All four levels keep the full input.

On the installed build, alternating level 4 then level 1 three times on the
layered Sienna example with a 5,000-quad target gave the following timings.

| Quality | Three updates in seconds | Median | Quads |
| --- | --- | --- | --- |
| 1 | 5.08, 5.02, 5.03 | 5.03 s | 5,073 |
| 4 | 6.93, 6.41, 5.99 | 6.41 s | 5,055 |

Level 4 reproduced the pre-change mesh exactly. The fast solver results for
both Sienna and Sunstone passed the separate edge, corner and intersection
checks. Sienna produced the same output at levels 1 and 2, and the same output
at levels 3 and 4. The hair and sleeve fixtures changed little in runtime.
Earlier standalone timings during the build used different CPU limits and
overstated the speedup compared with the installed modifier.

The modifier viewport test covers changing quality in the native panel,
rejecting an outdated preview, preserving quality through undo and redo,
and reopening painted controls with the saved wireframe already available.
On the portrait, simulated clicks selected Guide, moved the Quality slider,
retried, then accepted the result. The previous example file opened at
quality 4 with the original saved quads.
