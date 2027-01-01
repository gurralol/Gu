# Native stylized texture painting

Start with the [artist workflow plan](PAINTING_RESUME.md) for the order of work.
The [native layer backends plan](NATIVE_LAYER_BACKENDS_PLAN.md), Part I, steps 14–19,
tracks implementation and verification.

Work on gu. One buildable tested commit per step, prefix Painting: and step number.
Tick its checkbox in that commit. Never push automatically. Preserve legacy assets and files.
Test with `ctest --test-dir ../build_gu -R '^bl_(texture_paint|stylized_paint|paint_stack)' --output-on-failure`.
Check sculpt, vertex, weight and Grease Pencil after shared changes.

Target native Texture Paint and Image Editor, opt-in advanced brushes and editable PBR stacks.
Keep color scene-linear during compositing and data channels linear. Source images are authoritative.
Target 60/30 FPS at 2K/4K for 128 px single-channel brushes, 30 FPS for 2K four-channel.
Preview target under 100 ms for brushes and one second for quarter-size 2K stylization.
Compare legacy timings within 5%. Profile CPU before GPU work.

## 0. Baseline

- [x] 0.1 Audit painting paths
- [x] 0.2 Build geometry evaluation scene
- [x] 0.3 Model character, chest and satchel
- [x] 0.4 Replay deterministic strokes
- [x] 0.5 Measure latency, memory, undo, redraw and uploads
- [x] 0.6 Capture Essentials and model reference images

## 1. Brush library

- [x] 1.1 Author original masks
- [x] 1.2 Create six foundational brushes
- [x] 1.3 Complete sixteen presets
- [x] 1.4 Package Essentials catalog
- [x] 1.5 Render stroke thumbnails
- [x] 1.6 Paint evaluation models and document limitations

## 2. Deposition

- [x] 2.1 Opt-in DNA/RNA settings
- [x] 2.2 Bounded coverage calculation
- [x] 2.3 Projected painting
- [x] 2.4 Image Editor painting
- [x] 2.5 Pressure curves and controls
- [x] 2.6 Spacing compensation
- [x] 2.7 Retune assets

## 3. Dynamics

- [x] 3.1 Replayable stamp seeds
- [x] 3.2 Size and flow jitter
- [x] 3.3 Smooth directional rotation
- [x] 3.4 Aspect and tilt
- [x] 3.5 Directional scatter
- [x] 3.6 HSV variation
- [x] 3.7 Surface grain
- [x] 3.8 Resampling and taper
- [x] 3.9 Expression UI
- [x] 3.10 Retune brushes

## 4. Preview

- [x] 4.1 Isolated canvas
- [x] 4.2 Cached live updates
- [x] 4.3 Interactive input
- [x] 4.4 Silhouette cursor
- [x] 4.5 Group settings
- [x] 4.6 Improve browsing

## 5. Mixing

- [x] 5.1 Stable dab sampling
- [x] 5.2 Textured smudge
- [x] 5.3 Pickup and persistence
- [x] 5.4 Wet and dry mixing
- [x] 5.5 Seam continuity
- [x] 5.6 Four mixer presets

## 6. Material painting

- [x] 6.1 Material-owned paint stack
- [x] 6.2 Principled setup operators
- [x] 6.3 Shared coverage across channels
- [x] 6.4 Channel locks
- [x] 6.5 Signed height and derived normals
- [x] 6.6 Inspection modes
- [x] 6.7 Atomic undo
- [x] 6.8 Six material presets

## 7. Layers

- [x] 7.1 Persistent ordered layers
- [x] 7.2 Linear compositing
- [x] 7.3 Layer management UI
- [x] 7.4 Masks
- [x] 7.5 Fills
- [x] 7.6 Adjustments
- [x] 7.7 Groups and clipping
- [x] 7.8 Dirty region caches
- [x] 7.9 Merge and flatten
- [x] 7.10 Packing and recovery

## 8. Mesh maps

- [x] 8.1 Bake interface
- [x] 8.2 Curvature and cavity
- [x] 8.3 AO, position and normals
- [x] 8.4 Invalidation
- [x] 8.5 Generated masks
- [x] 8.6 Brush restrictions
- [x] 8.7 Lighting generators

## 9. Stylization

- [x] 9.1 Editable filter layer
- [x] 9.2 Color simplification
- [x] 9.3 Orientation fields
- [x] 9.4 Stroke synthesis
- [x] 9.5 Detail protection
- [x] 9.6 Palette control
- [x] 9.7 Edges and cavities
- [x] 9.8 Baked lighting
- [x] 9.9 Surface finish
- [x] 9.10 Quarter resolution preview and cancellable refinement
- [x] 9.11 Convert to paint
- [x] 9.12 Six style presets

## 10. Production

- [x] 10.1 Flattened maps
- [x] 10.2 Tangent conventions
- [x] 10.3 Export presets
- [x] 10.4 Color encoding
- [x] 10.5 UDIM stacks
- [x] 10.6 Multi-material strokes
- [x] 10.7 Portable assets
- [x] 10.8 Maintenance tools

