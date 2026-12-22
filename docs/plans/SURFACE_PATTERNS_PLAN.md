# Surface Patterns

Artists should be able to pick an organic pattern for a brush or generate surface detail across a layer in BlendPhys. Both workflows should be easy to use in sculpting and texture painting.

# In scope

- Browse built-in image masks and adjustable procedural generators together in one thumbnail browser. Include scales, fur, skin and noise. Artists can also import their own images.

- Make it easy to select a mask for a sculpt or texture paint brush.

- **Live procedural layers.** Adjust noise and other pattern settings at any time in sculpting and texture painting. Use a mask to limit the effect to selected areas.

- **Independent layers.** Sculpt and paint layers use the same library. Each layer has its own pattern settings and placement. Resizing sculpted scales leaves the painted pattern unchanged.

- **Optional baking.** Keep hand edits on separate layers while the generator is live. Bake the visible effect into a regular layer to edit the generated detail directly with brushes.

# Procedural library

Build a shared foundation and add all six families in stages. The individual generators below are a proposed starting set.

- **Noise** includes Perlin, fractal, Voronoi, ridged and white noise.

- **Skin** includes pores, wrinkles and fine grain.

- **Scales** includes fish, reptile, hexagonal and irregular patterns.

- **Fur** includes directional strands, clumps and short fur.

- **Organic patterns** include veins, cracks and cellular patterns.

- **Natural surfaces** include bark, rock and wood grain.

# Brush application

Each mask has a default mode. Artists can switch modes from a dropdown in both sculpting and texture painting.

- **Stamp** places one impression with adjustable size and rotation.

- **Stroke** repeats the pattern along the path and follows the stroke direction.

- **Surface** keeps the pattern fixed to the model. Turning the view or starting another stroke preserves its placement.

- **Stencil** projects a movable image from the viewport.

- **Scatter** varies the placement, rotation and size of impressions.

# Direction, scale and density controls

- **Rotation** sets the overall angle of the pattern.

- **Stroke direction** aligns impressions with the path of the brush.

- **Flow Brush** lets artists comb directional patterns directly on the surface. Keep local directions on the layer when the artist changes settings such as fur length, density or seed.

- **Scale Brush** changes the size of individual features locally.

- **Density Brush** changes how many features appear in an area. Where the generator supports independent controls, adding more fur strands preserves their size, and resizing them preserves their count.

# Texture paint channels

Each procedural paint layer uses one pattern for any combination of Base Color, Roughness, Metallic and Height. Each channel has its own enable switch, values, intensity and inversion.

For example, one scale pattern can raise the scales in Height and lower their Roughness while leaving Metallic untouched. Changing the pattern updates all enabled channels on that layer. Sculpt layers stay independent.

# Mapping and UVs

Artists can sculpt, preview live procedural materials and paint local pattern controls before unwrapping a model. Require a UV map only for direct painting into texture images and baking to texture images. Baking sculpt detail into a regular sculpt layer stays available without UVs.

- **3D object space** samples a pattern within the model, useful for noise and pores.

- **Triplanar mapping** blends projections from three axes so artists can use images without unwrapping.

- **UV mapping** follows an existing unwrap for precise placement.

## Proposed storage for local controls

Store each layer’s mask, flow, scale and density on the surface. Sample these controls separately from the generated detail so a coarse mesh can still display fine material patterns. Mesh density limits how finely artists can paint these controls and sculpt real relief.

# Remeshing

Preserve the original object. On the remeshed copy, keep generators editable, transfer each layer’s mask, flow, scale and density, then regenerate the detail. Small differences from surface projection are acceptable. Verify that changing a generator on the copy leaves the original unchanged.

The existing sculpt transfer in `source/blender/editors/sculpt_paint/mesh/sculpt_layers.cc` already projects offsets and masks. The current remesh transfer samples one value per new vertex before assigning corner data. UVs on opposite sides of a seam can therefore lose their separate coordinates.

## UV fallback

Preserve UV placement where possible. If the transfer cannot preserve it, identify the affected layers and offer triplanar mapping on the copy. Explain that the pattern may shift. Switch only if the artist accepts. Keep the original object and all editable controls intact.

# Implementation plan

Start with skin pores on a curved model without UVs. Pick the same preset for a sculpt brush, a paint brush and two live layers. Change the sculpt seed and confirm that the material stays fixed. Prove this path before building the full catalog.

