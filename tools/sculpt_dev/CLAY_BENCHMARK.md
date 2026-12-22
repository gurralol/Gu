# Clay stroke benchmark

Use the same starting surface, tip size and gesture to compare Nomad Sculpt Clay
and ZBrush Clay with Gu Clay, and ZBrush ClayBuildup with Gu Clay Buildup.
Report each pairing separately. The repository's [Gu baseline](clay_baseline.csv)
records step 23.1a, before the pressure changes. Each generated kit contains
the results for the build that created it. The recorded Nomad comparison
is documented in the repository under step 23.2 in `tools/sculpt_dev/VALIDATION.md`.

## Capture a reference

The generated `capture-kit.zip` contains the seven single-sheet grids, Gu
measurements, input paths, a manifest template and the comparison scripts.
Extract it before use. From the extracted directory, a Python interpreter
with NumPy can run `python clay_reference.py . captures.json --output comparison.json`.
The original character studies and their meshes stay outside the kit.

1. Start with `fixtures/flat.obj` and an empty scene. The square is four units wide.
   Look straight down +Z toward the origin with +Y up, using an orthographic view.
   Match the visible diameter of the full-pressure brush to 16% of the square's
   width for the default radius of 0.32. Match size on the mesh, since pixel
   scales and intensity sliders differ between applications.
2. Keep vertex order, scale and orientation fixed. Disable symmetry, remeshing,
   topology changes, masks, extra smoothing and layers. Export an untouched OBJ
   with the same options as the sculpted result. Keep the outer border fixed.
3. Start with the unmodified brush response. For `single`, move left to right from
   X = −1.2 to +1.2 along Y = 0 at full pressure over 0.94 seconds. That is 20%
   to 80% of the square's width. Reset to the clean mesh before each case.
4. Prioritize `light` (25%), `medium` (50%), `swell` (25–100–25%), `reverse`
   (out and back), `scrub` (three passes without lifting), `repeat` (three separate
   left-to-right strokes), `cross` (lift, then go bottom to top), `invert` and
   `relief` (one full pass over `relief.obj`). Export each result separately.
   Preserve multiple passes within a case. Aim for five independent takes.
5. For a second comparison adjust only strength to approach the corresponding
   Gu full-pressure single-pass volume. Record the achieved difference and hold
   strength fixed through that series. Keep these results separate from defaults.
6. Copy `captures.example.json` to `captures.json` in the export directory. Keep
   one entry per take, with distinct OBJ paths relative to this JSON file. Fill in
   the version and settings, including device, intensity, size, tablet curves,
   filters and whether the pressure and timing were measured or estimated.
   Use `factory` or `strength_matched`. Remove unused entries. Keep the metadata
   identical across repeated takes so they form one group.

The exact paths are in `strokes.json`. Each inner list of points is one pen-down
gesture. Each point gives X, Y, pressure and seconds from pen-down. Use the
provided surface and inversion flag. A hand-drawn gesture is approximate.
Save a recorded trace where possible. Do not interpret playback time as pen lag.

### Application settings

