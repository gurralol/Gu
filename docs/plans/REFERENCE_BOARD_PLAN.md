# Reference Board image adjustments

Make it easy to study form while sculpting. Correct individual photographs once, switch the
whole board to black and white with one key, then return to the corrected colors. The usage guide and measured results follow the checklist.

Work on `gu`. For implementation, make one tested commit per numbered step and tick
its checkbox in that commit. Include regression coverage as each feature lands. Keep image
processing in native code and GPU shaders, with Python for the UI, keymap and tests.

## Artist workflow

Keep the existing board selector and Pack button. Add two controls beside Pack. The first
shows whether board grayscale is active. The second opens a compact popover. Make both
available from View for narrow editors.

```text
View   Add   Image       [ Board ▾ ]       [ ◐ ] [ Adjustments ▾ ] [ Pack ]

                         Adjustments                  [ Show Original ]
                         [ Entire Board ] [ Selected Images (3) ]
                         [✓] Enable Adjustments       [ Presets ▾ ]
                         [ ] Black & White

                         ▾ Light
                           Brightness     ─────●─────    0.00
                           Contrast       ─────●─────    0.00
                           Exposure       ─────●─────    0 EV
                           Gamma          ─────●─────    1.00
                         ▾ Color
                           Saturation     ─────●─────    1.00
                           Hue            ─────●─────      0°
                           Temperature    ─────●─────    0.00
                         ▸ Levels
                         ▸ Study Tools
                         ▸ Curves
                         [ Reset Board Adjustments ]
```

- **Black & White** in the header or proposed shortcut **B** over the References window
  always controls the whole board, regardless of selection or popover scope. Preserve
  saturation, hue and all other settings. Use a separate grayscale flag for each item.
- **Entire Board** is the default scope. Board settings also affect newly added images.
  **Selected Images** edits the selected placements, including independent copies of the
  same image. Show mixed values and change only the field being edited. Disable this scope
  with no selection. Changing scope never changes the picture.
- **Enable Adjustments** bypasses only the current scope. **Show Original** temporarily
  bypasses both scopes in the current editor, including flip. Indicate comparison in the
  header, clear it on board switch or reload, and return to the adjusted view on edit.
  These actions never discard slider values.
- Support Blender's individual field reset and a scope-specific reset with a clear label.
  Resetting the board leaves individual corrections intact. A separate **Reset All**
  confirms before clearing the board and every item. Each drag, preset or reset is one
  undo step. Escape restores the values from the start of a drag.

## 1. Essential adjustments

- [x] **1.1 Establish the baseline.** Extend `tests/python/bl_references.py` with a board
  containing repeated uses of a shared material image, a packed image and two editor views.
  Capture unadjusted GPU output for a gray ramp, saturated patches, transparency and
  floating-point highlights. Keep an older file for compatibility checks.
- [x] **1.2 Store settings.** Add a reusable settings struct to `ReferenceBoard` and
  `ReferenceBoardItem` in `source/blender/makesdna/DNA_space_types.h`. Expose it in
  `source/blender/makesrna/intern/rna_space.cc`. Keep scope and comparison state local to
  `SpaceReferences`. Initialize neutral values on create and version old files, including
  nonzero defaults. Verify save, reopen, independent board copies and undo.
- [x] **1.3 Add GPU grayscale.** In `source/blender/editors/space_references/space_references.cc`,
  keep the current built-in shader for neutral and original views. Add a dedicated shader
  for adjusted draws using the same acquired image texture. Compute luminance in linear
  Rec.709 RGB with weights 0.2126, 0.7152 and 0.0722. Preserve alpha, match the existing
  scene-linear to sRGB conversion exactly once and keep labels, handles and background
  untouched. Check equal RGB output and unchanged neutral grays.
- [x] **1.4 Wire up interaction.** Add undoable actions in `references_ops.cc` beside the
  drawing code. Implement both scopes, mixed selection edits, reset, bypass and comparison.
  Add header controls and popover in `scripts/startup/bl_ui/space_references.py`. Check
  conflicts before binding B in `km_references` in
  `scripts/presets/keyconfig/keymap_data/blender_default.py`. Redraw all views of a
  changed board. Verify the shortcut leaves Sculpt Mode bindings alone.
- [x] **1.5 Add Light and Color.** Implement exposure in stops, brightness, contrast,
  gamma, saturation and hue with live preview, numeric input and neutral defaults as
  shown above. Keep gamma positive and wrap hue. Test each neutral setting, extremes,
  cancellation and an edit to mixed selections. Verify grayscale toggles restore the
  exact prior color result.

**Stage check** — Brighten one dark reference, toggle the entire board to grayscale, then
toggle back. Only that reference stays brighter. Show Original in a second editor and
compare both views. Reopen the file and verify the corrections and original source pixels.

## 2. Levels and study tools

- [x] **2.1 Levels.** Add black point, midtone gamma and white point with neutral values
  0, 1 and 1. Provide draggable handles and numeric fields. Keep endpoints ordered with
  a minimum gap and prevent division by zero. Reserve space for the stage 3 histogram.
  Verify endpoints and midtones on a known ramp.