## Architecture and ownership

A library asset supplies an image or generator, defaults, a preview and supported controls. Selecting it copies settings into the active brush or layer. Keep references to source images and save the generator version and seed so library updates cannot silently change existing work.

Use one native sampling contract for brushes, sculpt layers and baking. Given a stable surface position, mapping, settings and local controls, return a grayscale value. Define the sign of relief separately. Compare the material shader against the same reference samples. Keep Python responsible for UI, asset setup and paint stack integration.

Store sculpt settings with the mesh stack and material settings with the paint layer. Key local controls by layer on each mesh. Test two objects sharing a material so their painted controls stay separate. Rebuild previews and cached results from saved inputs.

## Working rules

Work on `gu`. Use one buildable, tested commit per numbered step. Prefix commits with `Surface Patterns:` and the step number. Tick the checkbox in that commit only after verification. Use `~/Projects/build_gu` for builds and tests. Keep existing brushes, files and stacks compatible.

## 0. Baseline and feasibility

- [x] **0.1 Capture reference cases.** Register tests under `tests/python/sculpt_paint/` in `tests/python/CMakeLists.txt`. Record existing brush output, layer behavior, timings and memory on an unwrapped mesh, a UV-free curved mesh and a mesh with a deliberate seam. Check original files reopen unchanged.

- [x] **0.2 Prove consistent pore placement.** Use the seeded pore calculation in `mesh/brushes/clay.cc` as a reference. Compare native sampling, viewport material and rendered output at known rest positions. Measure differences and agree on tolerances before expanding. If a shader cannot reproduce the sample, resolve that path before adding generators.

## 1. Shared library and brushes

Depends on the sampling check in 0.2.

- [x] **1.1 Save pattern settings.** Add versioned settings and image references with an inactive default. Test duplication, undo, reload, packed images and a missing external image. Keep the missing reference available for relinking.

- [x] **1.2 Build the picker.** Open the same searchable thumbnail browser from both brush settings and both layer stacks. Start with pores, noise and an imported grayscale image. Show only supported controls. Test selection, clearing and restoration of the previous brush.

- [x] **1.3 Connect both brush paths.** Start at `BKE_brush_mask_texture_get` in `blenkernel/intern/brush.cc`. Apply Surface mode using stable model coordinates. Replay two overlapping strokes from different views. Check alignment and preserve pressure, falloff and protected regions.

## 2. First live layers

Depends on 1.1–1.3. This is the first milestone for artist review.

- [x] **2.1 Add live sculpt relief.** Extend `mesh/sculpt_layers.cc` to evaluate from the rest surface with signed strength and a layer mask. Change seed, hide, reorder and restore the layer. Verify no accumulated displacement or changes to hand sculpting on separate layers.

- [x] **2.2 Add UV-free material layers.** Extend `scripts/startup/bl_operators/paint_stack.py` so live layers can supply coverage without an image canvas. Start with Base Color and Height. Check viewport and render on a model with no UVs. Preserve existing bump connections.

- [x] **2.3 Complete material controls.** Add Roughness and Metallic and separate enable, values, intensity and inversion for every channel. Verify glossy raised scales with untouched metallic values using a test pattern. Check disabled channels, clipping and layer order.

- [x] **2.4 Review the complete pore example.** Save, reopen and change both layers independently. Confirm that brush strokes remain fixed and live layers update. Record preview latency and visible differences before expanding.

## 3. Mapping and brush modes

Build on the two live evaluation paths in stage 2.

- [x] **3.1 Complete mapping.** Add triplanar image blending and explicit UV selection alongside object space. Rotate the model and camera, inspect axis transitions and test a missing UV map. Only operations writing texture pixels require UVs.

- [x] **3.2 Add Stamp and Stroke.** Test a single rotated impression and evenly spaced repeats following a curved stroke in both modes. Check pressure, symmetry, cancellation and undo.

- [x] **3.3 Add Stencil and Scatter.** Test projection while moving and resizing a stencil. Replay seeded scatter with varied position, rotation and size. Verify all five modes in the dropdown and each preset’s default.

## 4. Local controls

Use a directional fur sample to validate the tools before producing the full fur family.

