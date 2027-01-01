# Gu painting baseline before native storage

Release binary 90310ea9631b with the scripts from 92a0f5665eb on Linux, RTX 4070,
Vulkan, driver 580.196.11. The native source files changed during the tests but
the installed binary stayed fixed. Some runs overlapped compilation and the
endurance test. Repeat in isolation for small performance differences.

Use [the runtime commands](RUNTIME.md) and 13.4 in [Painting](../PAINTING_PLAN.md).
Add `materials/backend_io.py -- new.json 2048` in background and
`materials/backend_upload.py -- new.json` in a foreground factory session.
Full samples live in the local `work/native14/results` directory. Timings are ms.
Cold is the first call in the process. File timings use temporary storage and
include Blender overhead. Reopening can decode data before the first pixel read.

| Operation | Cold | Warm median | Warm p95 |
| --- | ---: | ---: | ---: |
| 2K noisy RGBA image pack | 598.6 | 598.9 | 604.6 |
| Save packed, plain | 11.7 | 14.0 | 14.6 |
| Save packed, compressed | 19.0 | 19.4 | 23.7 |
| Open plain | 55.7 | 52.6 | 53.4 |
| Open compressed | 53.0 | 54.7 | 58.1 |
| First pixel read after plain open | 6.0 | 5.8 | 8.3 |
| Repeated pixel read | 6.0 | 5.7 | 8.0 |
| RGBA32F upload including hash and synchronized readback | 169.8 | 198.9 | 225.3 |
| Resident texture lookup including hash | 87.2 | 87.0 | 87.7 |
| 4K evaluation, 20 layers | 6634.9 | 6677.0 | 6685.1 |
| Sparse 8K evaluation, four tiles, 513 px region each | 1364.6 | 1361.2 | 1362.9 |

The 2K dense 256 px block tests measured CPU/GPU medians of 595/655 for
four layers and 1133/1234 for eight. GPU results include transfers. Measure
dirty tiles and resident data before choosing a backend. The legacy two-layer
color benchmark measured 270 cold, 46 unchanged and 90 through swap.

| Projected input | Stroke through swap median | Stroke p95 | Injected event to draw p95 | Peak RSS MiB |
| --- | ---: | ---: | ---: | ---: |
| 2K single | 86.3 | 88.2 | 1.73 | 1382 |
| 2K four | 84.6 | 87.0 | 1.45 | 1386 |
| 4K single | 301.7 | 302.6 | 1.74 | 3174 |

A stroke has 65 scripted samples. A draw callback precedes presentation.
These results do not measure display latency or physical tablet response.
Device-wide GPU memory sampled at run boundaries reached about 2 GiB.
A process-specific peak was unavailable. The 4K and 8K stress cases peaked at
2373 and 2613 MiB RSS.

Both 13.4 workloads passed. Sixty 256 px cycles and nine 2K cycles grew to 24
images. Median save/open was 63.5/47.5 and 4707/2214 respectively. Ten brush
strokes per size passed isolation, undo, redo and reload, with median saves of
4.6 and 218 ms.

## Comparison rules fixed before native comparison

Require exact source bytes, including hidden RGB, alpha, masks and UDIM IDs.
Compare decoded full-float sources exactly. Compare half-float exports after
rounding expected values to half. Check finite values first. Allow absolute
error 1e-5 for linear CPU maps and 1e-4 for GPU maps against the CPU reference.
For deterministic 8-bit renders allow one code value per channel. Match color
configuration, sample count, seed and output transform. Investigate any excess
before enabling a new path. Retain the fixtures and differences.

## Native CPU dense evaluation (19.2a)

Gu Release, four threads, background. Run `materials/native_benchmark.py -- SIZE 50 OUT.jsonl`
for each size. Each layer has an independent dense random sRGB canvas and coverage.
Time includes allocating a disposable float result and evaluating every pixel of
one color channel in 128 px blocks. Each row has a first run and five warm runs.
Peak RSS is cumulative within a size. Some runs overlapped the endurance test.
These timings exclude presentation, brush input and shader integration.

