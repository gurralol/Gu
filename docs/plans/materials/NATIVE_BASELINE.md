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
