# Local launch studies

Each text file corresponds to a numbered work order. Its lines follow
`launch_orders.py` in ledger order. Keep the exact artist-facing name before
the first separator. Other fields are separated with ` | ` and never executed.
All colors in the text files are six-digit sRGB swatches.

## Build and inspect

In the repository root, using the matching installed build, run

```bash
folder=$(mktemp -d)
../build_gu/bin/blender -b --factory-startup --offline-mode --disable-autoexec -t 2 -noaudio \
  --python-exit-code 1 -P tools/painting/library/launch_build.py -- "$folder" L7.1a01
```

Choose one or more order IDs as final arguments. Inspect `Review/<order>/sheet.png`
in ledger order, starting at the top left. The sheet shows the actual detail
images reduced to 256 px. Each `report.json` contains recipe and native file
digests, build ID, elapsed times, sizes and checks. The `Build` directories
contain the unpackaged payloads. A temporary complete work order is inspected
by an isolated Blender process before moving files into that tree. Use a new
folder for revisions. Generated results are local candidates only.

## Recipes

- Surface, mask, generator, pattern, texture and filter rows start with
  two independent branches and their composition. A branch specifies a
  noise type and period count, a cell edge or per-cell random value, a mesh
  map with an optional component, a paint component or a relief profile.
  A leading exclamation mark inverts the field. A relief profile takes
  columns, rows, width and optionally stagger, bend, twist and orientation.
  Composition specifies the blend mode, detail strength, gamma and optional
  black and white points. Inspect all connections in the Designer editor.
- Base and procedural surfaces add three gradient colors, then tile width in
  meters, normal relief in meters, valley and peak roughness and metallic.
  Base surfaces store their rendered color, roughness and height, while
  procedural surfaces retain editable nodes. A pattern takes the gradient
  alone. Grunge stores the calculated mask.
- Filters specify exposure in stops, contrast, saturation, hue and intensity.
  Zero intensity preserves incoming paint. Source alpha stays independent.
- Smart rows contain an entry per layer in bottom-up order. Specify a
  short label with underscores for spaces, color, roughness, metallic,
  generators joined with a plus sign or a dash for none, and height offset.
  The targets supply their own geometry maps.
- Brushes specify a profile, repeat counts, width and rotation. Next set
  footprint radii, falloff, grain and scatter. The final group controls
  diameter, spacing, strength, tip angle mode and jitter. Brush previews
  show a flat reference and two simulated pressure traces.
- Lighting rows contain sky, floor, key and rim colors. Set the number
  of key lights, center UV, half widths, energy, rim azimuth and horizon
  shaping. The environments are analytic lighting rigs. The thumbnails
  illustrate radiance, mirror response and a diffuse reference.

## Growth review gates

`allocation-v1.csv` in the parent folder freezes the launch baseline and
four proposed increments of 530, 1,500, 2,000 and 2,600. The offline selection
remains at 120. Allocate new capacity in proportion to unmet mature targets,
then split each category in proportion to its four themed launch allocations.
`remaining` subtracts distinct eligible releases, so the first gate still
requires 1,500 approved releases even though its increment is only 530.
These are capacity reservations. Never generate ledger IDs to fill them.

Before each wave, record the feedback decision and freeze a new version of
the allocation. Keep the 970 launch IDs as the v1 baseline. Pass only
released IDs with reviewed sources and evidence from the cumulative ledger
to `growth.rows`. Assign replacements explicitly and keep the retired ID
in the compatibility record. Resolve any prior shortfall before expanding.
Repeat L7 in work orders of five to ten and repeat all L8 gates, including
fresh installations and application of the previous release, on each wave.
