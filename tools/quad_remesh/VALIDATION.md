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