## 11. Polish

- [x] 11.1 Profile pipeline
- [x] 11.2 CPU optimization
- [x] 11.3 GPU acceleration with fallback
- [x] 11.4 Cache budgets
- [x] 11.5 Tablet and mouse testing
- [x] 11.6 UI polish
- [x] 11.7 Finish three demos
- [x] 11.8 Documentation
- [x] 11.9 Final regression suite

## 12. Material channels

- [x] 12.1 Per-channel UV patterns and blend modes on paint layers
- [x] 12.2 Live surface pattern catalog and independent baking per material channel
- [x] 12.3 Thumbnail browser and selected pattern previews per material channel
- [x] 12.4 Interpolate channel endpoints and retain optional pattern masking
- [x] 12.5 Link pattern signals across material channels with independent ranges
- [x] 12.6 Invert a channel pattern independently of its source

## 13. Layer painting

- [x] 13.1 Ctrl-drag to erase alpha with the active Draw brush
- [x] 13.2 Add transparent multicolor Paint Layers and uniform Fill Layers from a split button
- [x] 13.3 Paint material channels independently, expose Principled inputs and keep the channel panel visible
- [x] 13.4 Stress ordinary saves, overwrites, copied layers and independent channel edits

## Findings

13.4 — Run `../build_gu/bin/blender -b --factory-startup --python-exit-code 1 -P tests/python/sculpt_paint/stylized/stack_stress.py -- 60 256`.
Arguments set cycle count and image resolution. Use `-- 9 2048` for the
larger workload. The test hashes every RGBA value including invisible RGB and
checks masks, copied images, color spaces and layer metadata after each reopen.
It also replays ten Gouache strokes across five channels with undo and redo.
No explicit Pack operation precedes saving.

Gu Release passed 60 cycles at 256 and nine at 2048, growing to 24 images.
A separate fresh-process check of a mixed sculpt and paint project recovered
the previous version from .blend1 and the latest from .blend. These tests use
temporary storage and internally packed canvases. They do not simulate power loss.

Median 2K save time was 182 ms for the single-layer brush workload. Replacing
six images with noisy data per cycle in the growing stack took 4.16 s to save
and 2.14 s to open. Profile image encoding and decoding separately from file I/O.
The background stack_benchmark.py measured 274 ms cold and 46 ms unchanged
for 2K color. CompositeCache still reads full images and hashes tiles on a cache
hit. Investigate tracking dirty regions while preserving invalidation for undo,
reload and direct pixel edits. The 512 filter took 246 ms with stamps and 88 ms
without. These measurements exclude viewport redraw.


0.1 — Release build 2c93a80ac37e, both bl_texture_paint tests passed (11.56 s total).
The existing brush suite covers standard projection and conditionally exercises experimental painting on alpha builds.

- paint_stroke.cc supplies spaced samples, jitter, pressure and rotation. paint_image_ops_paint.cc
  dispatches by editor, experimental preference, brush support and switch mode. Keep creation,
  retrieval and preconditions in sync. Image strokes bracket edits with image undo.
- paint_image_2d.cc caches curve and texture masks and blends against undo tiles or the canvas.
  paint_image_proj.cc projects visible triangles into buckets, applies clipping, seam bleed,
  occlusion and symmetry, and tracks per-pixel ushort coverage. Both use paint_use_opacity_masking.
  Projected strokes tag dirty image regions for redraw. Smear needs stable source sampling.
- paint_image_3d.cc operates on PBVH pixels and an active canvas. Keep unsupported tools on
  projection. Do not reuse sculpt flow for texture deposition. Preserve ordinary Strength and
  Accumulate, including existing pressure and spacing behavior.

0.5 — Run tests/python/sculpt_paint/stylized/benchmark.py with factory startup, -t 4,
-noaudio, first in background, then in a disposable 960×720 foreground process.
Release cefcf452d8a4 for strokes and 2c93a80ac37e for display. Medians of three after one warm-up, milliseconds.
Projected 65-event curve on Suzanne, byte image, 16/128/512 px brush diameters.
RSS is process high-water MiB. Display costs measured separately in Image Editor
using window draw/swap and full upload synchronized by one pixel readback.
These are whole operators, not frame-rate measurements.

| Size | Stroke | Undo | Peak RSS | Redraw | Upload |
| --- | --- | --- | --- | --- | --- |
| 1K | 13.80/10.63/71.05 | 6.38/8.45/8.00 | 335 | 3.19 | 0.71 |
| 2K | 17.09/18.86/209.46 | 6.17/6.63/6.45 | 423 | 1.83 | 1.91 |
| 4K | 24.27/36.58/900.08 | 6.51/6.51/10.62 | 748 | 16.67 | 39.32 |

0.6 — Reference capture exposed a one-pixel hardcoded replay radius. The table above
uses corrected event radii. Run reference.py with -- <new directory> for rendered
flat and studio fixtures and six unwrapped projected draw brush samples.