| Size | Layers | First ms | Median ms | p95 ms | Peak MiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2K | 1 | 60.6 | 52.9 | 55.9 | 444 |
| 2K | 8 | 97.6 | 99.3 | 101.8 | 557 |
| 2K | 20 | 189.4 | 188.7 | 193.1 | 750 |
| 2K | 50 | 419.2 | 413.8 | 418.2 | 1233 |
| 4K | 1 | 216.4 | 214.6 | 225.1 | 876 |
| 4K | 8 | 382.5 | 380.9 | 387.0 | 1326 |
| 4K | 20 | 740.3 | 735.5 | 749.4 | 2098 |
| 4K | 50 | 1603.1 | 1535.7 | 1545.7 | 4028 |

The same 2K test before using Blender's byte-to-linear table took 92.4 ms
for one layer and 346.1 ms for eight. All 256 byte codes, variable alpha and
frozen maps passed the existing 1e-5 tolerance. Four sampled pixels differed
by at most 2.39e-7 across the two binaries. The expensive full-frame path still
needs dirty regions for interactive use. The earlier legacy 4K test includes
effects and different source content, so its timings cannot establish a speedup here.

## Ordinary paint regression check (19.3c)

Repeated the existing interactive workload with the Gu Release build reporting
aeb2bd5fb277, including the clean-tile optimization committed as 5d9ba35f200.
Used the same 1024 × 768 factory window, four threads and Vulkan device. These
are scripted 65-sample strokes through a forced swap on the existing workflow.
The 2K single-channel result exceeded 5% on the initial run, so two additional
factory processes repeated that case. All three runs are included.

| Stroke through swap | Baseline median ms | Updated median ms | Change |
| --- | ---: | ---: | ---: |
| 2K single channel, 15 warm strokes | 86.35 | 90.06 | +4.3% |
| 2K four channels, 5 warm strokes | 84.59 | 87.33 | +3.2% |
| 4K single channel, 5 warm strokes | 301.74 | 301.81 | +0.02% |

The three 2K single-channel run medians were 91.70, 91.04 and 88.61 ms.
Two were above the 5% threshold. The pooled median is within the target, but
there is too little margin to claim a consistent pass. Repeat paired trials
against a frozen executable on the same idle machine before switching defaults.

The original 2K I/O script verified every pixel checksum. Warm medians in ms
were 572.9 for noisy PNG packing, 12.2 and 12.8 for plain and compressed save,
and 39.4 and 44.9 for reopening. The temporary filesystem and unrelated machine
load can affect these measurements. The 91-test painting and adjacent CTest
selection passed in 168.54 seconds. The mixed timed recovery test passed again
at 60.15 seconds with a fresh verification process.

## Projected native edits and incremental refresh

Gu Release e6994c46be72 with the native noise changes, Linux, four threads.
Run `materials/native_stroke_benchmark.py -- SIZE PATH.jsonl` in a fresh
factory background process for each size. Each layer has its own byte image.
Lower layers have uniform nonzero coverage. Gouache paints a 65-sample curve
on the top layer with a 128 px brush. Single-channel runs request color.
Four-channel runs also request roughness, metallic and signed height, all
driven by the same coverage. The 8K case uses sparse tiles 1001 and 1011.
The stroke touches 1001. Both tiles are evaluated.

All times are milliseconds. Medians and preview p95 use five strokes after
one warm-up. Brush measures the stroke operator. Preview measures all requested
cached channels after it returns. Undo measures the operator separately from
restoring the disposable previews. Full times a single allocation and fresh
evaluation per output at the last stroke. Peak RSS in MiB is cumulative
per process. Development work overlapped some runs.

