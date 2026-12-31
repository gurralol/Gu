# Material Paint runtime checks

## Reproducing the matrix

Use a disposable user profile and the Release sibling build on `gu`. The scripts write new files only. Run foreground tests with a display. For example, from the checkout on Linux,

```bash
blender=../build_gu/bin/blender
tests=tests/python/sculpt_paint/materials
results=$(mktemp -d)
export BLENDER_USER_RESOURCES=$(mktemp -d)
profile=(--factory-startup --offline-mode --disable-autoexec -t 4 -noaudio --python-exit-code 1)
window=(-p 0 0 1024 768 --enable-event-simulate)
for pair in "2048 1" "2048 4" "4096 1"
do
  read -r size channels <<< "$pair"
  "$blender" "${profile[@]}" "${window[@]}" -P "$tests/runtime_event_live.py" -- \
    "$size" "$channels" "$results/redraw-event-$size-$channels.json"
  "$blender" "${profile[@]}" "${window[@]}" -P "$tests/runtime_benchmark.py" -- \
    interactive "$size" "$channels" "$results/interactive-$size-$channels.json"
done
for layers in 4 8
do
  "$blender" "${profile[@]}" "${window[@]}" -P "$tests/runtime_benchmark.py" -- \
    blocks 2048 "$layers" "$results/blocks-2048-$layers.json"
done
"$blender" "${profile[@]}" -p 0 0 960 720 -P "$tests/workflow_benchmark.py" -- 2048 "$results/legacy-redraw.json"
"$blender" -b "${profile[@]}" -P "$tests/runtime_benchmark.py" -- stress 4096 20 "$results/stress-4096-20.json"
"$blender" -b "${profile[@]}" -P "$tests/runtime_benchmark.py" -- stress 8192 1 "$results/stress-8192-1.json"
"$blender" -b "${profile[@]}" -P "$tests/runtime_endurance.py" -- 1800 "$results/material-soak.jsonl"
```

Check the output for PASS and a complete result file. Timer callback failures can leave a zero process exit code. For a live source checkout the tested setup pointed `BLENDER_SYSTEM_RESOURCES` at a separate resource tree with checkout scripts. The recorded raw files live in `~/Documents/ChatGPT/BlendPhys/Materials/Stage3/`.

## Reference results

Linux x86-64, Ryzen 9 3900X, four Blender threads, RTX 4070, Vulkan 580.196.11. The main matrix used build `cdb024ffe34e` with checkout Python modules. Tests ran alongside development workloads. Times in this section are milliseconds. Small variations between runs are expected.

### Brush and update responsiveness

`runtime_event_live.py` projects a 128 px Gouache brush stroke onto the editable cube. It requests a viewport redraw per simulated event and checks for painted pixels. The first 26 events warm the view, followed by three passes of 26 moves. The draw callback records Blender's POST_PIXEL time. A second measurement includes return through the application loop to the next timer.

| Resolution and channels | Median viewport draw callbacks/s | p95 injection to draw | p95 injection to next loop |
| --- | ---: | ---: | ---: |
| 2K, one | 478 | 3.06 | 4.90 |
| 2K, four | 506 | 1.49 | 2.33 |
| 4K, one | 329 | 1.68 | 3.99 |

These are synthetic application timings. Repeated redraws can reuse shader and image data. The sequence does not measure when individual pixels reach the monitor, tablet input latency or physically displayed FPS. The proposed display-rate gate still needs a presentation trace or external capture.

`runtime_benchmark.py interactive` separately submits an entire 65-point projected stroke and forces one window draw and swap. A threshold adjustment exercises a curvature mask, reduced-quality preview and final refinement. The table excludes the first run. There were five stroke and preview samples and three refinement samples.

| Case | Stroke through swap median / p95 | Undo median | Slider through swap median / p95 | Final refinement median | Peak RSS MiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2K, one | 92.53 / 93.43 | 7.58 | 28.46 / 30.34 | 315.47 | 1,383 |
| 2K, four | 94.93 / 95.87 | 7.13 | 31.16 / 32.46 | 291.87 | 1,382 |
| 4K, one | 325.70 / 356.15 | 7.48 | 61.32 / 63.19 | 1,146.09 | 3,137 |

