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