| Size | Layers | Channels | Brush | Preview | Preview p95 | Undo | Restore previews | Full | Peak MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2K | 1 | 1 | 12.9 | 1.1 | 1.1 | 15.2 | 73.9 | 51.1 | 731.9 |
| 2K | 1 | 4 | 12.4 | 4.0 | 4.1 | 36.7 | 227.5 | 205.0 | 931.2 |
| 2K | 8 | 1 | 12.2 | 3.0 | 3.2 | 15.4 | 232.9 | 83.7 | 931.2 |
| 2K | 8 | 4 | 12.6 | 12.1 | 13.1 | 37.7 | 354.2 | 337.0 | 1045.5 |
| 2K | 20 | 1 | 12.3 | 7.6 | 8.6 | 14.4 | 395.2 | 151.4 | 1069.9 |
| 2K | 20 | 4 | 12.2 | 30.0 | 31.8 | 36.4 | 619.1 | 595.4 | 1245.3 |
| 2K | 50 | 1 | 12.9 | 19.9 | 20.6 | 16.9 | 1074.8 | 336.0 | 1537.2 |
| 2K | 50 | 4 | 12.0 | 74.6 | 75.3 | 36.3 | 1303.7 | 1283.4 | 1729.8 |
| 4K | 1 | 1 | 33.9 | 2.0 | 2.1 | 47.3 | 305.1 | 208.4 | 1950.4 |
| 4K | 8 | 1 | 32.7 | 5.4 | 6.0 | 93.9 | 938.8 | 319.2 | 2401.0 |
| 4K | 20 | 1 | 33.4 | 13.4 | 14.1 | 126.3 | 1625.5 | 592.7 | 3174.0 |
| 4K | 50 | 1 | 31.7 | 33.1 | 34.0 | 245.0 | 3952.2 | 1281.7 | 5104.7 |
| 8K | 1 | 1 | 179.9 | 3.5 | 3.7 | 305.7 | 2288.5 | 1548.6 | 8128.6 |

Every cached channel matched its fresh result exactly on the last stroke.
After undo the paint source was blank again. These measurements exclude the
viewport, input latency, save time and rendering. They do not measure FPS.
A separate diagnostic showed that undo can discard generated preview images
created after the undo checkpoint. Recreating these previews is expensive.
Do not infer the cost of restoring the packed shader connection from this
disposable-preview workload.

## Foreground live painting (19.2c)

Append `--native` to the [event benchmark](RUNTIME.md) after the JSON path.
Add `--material` to measure Material Preview. Each cell ran in a separate
factory process with four threads, a 1024 × 768 window, Vulkan on the RTX
4070 and the Release build containing c7adba9179e (binary label 5ba49c5c9a78).
A 128 px Gouache brush painted the cube. One channel enables only color.
Four channels also apply roughness 0.32, metallic 0.62 and height −0.5.
The test checks output coverage against the painted source and checks all
enabled scalar values after release. The first 26 events warmed the view.
The next 78 contributed to the figures below.

| Shading | Resolution | Channels | Median redraws/s | Event to draw p95 ms | Event to next timer p95 ms | Draw interval p95 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Solid | 2K | 1 | 188.90 | 3.38 | 7.95 | 8.12 |
| Solid | 2K | 4 | 158.50 | 3.19 | 9.24 | 9.29 |
| Solid | 4K | 1 | 176.23 | 2.95 | 8.36 | 8.50 |
| Material Preview | 2K | 1 | 142.82 | 6.07 | 10.66 | 10.87 |
| Material Preview | 2K | 4 | 111.69 | 8.25 | 14.01 | 14.11 |
| Material Preview | 4K | 1 | 130.23 | 5.94 | 11.19 | 11.50 |

All six passed. These rates count POST_PIXEL callbacks during a single
simulated drag on one layer. Draw completion precedes presentation. This
test cannot determine tablet latency, physically displayed FPS or the
response of a deep stack of procedural layers. Run the separate drag
cancellation test to check live pixels before release.

## Repeated ordinary painting controls (19.3d)

Eleven isolated foreground processes ran sequentially without an overlapping
build on the 19.2c test binary. Each repeated the legacy interactive workload
on a fresh project. The table compares each process median with the original
90310ea9631b result on the same GPU, driver and backend. Each median covers
five warm strokes through swap. The pooled figure includes all warm strokes.

| Legacy control | Baseline ms | Run medians ms | Pooled median ms | Worst change |
| --- | ---: | --- | ---: | ---: |
| 2K color | 86.35 | 88.22, 90.14, 84.54, 88.02, 86.94 | 88.02 | +4.39% |
| 2K four channels | 84.59 | 87.83, 89.05, 88.20 | 88.20 | +5.26% |
| 4K color | 301.74 | 298.76, 303.28, 300.43 | 300.52 | +0.51% |