- [x] **4.1 Paint layer masks.** Store per-layer surface coverage without creating UVs. Test a masked muzzle, hidden faces, independent layers, shared materials, undo and reload.

- [x] **4.2 Add the Flow Brush.** Store a direction tangent to the surface. Comb around an eye and across a curved cheek. Verify continuity after rotation and changes to seed or fur length.

- [x] **4.3 Separate Scale and Density.** Keep feature centers stable when changing size. Vary count without resizing surviving features. Check both effects on a fixed patch and hide unsupported controls for continuous patterns.

## 5. Baking and mesh changes

Depends on stages 2–4. Preserve editable sources during conversion and validate the result before replacing anything.

- [x] **5.1 Bake sculpt relief.** Convert one generator to regular sculpt offsets without UVs. Compare the visible surface before and after, then edit with a brush and undo. Check that the mask is applied only once.

- [x] **5.2 Bake paint channels.** Require valid target UVs for image output. Compare the live preview to baked color and linear data channels, including seams and UDIM tiles. Test cancellation, missing UVs and direct painting after conversion.

- [x] **5.3 Transfer controls during remesh.** Extend the existing layered copy operation for voxel, uniform and adaptive remeshing. Transfer scalar fields and reorient flow on the new surface. Check fur direction, feature count and original object isolation. Reject unreliable projections with a useful warning.

- [x] **5.4 Handle UV seams.** Test intact and split UV islands. Flag uncertain transfers and offer triplanar mapping only for affected layers. Verify accept and decline paths, including unchanged originals.

- [x] **5.5 Check other sculpt workflows.** Test Multires grid changes, Dyntopo transitions and deformation. Preserve layered sources where topology changes would invalidate controls. Report unsupported operations before modifying data.

## 6. Expand the catalog

For each family, ship previews, defaults and brush and layer tests. Compare repeatability, supported controls, viewport output and baking. The generator examples above are candidates for each step.

- [x] **6.1 Noise.** Check repeatability across scales and seeds and inspect fine detail for aliasing.

- [x] **6.2 Skin.** Check pores, wrinkles and grain across a face at several resolutions.

- [x] **6.3 Scales.** Check row overlap, rotation and transitions from small facial scales to larger body scales.

- [x] **6.4 Fur.** Check combed direction and independently varied strand size and count.

- [x] **6.5 Organic patterns.** Inspect branching and continuity across curved surfaces.

- [x] **6.6 Natural surfaces.** Check directional wood and bark alongside irregular rock patterns.

## 7. Release checks

- [x] **7.1 Run regressions and profile.** Build in `~/Projects/build_gu`. Run `ctest --test-dir ~/Projects/build_gu -R '^bl_(surface_patterns|sculpt|texture_paint|stylized_paint|paint_stack)' --output-on-failure`. Check vertex, weight and Grease Pencil after shared brush changes. Compare against stage 0 and the existing sculpt and painting plan budgets, including the 5% legacy regression threshold.

- [x] **7.2 Verify an artist workflow.** Start a creature without UVs, sculpt scales, paint flow and density, preview several material channels, remesh a copy, unwrap and bake. Reopen both versions and verify independent editing. Record screenshots, timings, failures and remaining limits.

- [x] **7.3 Edit active patterns interactively.** Preview sculpt parameters during a drag with one undo step. Separate live material and brush settings from the source for new patterns. Check cancellation, undo, redo and independence.

## References

The existing plans are `docs/plans/SCULPTING_PLAN.md` and `docs/plans/PAINTING_PLAN.md`. Start regression coverage with `native_sculpt.py`, `stylized/stack_test.py`, `stylized/seam_test.py` and `stylized/udim_test.py`.