- **Nomad Sculpt** — Check [Keep topology](https://nomadsculpt.com/manual/files#keep-topology)
  on import and avoid merging vertices. Record [Accumulate stroke, area sampling,
  depth filters, spacing and global or per-tool pressure](https://nomadsculpt.com/manual/stroke).
  A global pressure profile alone does not establish a tool's final response.
- **ZBrush** — Keep [export scale, offsets and face options](https://help.maxon.net/zbr/en-us/Content/html/reference-guide/tool/polymesh/export/export.html)
  identical. Record Draw Size, Z Intensity, Focal Shift, alpha, smoothing,
  [Samples including Buildup](https://help.maxon.net/zbr/en-us/Content/html/reference-guide/brush/samples/samples.html),
  [tablet response](https://help.maxon.net/zbr/en-us/Content/html/reference-guide/brush/tablet-pressure/tablet-pressure.html)
  and [No Back & Forth](https://help.maxon.net/zbr/en-us/Content/html/user-guide/3d-modeling/sculpting/sculpting-brushes/no-back-forth/no-back-forth.html).
  The [2026.1 Python API](https://developers.maxon.net/docs/zbrush/py/2026_1_0/manuals/api_overview.html)
  supports recording and replaying existing strokes. The JSON coordinates are
  a guide and cannot be passed directly as a native ZBrush stroke.

## Reproduce in Gu

From the checkout on `gu`, use the daily build and a fresh output directory.
This runs in a separate process that repeatedly loads factory settings.

```sh
build="$HOME/Projects/build_gu"
python="$build/bin/5.3/python/bin/python3.13"
out="$build/clay-23-1"
"$build/bin/blender" -b -t 6 --factory-startup --offline-mode --disable-autoexec -noaudio \
  --python-exit-code 1 -P tools/sculpt_dev/clay_benchmark.py -- "$out" --repeats 5 --sweep
"$python" -B tools/sculpt_dev/test_clay_reference.py -v
```

Open `index.html` to compare presets, relief images and profiles along either
axis. The available presets are Gu Clay, Soft Clay, Clay Buildup, Crisp Strips
and the two Essentials controls. Asset paths, settings before the size override,
pressure curves, all trial metrics and the Gu build are in `baseline.json`.
Inputs use the same explicit 4% diameter spacing across all presets, including
those whose saved spacing is 3%. The 193 × 193 grid and requested radius are
adjustable with `--n`, `--radius` and `--spacing`. Brush diameter is rounded to
whole pixels in the background viewport.

Each case keeps the run at median volume, its front-sheet XYZ coordinates in
`geometry/`, its shaded surface in `images/` and median replay time. The
`geometry.csv` table excludes timing. `--sweep` adds a fixed series for the two
Gu defaults at 193 and 385 vertices per side, radii 0.16, 0.32 and 0.48,
spacing 2%, 4% and 8%, and three rear-sheet conditions. Each variation changes
one input from the standard baseline.

Optionally append `--studies "/path/to/Sculpt Gallery"` for Sienna and Palm.
The benchmark reads the active mesh in each study, exports a clean local OBJ
and tests a pressure ramp on separate geometry copies. The original scenes
stay untouched. Study peaks in `studies.json` measure 3D movement. These meshes
and the two-sheet test are outside the single-grid OBJ comparison.

## Layered projects and foreground checks

Use the editable gallery files for integration tests. Choose a new output
directory outside the gallery. The background script gives each brush a
separate layer and applies Buildup over the Clay pass. It checks stroke
undo and redo, layer visibility, a save and reload of a copy, and retention
of the original sculpt, UV and paint data. The strokes use explicit dabs
with pressure rising from 25% to 100%.

```sh
gallery="$HOME/Documents/ChatGPT/Gu/Studies/Sculpt Gallery"
session="$(mktemp -d)"
export BLENDER_USER_RESOURCES="$session/profile" TMPDIR="$session"
"$build/bin/blender" -b --factory-startup --offline-mode --disable-autoexec \
  -noaudio -t 4 --python-exit-code 1 -P tools/sculpt_dev/clay_production.py \
  -- "$gallery" "$session/projects"
```

For viewport tests, use a separate factory window. Check the log for
`PASS` before using any timings. The dense test runs three trials per
brush at each resolution. It checks geometry before the first move and
restores the flat surface between strokes. Run twice for six trials per
brush.

```sh
BP_TEST_GU_CLAY=1 "$build/bin/blender" --factory-startup --offline-mode -noaudio \
  --enable-event-simulate -p 0 0 1200 900 -P tools/sculpt_dev/viewport.py -- 1000 2236
```

For repeat presses, start a separate process for each resolution. Switching
meshes in the same process after repeated cancellations can leave the test
waiting for a redraw. Run this loop twice for six trials per brush.

```sh
for side in 1000 2236; do
  BP_TEST_GU_CLAY=1 BP_TEST_CLAY_REPEAT=1 "$build/bin/blender" \
    --factory-startup --offline-mode --disable-autoexec -noaudio \
    --enable-event-simulate -p 0 0 1200 900 -P tools/sculpt_dev/viewport.py -- "$side"
done
```

The test measures a second press on untouched geometry before undo, cancels
the extra dab, then verifies that redo restores the first stroke. Use only
`repeat_press_ms` from these runs. Cancellation can change the cost of undo
and which caches survive for subsequent trials.

To exercise the shelf, contact and undo on an editable mesh, substitute
`Sunstone`, `Sienna` or `Palm` in the path below. The test brings the
active gallery object into the temporary session and closes that window
at the end. Use an isolated temporary directory for Gu's recovery file.

```sh
"$build/bin/blender" --factory-startup --offline-mode --disable-autoexec -noaudio \
  --enable-event-simulate -p 100 35 1200 890 -P tools/sculpt_dev/clay_viewport.py \
  -- "$gallery/Palm.blend"
```

For a physical pen trial, omit `--enable-event-simulate` and append
`--pen` after the file name. Draw on the surface from light to firm and
lift. Wait for the heading to change to Clay Buildup and repeat on a
fresh area. The probe passes input through to Sculpt Mode. It accepts a
stroke only if the expected brush changed the mesh and tablet pressure
varied. The log reports aggregate measurements without coordinates. The
press measurement runs from Gu's event handler to the first viewport
POST_PIXEL callback. It excludes device, OS delivery and display scanout.
The dense test times from simulated event submission. Compare timings
within each input method.

## Compare OBJ captures

```sh
"$python" -B tools/sculpt_dev/clay_reference.py "$out" /path/to/captures.json --output comparison.json
```

The importer checks grid connectivity and the original border. A paired
untouched export allows rotation, translation, uniform scale and triangulation
within each grid cell. Never mirror or reorder the grid. A reflected plane
can be indistinguishable from turning it over. Check orientation visually.

Each group reports median, minimum, maximum, signed external-minus-Gu difference
and percent difference relative to absolute Gu magnitude. Near zero, use
absolute differences. First compare the direction of the effect, such as a
ridge rising or falling. Use the measured range of repeated captures when
interpreting the provisional 10% height and volume and 8% width targets.

- Center, peak and trough use signed Z displacement from the starting mesh.
  Ridge and valley sample X = −0.4 and +0.4 on Y = 0. Interpret these as
  relief measurements only on the ridge-and-valley fixture.
- Width sums the interpolated spans at 50% or 75% of the maximum absolute
  displacement across X = 0. On multi-stroke shapes it may include several
  spans. Shoulder slope is the steepest change on that section.
- Volume integrates signed Z displacement over the original XY cells. It is
  a projected measure, including on curved grids. Normalized height and volume
  divide by the nominal radius and radius cubed respectively.
- Roughness is RMS of the unscaled five-point displacement Laplacian. Compare
  like grid densities and tip shapes. Intentional sharp shoulders raise it.
- `back_max` measures peak 3D movement on the disconnected second sheet.