Run the following command separately for each resolution and channel count.
It checks the device, workload and five samples and returns failure if any
run median is over the limit.

```bash
python3 tests/python/sculpt_paint/materials/compare_controls.py \
    baseline/interactive-2048-4.json trial-*/interactive-2048-4.json
```

All pooled medians were within 5%. The second four-channel process exceeded
the limit. The older binary was unavailable for alternating paired trials,
so the cause of the variance remains unresolved.

## Resident color inputs and Vulkan readback (17.6b and 19.2d)

Gu Release, RTX 4070, factory window 1024 × 768 with four CPU threads.
Run `native_gpu.py` in the foreground with `--gpu-backend vulkan` or
`--gpu-backend opengl`. The table gives milliseconds for the median of
two warm calls per configuration. Each call creates a float image and
reads the result back to Blender. The separate Python copy and comparison
are outside the timer. These diagnostic calls do not measure display rate.

| Dense 2K layers | Source uploads on repeat | OpenGL | Vulkan before staging change | Vulkan after | CPU on last run |
| --- | ---: | ---: | ---: | ---: | ---: |
| 8 | 0 | 69.89 | 3667.36 | 67.49 | 123.95 |
| 20 | 6 | 190.19 | 3635.18 | 374.57 | 265.30 |

The eight-layer case retains 128 MiB of source buffers per active context
and an equal amount of CPU memory for byte comparisons. Changing the first
or last pixel uploaded one batch. Restoring both uploaded two. The larger
case streams through a scratch buffer. The CPU remains the default.
Readback staging now prefers host memory with random access, matching
texture readback. The transfer waits for GPU completion and invalidates
noncoherent mappings before copying. The seven Python GPU tests passed
on each backend, including a 4 MiB read, overwrite and repeat read.
No device reset or allocation failure was induced.

### Ordinary painting repeat after Vulkan readback changes

The release build reported 1afaa3128890 and included the pending 92e37b3af7f
readback changes. Three isolated foreground launches per case used the same
GPU and driver as 90310ea9631b. Each launch measured five warm strokes of
65 samples. Times below are milliseconds for the whole synthetic stroke.

| Size and channels | Control | Run medians | Pooled median | Slowest change |
| --- | ---: | --- | ---: | ---: |
| 2048 × 4 | 84.59 | 85.19, 84.33, 82.22 | 84.33 | +0.71% |
| 2048 × 1 | 86.35 | 86.04, 84.14, 84.16 | 84.26 | −0.35% |
| 4096 × 1 | 301.74 | 293.45, 292.74, 291.55 | 292.74 | −2.75% |

All nine passed the 5% regression limit in compare_controls.py. The earlier
outlier did not recur. These runs cannot establish its cause or measure
physical brush latency. Repeat on the final production build.

### Recorded stroke recovery on loss of GPU resources

For each backend start foreground Gu with a fresh temporary profile and
`-P tests/python/sculpt_paint/materials/native_gpu.py -- --checkpoint DIR`
where DIR is a new empty directory. Confirm a GPU upload, CPU fallback on
the deliberately missing read, a new upload and then a zero-upload replay.
Wait for exit. Start in background with `DIR/stroke.blend` before `-P`
and add `--reopen` after DIR. Repeat that read in a fresh foreground process
with the same backend. Check the PASS line and the process status for each run.

RTX 4070, build 6b271d8c68b, Vulkan and OpenGL passed all six launches.
The five-dab transaction, stable target, exact CPU composite, authored
pixels and reversible history survived the cold starts. GPU results use
absolute tolerance 0.0001. No OS driver reset was requested. This exercise
cannot establish that Gu stays responsive if the driver terminates a context
during a blocking API call.

### Dense recorded paths

Run `tests/python/sculpt_paint/materials/native_path_benchmark.py` in factory
background mode with four threads. Use the default 512 px or append
`-- 2048`. Each case creates one path and re-edits it three times. Median
edit time includes rasterization, history verification, replay and packing.
The complete RGBA buffers had matching SHA-256 values across all four
transactions and across the 512 px builds, before and after bounds culling.