- [x] **2.2 Value studies.** Add mutually exclusive Off, Posterize and Threshold modes.
  Expose the posterize count (2–32, default 5) and threshold (0–1, default 0.5).
  Quantize perceived brightness for posterize and output pure black or white for
  threshold. Add an independent Invert switch. Check five distinct grays on a ramp
  and exact behavior at the threshold.
- [x] **2.3 Horizontal Flip.** Mirror local texture coordinates inside each image.
  Keep position, bounds, packing, hit testing, rotation and handles unchanged. Two
  enabled flips cancel. Check rotated and transparent images.
- [x] **2.4 Blur.** Use an adjustable radius in source pixels and an alpha-aware GPU
  filter. Avoid bleeding at edges. Bound temporary storage and reuse filtered results
  while panning. Verify zero radius is free of extra passes and compare at several zooms.
- [x] **2.5 Presets.** Add the recipes below to both scopes. Apply from neutral settings
  in one undoable action, leaving the other scope intact. Let the artist refine the
  resulting sliders. Test switching presets without accumulating prior effects.

| Preset | Starting recipe |
| --- | --- |
| Original | Reset the chosen scope to neutral |
| Grayscale | Black & White |
| High Contrast | Increase contrast while retaining color |
| Sculpt Study | Black & White and moderate contrast |
| Plane Study | Black & White and five posterized values |
| Silhouette | Threshold at 0.5 |
| Primary Forms | Black & White and soft blur |
| Shadow Detail | Raise Shadows by 0.6 |

**Stage check** — Compare Plane Study, Silhouette and Primary Forms on the same portrait.
Check that moving, rotating, packing and zooming still work, and that undo restores each
previous recipe. Tune preset strengths on light, dark and low-contrast references.

## 3. Advanced adjustments

- [x] **3.1 Shadows, highlights and temperature.** Add neutral-centered controls for
  lifting dark tones, compressing highlights and warming or cooling an image. Preserve
  available highlight detail before display clipping. Explain in tooltips that clipped
  source detail cannot be recovered. Check gray ramps, skin tones and HDR input.
- [x] **3.2 Live histogram.** Show the luminance distribution entering Levels for the
  current scope. Sample each included placement equally, ignoring transparent pixels,
  missing images, pan and zoom. Label the scope and show an empty state. Cache bounded
  samples and refresh on relevant changes without blocking each redraw. Check known bins.
- [x] **3.3 RGB curves.** Reuse Blender's curve widget for master and individual RGB
  channels. Upload a cached lookup table per edited curve set. Review ownership in
  `source/blender/blenkernel/intern/reference_board.cc` before adding pointer data.
  Its current item list copy and free paths assume shallow storage. Cover deep copy,
  serialization, undo, reset, deletion and GPU resource cleanup.
- [x] **3.4 False Color.** Add a diagnostic palette with a labeled dark-to-light legend.
  Map final luminance to fixed bands and keep the underlying adjustments intact.
  Temporarily suppress the palette when board Black & White is enabled so the shortcut
  always gives a monochrome view. Verify band boundaries and restoration.
- [x] **3.5 Validate the complete workflow.** Run the checks below, document controls,
  preset values and interaction rules, and record performance and remaining limitations.

## Drawing and verification

Apply item adjustments first, then board adjustments. Within each scope use flip and blur,
exposure and temperature, shadows and highlights, brightness and contrast, gamma, levels,
curves, hue and saturation, grayscale, invert and the value study mode. Apply the false
color diagnostic last, with board settings taking precedence if both request a palette.
Keep intermediate precision through both scopes. Define display-referred controls against
the displayed ramp and test their mapping back to linear values. Avoid early clipping.
Never write into an Image, repack a file or create duplicate image data for adjustments.

Run the existing background suite from the checkout with the updated build.

```sh
~/Projects/build_gu/bin/blender -b --factory-startup --python-exit-code 1 --python tests/python/bl_references.py
```

Use a GPU-enabled test or interactive session for pixels and responsiveness. Background
operator tests alone cannot establish what the editor displays.

- Compare neutral and bypassed output against the baseline. Check alpha edges, missing
  images, packed and linked sources, unchanged file contents, material appearance and
  unchanged image data-block count. Exercise narrow headers, empty boards and read-only data.
- Verify shared board updates across areas, independent editor comparisons, mixed values,
  undo/redo, cancel, board duplication, older files and save/reload.
- Record hardware, backend, frame times and peak GPU memory for the same board before
  and after adjustments. Compare idle, slider drag, pan and zoom with one 4K reference
  and a board of 20 visible 2K references. Target 30 FPS or better for interactive
  adjustments where the baseline supports it. Measure blur and histogram separately.
  Check memory stabilizes after repeated edits, board switches and editor closure.

## Using the finished controls

In References, click the half-filled square beside the gear or press **B** over the images.
Use the gear for **Adjustments**. Both actions are also in **View**. The header shortcut
always targets the board. It enables the board corrections if they were bypassed.

