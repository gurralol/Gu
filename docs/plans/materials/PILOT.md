# Stage 2 local library measurements

The six working candidates are in `~/Documents/ChatGPT/BlendPhys/Materials/Stage2/Pilot`.
In Texture Paint, open **Layers**, use the folder beside **Material Assets** to
select that directory, then open **Material Assets**. The Asset Browser also lists
the pack. Apply recipes and masks through the contextual shelf. Their ordinary
Material entries in the full browser are representative finishes. A standard
material assignment there skips the recipe and mesh bakes.

Click Steel to choose an insertion point or replace the active material.
With a paint stack, drag Weathered Painted Steel onto the active surface to
insert six layers above the selection. The status bar shows the destination.
Press Esc before releasing to cancel. The right-click menu offers the same
actions. Edge Band and Convex Wear target the selected visible, unlocked layer.
Gouache activates a Draw brush. Fine Dust supplies a brush mask texture and
makes a local copy when the selected brush is linked.

## Measurements

One offline factory run on Blender 5.3.1 Release 629a77eb5e2b with checkout
scripts and four threads. Wall times below are milliseconds from `Pilot.json`
and `Review/review.json` beside the pack. Build times cover executing prepared
source code or appending the existing Gouache asset. Cleanup resets the scene.
Review measures reopening each item, checking preview pixels and metadata and
walking dependencies. The brush retained its existing preview. The other five
have generated 256 px native swatches. None has distribution approval.

| Item | Payload bytes | Build | Swatch | Write | Cleanup | Review | Total ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Steel | 104,792 | 0.3 | 40.2 | 3.8 | 59.2 | 25.3 | 128.8 |
| Fine Dust | 554,079 | 105.5 | 21.3 | 5.7 | 56.7 | 27.3 | 216.5 |
| Edge Band | 72,852 | 0.1 | 23.8 | 2.7 | 56.9 | 25.1 | 108.7 |
| Convex Wear | 81,151 | 0.1 | 24.4 | 2.7 | 60.2 | 26.5 | 114.0 |
| Gouache | 144,430 | 13.8 | 3.7 | 4.4 | 56.3 | 64.1 | 142.3 |
| Weathered Painted Steel | 140,570 | 0.2 | 27.9 | 3.0 | 56.1 | 19.1 | 106.3 |

The six payloads total 1,097,874 bytes. Metadata and catalogs bring the
directory to **1,109,995 bytes**. Shared operations took 3.3 ms to index,
979.0 ms to validate with a separate Blender process, 1,004.7 ms to install
and 981.3 ms to verify dependencies and repair into a new revision. The
repair allocation is 163.6 ms per item when divided equally. The combined
measured work is 3.785 s excluding startup, fixture preparation and renders.
This measures a repair from known good data. A missing original dependency
may require additional authoring or source recovery.

### Visual review

The temporary source library and saved box recipe were removed before
reopening all three projects. Curvature hashes differed on each object.
All three retained the same steel controls, editable stack and selected scratch
layer. Compare the PNGs and matching projects in `Stage2/Review`.

| Fixture | Bind and apply at 512 px | Cycles CPU, 720 × 540, 16 samples |
| --- | ---: | ---: |
| Sphere | 3.573 s | 3.900 s |
| Beveled enclosure | 0.349 s | 3.711 s |
| Helmet | 1.293 s | 3.194 s |

The first settings produced broad silver patches over even the smooth sphere.
With wear 0.39 and scale 48, smaller chips break up the teal coating, and the
enclosure has stronger wear along the bevel. The helmet shows some stretching
across the crown. Review UV scale on additional props before release. Human
authoring and review hours, rights checks and rejection rates remain unmeasured.

## Forecast for the next collection

Weight each row's actual bytes and automated time by its type allocation in
the [library plan](../MATERIAL_LIBRARY_PLAN.md#catalog-targets). Allocate
12,121 metadata bytes per six items. The last column also repeats the measured
index, validation, install and repair cost per six-item batch. Larger batches
may reduce startup overhead. All sizes use decimal MB.

| Collection | Types sampled, by item count | Projected MB | Build through review | With shared operations |
| --- | ---: | ---: | ---: | ---: |
| Offline | 58 of 120 | 10.46 | 8.1 s | 36.8 s |
| Industrial | 97 of 237 | 23.61 | 14.6 s | 62.6 s |
| Launch, cumulative | 420 of 970 | 93.64 | 61.9 s | 269.7 s |

Only one observation supports each of the six sampled types. The estimate
excludes procedural materials, separate stamps, decals, filters, patterns and
environments. In particular a plain Principled material says little about
the cost of a full-resolution PBR map set. Do not extrapolate a ship date
from these timings.

Before commissioning additional sources, add per-item time and revision
tracking for artists, a shared preview render queue, contact sheets for
cross-asset visual checks, and a dependency repair report with missing-source
locations. Measure at least one representative large map set and HDRI before
sizing the rest of the offline collection.

## Repeat the run

Use an installed build with the startup scripts and stylized brushes.
Generate the Stage 1 fixtures with `tests/python/sculpt_paint/materials/scenes.py`
if needed. Choose fresh output directories for each run.

```sh
root="$HOME/Documents/ChatGPT/BlendPhys/Materials"
../build_gu/bin/blender -b --factory-startup --offline-mode --disable-autoexec -t 4 -noaudio \
  --python-exit-code 1 -P tools/painting/library/pilot.py -- "$root/RepeatPilot"
../build_gu/bin/blender -b --factory-startup --offline-mode --disable-autoexec -t 4 -noaudio \
  --python-exit-code 1 -P tools/painting/library/pilot_review.py -- \
  "$root/RepeatPilot" "$root/Scenes" "$root/RepeatReview"
```
