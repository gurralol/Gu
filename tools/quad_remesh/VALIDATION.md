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