[ZBrush Surface Noise](https://help.maxon.net/zbr/en-us/Content/html/user-guide/3d-modeling/sculpting/surface-noise/surface-noise.html) illustrates previewing and applying relief. [Substance 3D Painter’s layer stack](https://experienceleague.adobe.com/en/docs/substance-3d-painter/using/interface/layer-stack/layer-stack) provides a reference for procedural masks.

## 0.1 Reference run

Build a43b42987a03, guarded allocator, 129 × 129 sculpt grid. These are single-run observations, not performance thresholds. Output sizes measure the sampled float buffer.

| Fixture | Stroke and readback (ms) | Bytes | Changed components | Peak absolute change |
| --- | ---: | ---: | ---: | ---: |
| Flat UV | 16.68 | 199692 | 238 | 0.0201078 |
| Curved without UVs | 15.70 | 199692 | 302 | 0.0236615 |
| Cylinder with UV seam | 15.58 | 199692 | 293 | 0.0236872 |
| Projected texture stroke | 11.43 | 1048576 | 407 | 0.6862745 |

## 0.2 Pore parity

At 1,024 fixed tile centers on a UV-free plane, peak absolute error against native sampling was 0 in Cycles and 0.000462 in the EEVEE material backend. Use 0.002 absolute tolerance for shader precision. This checks material evaluation, not interactive redraw latency.

## 2.4 Pore study

The UV-free 129 × 129 study restored the sculpted surface after a seed round trip, including the previously drawn wrinkle. The paint seed stayed independent. One guarded run measured 0.99 ms for the material dependency update and 0.69 ms for sculpt regeneration. These CPU timings exclude viewport redraw. The projected brush test covered 2,202 shared texels and changed 180 in each view. EEVEE retained the small precision difference measured in 0.2.

## 7.1 Release measurements

All 38 scoped CTests passed in 78.76 s. On a comparison run, the legacy flat, sphere,
seam and projected cases took 16.46, 15.76, 13.16 and 11.42 ms with unchanged counts
and peaks. None exceeded the 5% threshold in that run. Timing noise limits this comparison.
The foreground window test exercised a Flow stroke and opened the picker in 104 ms.

| Points | Regenerate | Toggle visibility | Local Scale stroke, 21 dabs |
| --- | ---: | ---: | ---: |
| 1,000,000 | 18.27 ms | 6.59 ms | 22.41 ms |
| 4,999,696 | 92.44 ms | 28.28 ms | 112.39 ms |

These are CPU medians from surface_patterns_profile.py, excluding redraw.
Expect a visible pause on release at five million points.

## 7.2 Hatchling study

Run the following from the checkout with a fresh output directory.

```sh
../build_gu/bin/blender -b --factory-startup --python-exit-code 1 \
  -P tests/python/sculpt_paint/surface_patterns_study.py -- /tmp/hatchling
```

Open Hatchling.blend and switch to Material Preview or Rendered mode. Live has
no UVs. Its plate and pore sculpt layers carry Flow and Density respectively.
The material has its own triplanar scales with color, roughness and height.
Unhide Baked in the Outliner and frame it to inspect the separate remeshed
skin with regular sculpt layers, UVs and packed paint coverage and mask.

The 22.85 s run included 0.25 s for voxel remeshing, 0.88 s for the 1024²
material bake, two file opens and a Cycles render. After reopening, editing the
live roughness left the baked value intact and the live Density brush still worked.
Review files are in the local Reviews/SurfacePatterns directory under the project
documents folder. Picker.png shows the foreground brush test and Hatchling.png
shows the live render. The first picker review exposed missing ready-made image
masks. Added Plate, Tuft and Skin stamps and reran all six pattern tests and the
window check successfully.

Choose Patterns in Sculpt or Texture Paint, select a thumbnail by its name,
then use Use on Brush or Add Pattern Layer. Image stamps are packed on first
selection. Brush controls vary by generator. Local controls apply on release
and are limited by mesh resolution. Use regular mesh layers for this workflow.
Multires and dynamic topology changes that would invalidate control data are
guarded. Remesh projection can alter fine details, especially on thin surfaces.

## 7.3 Live parameters

Open the active layer menu in Sculpt Mode and drag Size, Relief, Rotation or Seed
under Live. Rotation appears on directional generators and images omit Seed.
The active pattern keeps its local controls. Use Add or Replace Pattern to change
the generator or mapping. In Material Painting, drag the active pattern values
in Material Preview. In the Patterns menu, On Brush edits future strokes.

The foreground test uses factory UI scale and a 1280 × 940 window.
Run with --factory-startup --enable-event-simulate -p 0 0 1280 940
-P tests/python/sculpt_paint/surface_patterns_live.py and check for PASS.
Size went from 0.150 to 0.183 before release. One undo and redo reproduced the
two vertex arrays exactly. Esc restored geometry and values for Relief, Rotation
and Seed. The 38 scoped regression tests passed. Preview regenerates at mesh
resolution, so update speed depends on vertex count and generator cost.