1.6 — All sixteen installed brushes activated and changed image data. All four CTests
passed in 11.29 seconds. Run studies.py in a separate factory-startup Blender window
with -p 0 0 960 720 and -- <new folder>. It exits after saving packed painted copies.
The foreground view is needed to refresh matrices. The studies show isolated marks,
not finished artwork. Glaze can saturate under dense samples, dry strands repeat,
and ink taper requires explicit radius modulation. The shared toolbar size is a
diameter while replay events take radii. CPU timings and references use both.

2.7 — Twelve solid-color Draw presets now use bounded deposition. Crosshatch, Stipple,
Speckle and Textured Smudge keep legacy behavior. Gradients and color textures fall back
to Strength and Accumulate. Mask textures are supported. Flow uses the brush strength
pressure curve. Opacity pressure is linear. Compensation uses 10% diameter as reference.
All 11 selected CTests passed (52.66 seconds), including brush and image undo suites,
asset loading, settings round trip, transparent painting, deposition, replay, sculpt,
vertex, weight and Grease Pencil. Release excludes experimental alpha-only checks.
WITH_GTESTS is off. A standalone C++ check covered all 65,536 initial mask values.

3.10 — Release build c45816c0107a with the retuned library passed 12/12 selected
CTests (36.47 seconds). All eight painted images reopened packed. Steps 3.3–3.7
were built and tested together. Taper and speed operate on Blender's existing
distance-spaced input. The end taper buffers at most 1024 dabs and finishes on
release. Tablet tests use simulated pressure and tilt, not hardware. Preview
thumbnails are illustrative swatches. Live preview is the next milestone.

11.1 — Release binary 27977931f9b3 with the installed scripts through 6153376ddcc.
Run stack_benchmark.py and benchmark.py separately with factory startup, -b -t 4 -noaudio.
Median milliseconds after warmup. The two-layer 2K color composite took 435.90 cold,
169.01 unchanged. Quarter-size source extraction took 149.95 and styling 313.59
(98.44 without stamps). Peak 544.6 MiB. A projected 65-event Gouache stroke into
one 2K alpha image driving four shader channels took 7.32 ms excluding display.
These figures do not establish interactive frame rates. The legacy 16/128/512 px
diameter runs took 13.36/7.86/59.93 ms at 1K, 16.96/14.77/204.80 at 2K and
24.20/34.76/808.97 at 4K. No measured legacy median exceeded baseline by 5%.

11.2 — CPU optimization uses broadcast coordinates, cached validity and rotation,
and strided extraction before copying. One-shot composites skip hashing.
Same benchmark after optimization: 276.39 ms cold, 47.54 unchanged, 25.72 source,
239.26 filter, 79.76 without stamps, 7.20 per 65-event stroke. Three random
320×345 images at brush widths 2, 9 and 65 matched the previous stamp path exactly.

11.5 — Synthetic mouse, pressure and rotating pen tilt traces on Filbert passed in
both Image Editor and projected Texture Paint, including seeded repeatability and
undo. Foreground mouse drags were simulated on the preview pad. Physical tablet
drivers, tilt calibration and subjective feel remain unverified.

11.9 — Rebuilt the sibling Release executable from 11caab331b8 and compared installed
painting scripts and the brush library to the checkout. All 19 selected CTests passed
in 40.79 seconds with two jobs. Selection included texture, stylized and stack tests,
sculpt brushes and curves, Grease Pencil paint, vertex and weight brushes. Run
`python3 tests/python/sculpt_paint/stylized/foreground_tests.py ../build_gu/bin/blender`
with a working display. Four foreground tests passed, including compute comparison
(maximum absolute error 3.25e-6) and simulated device failure. All three demo
files reopened with two audited material stacks each. WITH_GTESTS was off.
Frame-rate targets and physical tablet performance have not been verified.

13.2 — Start Painting and the + button create a transparent Base Color canvas. The
arrow offers Add Paint Layer and Add Fill Layer. New Folder stays in Organize Paint
Layers. Paint layers use the brush color and store straight sRGB and coverage in
one RGBA image. Roughness, metallic and height start locked. Existing layers and
calls to paint_layer_add() without a kind retain their previous coverage behavior.
Use kind='PAINT' or kind='FILL' to request either new toolbar action from Python.

13.3 — On a Paint Layer, click the brush next to a channel to select it and unlock
it. Each target has its own image and alpha. Scalar channels read red as data,
with a grayscale brush control and signed remapping for Height. Shared layer
opacity, masks and clipping still apply. The padlock alone retains the existing
shared coverage behavior until an independent canvas is selected.

In an editable stack, Add Channel offers Principled inputs, AO and custom maps.
New outputs on Paint Layers select an independent canvas. Fill Layers retain
value and image sources. Transmission Weight and Thin Wall use the corresponding
Principled inputs. Use EXR for values outside the unit interval. The Base Color
picker no longer replaces the pattern owner while drawing the panel.
