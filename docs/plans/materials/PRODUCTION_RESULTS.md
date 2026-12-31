# Stage 5 local qualification

Use the [artist guide](STAGE_5.md) to start and the [checklist](RELEASE_CHECKLIST.md)
to repeat these checks. All evidence is local. Paths below are relative to
`~/Documents/ChatGPT/Gu/Materials`.

## Build and verification

Linux x86-64, Ryzen 9 3900X, GeForce RTX 4070, NVIDIA 580.196.11. The matrix
used four Blender threads on Release `f50030167c5e` with checkout scripts.
This was a development machine with other activity. GPU comparisons and V1
reopen used `db331e0ce8e0`. The combined Release executable identifies itself
as `90310ea9631b`. Installed startup scripts were refreshed for the last
catalog and export UI changes.

- 112 of 112 CTests passed in 106.82 s. The suite spans sculpt, weight and
  vertex painting, Grease Pencil, Texture Paint, stylized brushes, paint stacks,
  surface patterns, materials, Designer and the library. CTest discovered 21
  new workflow cases. Native GTests were disabled. All 30 separate library
  unit tests passed. All 21 library CTests passed again after the search change.
  Ten installed delivery and panel checks and the live template check passed
  after clarifying the preset and disabled map actions.
- Five factory foreground checks passed for the workspace, recording, transfer,
  resize and Designer templates. Four legacy checks passed for preview
  isolation, refinement, panel and compute. The simulated pointer and pressure
  cases cannot establish hardware feel. Inspect `Stage5/Final` at both scales.
- All 11 isolated project copies reopened offline. Four themed examples
  produced finite, varied colors. Pip and six integration examples retained
  paint stacks. Lit Gouache uses an Essentials brush supplied with Gu. The
  check accepts only installed brush libraries and checks packed images.
- The V1 fixture, output maps and independent packed asset passed with four
  sculpt maps refreshed in memory. An interrupted writer stopped at the
  pre-save callback. The previous file survived. Real autosave recovery
  restored a recorded stroke and raster checkpoint with the external brush
  tip missing. Link, append, independent copy and foreground undo passed.
  This tests interruption before writing and simulated partial output.
  It cannot guarantee recovery after arbitrary storage failure.
- CPU comparisons for Vulkan and OpenGL each had a maximum absolute error of
  2.6077032 × 10⁻⁷. Smaller batches and CPU replay after simulated device
  unavailability or loss passed. See `Stage5/Perf/gpu-*.log`. The tests did
  not physically disconnect a GPU.

## Responsiveness

Use the [runtime matrix commands](RUNTIME.md). Results are in `Stage5/Perf`.
Times below are milliseconds. Event rows use three warm 26-move passes after
one warmup. The input is a simulated 128 px Gouache brush. The draw column
ends in Blender's viewport callback. The loop column waits until the next
application timer. Neither measures pixels reaching a monitor.

| Size and channels | Median callbacks/s | Event to draw p95 | Event to loop p95 |
| --- | ---: | ---: | ---: |
| 2K, one | 454 | 1.82 | 2.78 |
| 2K, four | 464 | 1.63 | 2.52 |
| 4K, one | 354 | 1.54 | 3.94 |

A separate test submits an entire 65-point projected stroke and forces a
window draw and swap. It also adjusts a mask threshold. Five warm stroke,
undo and reduced preview trials, then three refinement trials. The one-channel
and four-channel 2K reduced previews both met the 100 ms p95 target.
Full-quality publication can still stall the UI.

| Size and channels | Stroke median / p95 | Undo median | Slider median / p95 | Refinement median | Peak RSS MiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2K, one | 84.38 / 90.38 | 7.59 | 28.36 / 30.08 | 281.83 | 1,380 |
| 2K, four | 85.69 / 87.91 | 7.24 | 27.90 / 29.88 | 289.67 | 1,370 |
| 4K, one | 295.17 / 305.01 | 7.76 | 67.28 / 67.77 | 1,141.85 | 3,131 |

The matched legacy 2K workflow measured 90.36 ms median through swap versus
the Stage 1 baseline of 88.44 ms, a 2.17% increase. This is below the 5%
investigation threshold. Median undo was 7.42 ms.

## Stress and endurance

One initial and three measured CPU passes for color. The additional peak is
the process high-water increase above setup. It captures some transient
allocation and may undercount allocations below the previous peak. Cache
limits exclude resident images, working arrays and renderer memory.

| Case | First / warm median ms | Peak RSS MiB | Added peak MiB | Cache peak bytes |
| --- | ---: | ---: | ---: | ---: |
| 4K, 20 layers with masks and anchors | 6,165 / 6,217 | 2,376 | 344.75 | 67,108,864 |
| 8K, one sparse layer, 513 × 513 request on each of four tiles | 1,877 / 1,737 | 2,615 | 271.99 | 4,194,816 |

Both stayed within the 64 MiB evaluation cache budget. Sparse requests used
1001, 1002, 1011 and 1013. A separate resize ran 1K → 4K → 1K and matched an
independent recorded stroke. Changing projected bake settings blocked unsafe
resize. Raster checkpoints retain the detail of their source resolution.

Two earlier endurance runs ended with SIGTERM. A fresh, uninterrupted run
completed in 1,800.23 s. It alternated two 256 px steel files, painted and
undid **3,680** projected native strokes over **368** reloads and injected
37 failed exports. The script checked painted pixels before each undo and
the blank canvas afterward. Every ten strokes, 15 images remained, with zero
pending anchor jobs and zero bytes in the CPU preview cache. GPU fallback was
exercised separately.

RSS started at 354.25 MiB, peaked at 397.92 MiB and ended at 396.18 MiB.
The last five minutes varied by only 32 KiB. Earlier increases remain
unattributed. Keep longer memory profiling and presented-frame timing open
under 14.3. See `Stage5/endurance-retry.jsonl` for all 368 samples.

## Scripted exercises and remaining gates

`Stage5/Exercises/tasks.json` contains cumulative operator timings at 256 px.
Each case resets factory settings for one warmup and three measured trials.
The character is loaded before its clock starts. The following medians exclude
human time. The first setup also exposed the need to apply an export preset
on a fresh stack. No existing template is replaced automatically.

| Task | First result ms | Through delivery ms | Failure exercised and recovery |
| --- | ---: | ---: | --- |
| Weathered steel | 100.60 | 280.93 | Capture native raster changes, resume and rebake |
| Procedural glaze | 29.05 | 133.93 | Reject an out-of-range parameter, apply an in-range instance value |
| Transfer Pip | 418.99 | 594.66 | Add a destination, preview the changed unwrap, accept and deliver 15 files |

An actual mouse and pen review, human task timings, presented-frame measurements,
another OS, other GPU families and actual engine imports remain unverified.
The online test used a loopback host. The [local catalog](LAUNCH.md) has 970
distinct candidates with no distribution approvals. See
`Stage5/ReleaseCandidate/Inventory.md` and the subsequent six-record
`RevisionAudit.json`. Further allocation depends on review and voluntary
feedback. See the [priority list](NEXT_STEPS.md).