For an anatomy study, start with **Entire Board → Presets → Plane Study**. Open **Study
Tools** and drag Steps to simplify the forms. To correct one underexposed photograph,
select its placement, choose **Selected Images** and raise Exposure or Shadows. The board
effect stays on top of that adjustment. Click **Show Original** to compare in just this
editor. A dash beside a control indicates different values in the selection. Dragging
sets the field across the selection, and Escape restores each starting value.

| Control | Behavior |
| --- | --- |
| Light | Exposure covers ±8 stops. Contrast pivots at 50% display gray. Gamma above 1 brightens midtones. Shadows and Highlights adjust dark and light tones by up to two stops. |
| Color | Saturation 1 is neutral. Hue rotates around the gray axis in degrees. Positive Temperature warms the image. |
| Levels | Read the histogram before the current scope's Levels. Drag the three sliders or type values. Endpoints keep a gap of at least 0.001. |
| Study Tools | Posterize uses 2–32 value steps. Threshold uses black below the cutoff and white at or above it. Flip works in local image coordinates. |
| Curves | Add RGB Curves, then edit the composite or individual channels. For a group, edit the first selected curve and copy it to the selection. The X removes the curves. |
| False Color | Six equal display-brightness intervals run from dark blue at 0% to red at 100%. Board grayscale temporarily hides the diagnostic colors. |

The presets start from neutral. High Contrast uses +0.4 contrast and Sculpt Study uses
+0.2 with grayscale. Plane Study uses five grays. Silhouette uses a 0.5 cutoff. Primary
Forms uses grayscale and a 12-pixel blur. Shadow Detail uses +0.6 Shadows. Grayscale
enables only Black & White. Original resets just the chosen scope.

### Implementation notes

- The histogram estimates luminance from 32 × 32 GPU samples per placement. Each nonempty
  placement has equal weight. Fully transparent samples have zero weight. Cached bins
  ignore position, rotation, pan and zoom. Very small details can be missed.
- Blur uses a nine-tap filter over the image's existing mipmaps. For bounded work the two
  blur radii combine in quadrature before color correction. This approximates two separate
  passes and may differ when a nonlinear placement correction is active.
- Shadows and Highlights redistribute available detail. They cannot reconstruct clipped pixels.
- The diagnostic legend uses percentages of display brightness.

### Verification

Run `tests/python/bl_references.py` with the background command above. Run the separate
pixel regression in a disposable window from the checkout. Repeat with `opengl` in
place of `vulkan`.

```sh
~/Projects/build_gu/bin/blender --factory-startup --gpu-backend vulkan -p 60 60 1000 750 --python-exit-code 1 --python tests/python/bl_references_gpu.py
```

On Linux with an RTX 4070, all 11 background tests and both GPU runs passed. The
`gpu_cpp_shaders_bsl` lint target also compiled. Reopening a pre-adjustments file kept
the board and placement neutral. Checks covered linked read-only boards, missing images,
shared material images, copies, packing, independent views, presets, curve ownership
and save/reload. Pixel tests included transparency, saturated primaries, floating-point
highlights and both sides of each diagnostic boundary.

Simulated input in a factory-startup window verified B, selection edits, Escape and one
undo/redo cycle. With two placements starting at 0 and 0.25 brightness, a drag set both
to 0.156. Escape and undo restored the two distinct values. Redo restored 0.156 on both.
The expanded Levels panel showed equal histogram peaks for the two placements.
A narrow second view showed the same image in original color alongside a false-color view.

### Redraw measurements

Vulkan, 1000 × 750 window. Each workload used three warm-up frames followed by 16 timed
`DRAW_WIN_SWAP` iterations. Times below are median milliseconds for a forced window redraw.
The drag workload changed Brightness by 0.005 each frame while board grayscale was active.
The histogram workload also requested the bins. These short synthetic runs include UI work
and driver scheduling, and do not establish a speedup over the baseline.

| Workload | One 4096² image | Twenty 2048² images |
| --- | ---: | ---: |
| Baseline idle / pan / zoom | 3.20 / 2.86 / 3.03 | 2.81 / 3.01 / 3.00 |
| Neutral idle / pan / zoom | 1.70 / 1.65 / 1.60 | 1.58 / 1.59 / 1.59 |
| Adjusted drag / pan / zoom | 1.68 / 1.60 / 1.55 | 1.60 / 1.59 / 1.60 |
| Histogram refresh / cached | 1.84 / 1.54 | 1.88 / 1.63 |
| Blur / blur with curves | 1.59 / 1.59 | 1.71 / 1.59 |

Device-wide memory sampled at 100 ms intervals started at 581 MiB and peaked at
1508 MiB while switching back to the 3D View. It ended at 583 MiB after exit. With both
boards loaded, usage stayed at 1478 MiB across three batches of 48 timed board switches.
A separate test of 48 curve edits and editor changes stayed at 692 MiB in all four
batches. These readings include other applications. The original run recorded 523 and
1223 MiB after loading the two workloads, without a pre-launch measurement.

The 30 FPS target was met on this setup. Measurements use generated images. Other GPU models, Metal, and subjective preset tuning on portraits remain
untested.
