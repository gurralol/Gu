# Material evaluation baseline

[Materials 0.5](../MATERIALS_PLAN.md) measures one representative color pass
before selecting an implementation for editable materials. Reproduce in a separate
background process with the installed scripts and a C++17 compiler on Linux.

```sh
for side in 513 2048
do
  ../build_gu/bin/blender -b --factory-startup -t 4 -noaudio --python-exit-code 1 \
    -P tests/python/sculpt_paint/materials/profile_evaluation.py -- "$side"
done
```

The test builds a temporary shared object from `profile_tiles.cc`. No plugins are
installed. The source matches the two-layer setup in `stylized/stack_benchmark.py`.
An opaque blue base receives a rust-colored coat with sinusoidal brush coverage.
All paths use the same stored coverage after image quantization. They produce
scene-linear RGB and opaque alpha. A 513 px run exercises partial right and top
tiles, including the last corner pixel. The test compares every component to
the version 1 reference with absolute tolerance 1e-5 and rejects nonfinite output.

## Measurements

Blender 5.3.1 build 629a77eb5e2b, AMD Ryzen 9 3900X, four Blender threads,
GCC 15.3 with -O3, one native thread. Each row gives the median milliseconds
of five calls after one warm-up. All tested outputs matched the reference,
including alpha. The compositor uses Image Alpha → Mix → Group Output with
the CPU device, no Render Layers input and no frame cache. A separate untimed
32-bit EXR write and reload checks its output. No window or GPU is required.

| Operation | 513² | 2048² |
| --- | ---: | ---: |
| Version 1 one-shot composite including image reads and allocations | 14.359 | 257.602 |
| Read RGBA and extract a contiguous coverage plane | 0.226 | 12.334 |
| Native mix only, 128 px tiles | 0.176 | 4.797 |
| Native mix only, 256 px tiles | 0.170 | 5.685 |
| Native mix only, one full-frame tile | 0.161 | 5.052 |
| Native mix with 256 px tiles and fresh coverage extraction | 0.413 | 15.940 |
| Headless compositor including render dispatch, no disk write | 1.429 | 80.859 |
| Read loaded float RGBA output into a preallocated array | 0.091 | 3.651 |

The native prototype specializes one blend and reuses an allocated output.
Version 1 handles arbitrary layers, blend modes and their settings. The render
operator includes scene setup and result management. None of these timings
measure interactive redraw or predict a full-stack speedup. The output read
is a separate estimate of a whole float image transfer, outside the render
and blend timings. Independent medians need not sum to a combined measurement.

## Implications for the next implementation steps

- Keep `paint_stack.composite` as a reference. At 2K the current Python bridge
  reads a 64 MiB float RGBA buffer and then copies 16 MiB of coverage. This
  costs more than the specialized blend in this run. Keep source revisions
  and dirty rectangles at the Blender image boundary. Avoid copying unchanged
  channels to Python on each edit. Retest tile size with real dirty regions,
  neighborhood filters and larger stacks before fixing a default.
- Use the existing compositor as a headless reference for image alpha and
  Mix. Other CPU candidates from source inspection include
  `source/blender/compositor/algorithms/intern/{extract_alpha,symmetric_separable_blur,morphological_distance}.cc`.
  Each has a CPU path behind the compositor context. Validate their boundary,
  coverage and domain conventions against material fixtures before reuse.
  Blur and morphology were not measured here.
- Keep Blender ID ownership, image locks, RNA, undo and publication on the
  editor side. Pass stable typed views and bounded output spans to numerical
  kernels. The prototype's ctypes entry point is benchmark-only. Prefer
  existing compositor operations behind a Context/Result adapter where the
  full domain is needed. Avoid a scene render per brush edit. A tile adapter
  for filters must supply neighbor pixels and explicit edge behavior.
- Recheck multiple channels, partially transparent bases, dirty updates,
  cancellation and peak memory in the evaluation phases. This probe does
  not justify introducing a new runtime library or changing GPU defaults.