| Case | 512 before (ms) | 512 after (ms) | 2048 after (ms) |
| --- | ---: | ---: | ---: |
| 16 crack trails × 48 steps | 172 | 20 | 355 |
| Dense stitches | 1506 | 29 | 491 |
| Striped smooth ribbon | 878 | 32 | 562 |

These are synthetic background measurements on a single plane in the local
Gu Release build. They exclude input and viewport presentation time.

### Quarter-size stylization

Run `../build_gu/bin/blender -b --factory-startup --offline-mode --disable-autoexec -t 4 -noaudio --python-exit-code 1 -P tests/python/sculpt_paint/materials/native_style.py -- --benchmark`.

With one randomized 2048² RGBA paint layer and one stylization layer, 11 calls
to `paint.native_evaluate(quarter=True)` took 28.8 ms median, 28.2–32.0 ms
range. The timer includes allocation, source sampling, compositing, tone bands,
oriented marks, protection, palette, weave and grain. It ends before reading
the image into Python. All previews were byte-identical as float arrays to an
independent 512² stack using every fourth source pixel and 3 px marks instead
of 13 px. This measures a headless CPU preview. Viewport redraw, tablet input,
mesh effects, projected textures and general layer filters were outside this
case. Additional effects may still prepare full-resolution fields.

### Designer field evaluation

Run `materials/native_designer_benchmark.py -- 2048 5` in the offline factory
build with `-t 12`. The graph uses four octaves, levels, curves, range selection,
scan, gradient, color adjustment and palette selection. Both evaluators returned
identical RGBA pixels over the entire 2048 × 2048 image. Each run matched its
own warmup exactly. Five alternating samples with the 17.3z implementation gave
115.90 ms median native (113.41–124.83 ms) and 1468.71 ms reference
(1406.55–1486.88 ms), a 12.7× speedup. This includes plan construction and
CPU output allocation. It excludes UI upload, display, image packing and paint
input. Full 2K evaluation of this chain still takes over 100 ms.

## Designer gradient reuse (19.2g)

The same 12-thread 2K benchmark ran more slowly during this session than in
19.2f. A fresh five-run baseline immediately before the cache change took
240.38 ms median (236.79–248.71 ms), with a 1536.64 ms reference median.
The cause of the difference from 19.2f is unverified. With per-worker gradient
reuse the 2K median fell to 215.63 ms (214.68–222.75 ms), a 10.3% reduction.
The corresponding reference median was 1505.27 ms. Seven runs at the largest
Designer preview setting (1024 px) took 56.27 ms median (53.85–57.77 ms),
compared with 364.53 ms for the reference. Both resolutions matched exactly.
These figures cover fused evaluation and output allocation only. The interactive
profiler uses separate node calls. Its cache, packing, drawing and physical
input latency are outside this measurement.

## Foreground live painting repeat (19.2h)

Repeated the 19.2c matrix on Gu through 61436db52b8, binary label
c10a9f1e3e8b, Vulkan, RTX 4070, driver 580.196.11. Each cell used a fresh
profile, a 1024 × 768 window, four threads and a simulated 128 px Gouache
drag on a single native layer. All six processes checked source and live
coverage and the enabled scalar channels after release. Each contributed
78 timed events after 26 warmup events.

| Shading | Resolution | Channels | Median redraws/s | Event to draw p95 ms | Event to next timer p95 ms | Draw interval p95 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Solid | 2K | 1 | 210.38 | 3.16 | 7.19 | 7.29 |
| Solid | 2K | 4 | 176.70 | 3.00 | 8.70 | 8.80 |
| Solid | 4K | 1 | 170.88 | 3.23 | 8.57 | 8.46 |
| Material Preview | 2K | 1 | 138.91 | 5.98 | 11.13 | 11.23 |
| Material Preview | 2K | 4 | 111.83 | 8.28 | 13.30 | 13.06 |
| Material Preview | 4K | 1 | 133.44 | 5.89 | 10.83 | 10.94 |

Every median callback rate exceeded the target for its case. The slowest
case was four channels in 2K Material Preview. POST_PIXEL timing ends
before presentation. Physical pen input, display latency, actual displayed
frame rate and deep procedural stacks remain outside this measurement.