The first preview met the proposed 100 ms p95 target. Full-quality publication still stalls the main thread, especially at 4K. The matched 960 × 720 legacy workflow took 88.35 ms through swap with a median 7.02 ms undo. The Stage 1 baseline was 88.44 ms and 7.34 ms.

### Tile and cache defaults

Four mixed layers with independent random coverage at 2K, seed 42. CPU and GPU compute rows disable output caching. The warm row retains evaluated CPU blocks. Each case measured a first pass and three subsequent passes.

| Block edge | CPU first / median | GPU first / median | CPU cached median | GPU dispatches per pass | GPU evictions over four passes |
| --- | ---: | ---: | ---: | ---: | ---: |
| 128 | 662 / 615 | 734 / 734 | 186 | 256 | 897 |
| 256 | 595 / 569 | 665 / 722 | 172 | 64 | 225 |
| 512 | 640 / 618 | 703 / 574 | 185 | 16 | 57 |

In a second benchmark with eight layers, build `43afb19dc828`, 256 px blocks on GPU took 1,159 ms median versus 1,333 ms on CPU. The 128 and 512 px GPU medians were 1,525 and 1,723 ms. The 256 px GPU case uploaded 512 MiB and downloaded 64 MiB per pass, with 241 evictions across four passes. Automatic blend selection therefore keeps stacks below six layers and blocks below 32,768 pixels on CPU. The six-layer cutoff interpolates between the measured four- and eight-layer cases. Explicit GPU requests still use all eligible block sizes.

The last four-layer GPU pass uploaded 256 MiB and downloaded 64 MiB in every case. The four-layer process peaked at 1,447 MiB RSS. A 256 px block had the best CPU and cached timings. A 128 MiB CPU budget can retain two full 2K RGBA float outputs. The independent 128 MiB GPU budget limits retained input textures. Temporary compute buffers and application allocations are additional. Disk spill starts disabled.

### Memory and sparse requests

With 64 MiB of retained CPU cache, 20 layers at 4K included a shared mask, coverage anchors and editable fill layers. A full base-color evaluation took 5,987 ms on first use and 5,901 ms median in three further passes. Setup peaked at 2,035 MiB RSS and evaluation raised the high-water mark by 344 MiB to 2,379 MiB. The cache peaked at its 64 MiB limit with 960 evictions.

The 8K case painted one sparse sample per UDIM (1001, 1002, 1011, 1013) and verified a 513 × 513 request per tile. The first pass took 1,537 ms, with a median 1,375 ms on repeat. Setup peaked at 2,345 MiB, with an additional 273 MiB to 2,618 MiB total RSS, 4.001 MiB peak cache and zero evictions. This exercise covers sparse reads. A full 8K texture export can require much more memory. RSS deltas show additional process peak above setup, including transient allocations.

### Endurance and recovery

The 256 px Weathered Painted Steel exercise checked projected pigment and evaluated roughness after each stroke, undid the edit, flushed pending work and reopened the project every ten edits. Every 100 edits it injected an interrupted EXR write and checked that the painted coverage survived. The long run added 450 ms pauses between edits. A separate foreground Vulkan check forced a smaller compute batch and then simulated device loss. Full CPU replay matched exactly.

The first process received SIGTERM after 1,252 seconds and 2,570 successful edits. Its last sample showed 15 images, zero pending jobs, zero retained preview bytes and 396 MiB RSS, up from 382 MiB near ten minutes. There was no traceback or confirmed cause for termination. A fresh process finished a further 601 seconds with 1,230 edits and 123 reloads. RSS rose from 382.6 MiB near five minutes to 383.0 MiB at completion. Across 1,853 seconds the two logs recorded 3,800 successful edits and 380 reloads with the same 15 images and zero pending jobs or preview bytes at each sample. The cumulative result therefore cannot establish a full uninterrupted 30-minute session or rule out longer-term allocator growth.

The long runs reloaded the same project repeatedly. The committed harness also alternates between two distinct saved paths and asserts image count, jobs and retained preview bytes on each switch. This variant passed a further 100 edits, 10 file switches and an interrupted write without the simulated pauses.
