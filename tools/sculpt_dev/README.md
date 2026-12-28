# Gu Native Sculpting

Launch **Gu** with `~/Projects/build_gu/bin/blender`. The daily build includes native sculpting. The separate Sculpt Dev installation still uses an isolated profile.

## First stroke

Choose the Sculpting workspace and select a dense mesh. A low-poly cube needs subdivision before small forms can appear. Open **Gu** in the regular brush shelf to see the eleven primary brushes. They also appear in **All** alongside Blender Essentials and custom brushes. The catalog path is **Brushes → Mesh Sculpt → Gu**.

**Picking a preset.** Select a thumbnail, then open **Preset** beside the brush picker or at the top of Brush Settings. For example, choose **Grab → Flesh Grab** to pull soft material. Each thumbnail remembers its last preset in the current workspace. For example, choose **Crease → Carve**, switch to Clay, then click Crease to resume carving. The curved arrow resets that brush and remembers the default. **Search Presets** finds all 53 presets. Saving the file keeps Gu preset adjustments including strength, size, spacing and sculpt profile settings.

| Primary | Starts with | Examples |
| --- | --- | --- |
| Clay | Soft Clay | Fat Pad, Muscle, Thumb Smear |
| SculptGL Clay | SculptGL Clay | Round accumulating clay |
| Clay Buildup | Clay Buildup | Crisp Strips |
| Draw | Round Draw | Fine Incision, Skin Pores, Fine Grain |
| Crease | Sculpt Crease | Carve (cut without pinching), Wrinkle, Hair Groove, Stylized Fold, simulated Fold |
| Pinch | Pinch Edge | Edge Define |
| Grab | Form Grab | Elastic Move, Flesh Grab, Stretch |
| Inflate | Form Inflate | Deflate (or hold Ctrl to invert) |
| Polish | Planar Polish | Surface Flatten, Plane Scrape, Hollow Fill |
| Chisel | Chisel Cut | Soft Bevel, Hair Clump, Hair Rake, Ribbon |
| Soft Tissue | Soft Tissue | Compress, Gather, Settle, Contact |

**Shared tools.** Choose **Preset → Smooth** to start with Edge Aware and use its menu for the other five filters. Set **Shift Smooth** in Brush Settings separately for each brush. Enable the brush icon beside Shift Smooth to share one choice across the scene. Turn it off to resume each preset’s own choice. While masking, Shift smooths mask weights. Choose **Preset → Mask** or press M with a Gu brush in the default keymap to toggle Soft Mask and return to your previous brush. With a stock brush, M uses the usual Essentials Mask. Ctrl inverts brushes that support it.

- **SculptGL Clay** starts at a 50 px radius and 0.5 strength. Drag to add material or hold Ctrl to cut. A stationary click leaves no mark. The pen changes the radius from 25% to 175%, with half pressure matching the mouse. Drag farther than 15% of the base radius to place a dab. Each dab fits a new plane to the visible, front-facing vertices and starts with the original spherical falloff. Reduce the radius to make shallower marks. Only Size uses pressure by default. Auto Smooth and its pen toggle are off. The sphere can reach disconnected parts of the same mesh. Enable Topology auto-masking to isolate the part under the cursor.
- **Soft Clay**, **Crisp Strips** and **Clay Buildup** shape broad forms. The ordinary brush controls for radius, strength, pressure, symmetry, masks, face sets and falloff still apply.
- **Chisel Cut**, **Ribbon**, **Hair Clump** and **Sculpt Crease** follow the stroke direction. Change width, depth, shoulder where available, heading smoothing and tilt response in Brush Settings. The moving ellipse shows working width and the cross ticks show the transverse axis. The larger falloff can still affect the surrounding surface.
- Try **Edge Aware**, **Volume Smooth** and **Directional Smooth** across a sharp ridge. **Surface Relax** redistributes points tangentially. **Planar Polish** flattens relief locally.
- **Soft Tissue** indents with a soft rim. **Flesh Grab** follows the drag. **Gather**, **Compress**, **Fold**, **Stretch** and **Settle** use temporary local XPBD constraints. **Contact** uses other selected visible mesh objects as ray targets. Select the target and then the sculpt mesh last before entering Sculpt Mode. Choose Custom for stiffness, bending and volume controls. These brushes do not advance the timeline or write a simulation cache.
- **Muscle**, **Fat Pad**, **Skin Tension**, **Wrinkle** and **Skin Pores** are detail brushes. Small pores need dense geometry. Adjust grain and seed for the pattern.

## Stroke controls

**SculptGL Clay edges.** Open Shape in the Sculpt Mode header. You can also find
the controls under Brush Settings in Tip & Shape and Falloff.

- **Tip Roundness** changes the footprint from square (0) through rounded corners to circular (1).
  Square and rounded tips follow the local surface and the direction you drag.
  A standalone replay dab without motion uses the cursor angle on the surface.
- **Hardness** sets the fraction of the radius at full influence. A value of 0.5
  leaves the inner half at full strength and fits the falloff into the outer half.
- **Use Brush Falloff** lets you select a preset or edit the Custom curve.
  Turn it off to use the original SculptGL equation. Set Hardness to 0 and
  Tip Roundness to 1 to restore the full original response.

Ctrl reverses the target plane at the same strength. Cutting a ridge can move
the surface farther than building on its crest. The reverse happens in a groove.

**Optional SculptGL Clay stabilization.** In Sculpt Mode select SculptGL Clay
and open **Brush** in the header or **Brush Settings → Brush Behavior** in
the active tool properties. **Clay Buildup Stabilization** starts off. Turn it
on to try these controls together.

- **Stabilize Normal** (0.56) smooths changes in plane orientation.
- **Stabilize Height** (0.43) smooths changes in plane height.
- **Normal Limit** (1.14 radians, about 65.3°) reduces the contribution of
  steeply tilted vertices to the surface sample. Zero disables the limit.
- **Strength Pressure** starts on within this mode and uses the Clay Buildup
  pen curve. Turn it off to test the plane filters at constant strength.
- **Pressure Smoothing** (0.23) smooths strength over distance traveled.
  It leaves the radius response alone.

The strength pen icon follows the active mode. Turning the master off restores
the original pressure choice and curve. The file remembers the filter values
even with the master off. The tip shape, spacing and signed plane offset still
come from SculptGL Clay.

**Size and depth.** At the same zoom, resizing Gu Clay, Clay Buildup, Draw,
Crease, Chisel or Inflate changes the footprint while keeping the same target
depth. Strength still controls buildup and cutting. The depth scale matches
the previous 40 px diameter tip. Surface shape, overlapping strokes and
mesh resolution can still affect the final height. Essentials brushes keep
their original behavior.

**Clay and Clay Buildup.** Both presets use pressure for Size and Strength.
Turn off the pen icon beside Size for a constant tip diameter. The resulting
mark can still widen as the deposit gets taller. The pen icon beside Strength
controls the amount applied at each dab. Edit the two pressure curves separately
in Brush Settings. Saving the file keeps those edits with the Gu preset.
Clay (Soft Clay) starts at strength 0.13 and uses a round tip. Edit its
custom Falloff curve to adjust the ridge shape. The file remembers this
curve separately from Size and Strength. Clay Buildup keeps strength 0.52
and a wider rectangular tip with slightly rounded edges. Both brushes
start with pressure disabled for Plane Offset. If you enable it, Gu saves
that choice in the project. A linked copy of an older brush library keeps
its own settings even if it has the same file and brush names.

With **Topology** auto-masking on, both brushes sample the connected surface
under the pen when fitting their plane. This keeps nearby disconnected
parts from flattening the stroke on a mesh or Multires surface.

With Form Profile set to Standard, Brush Settings includes these controls.

- **Stroke Limit** starts at zero on both brushes. Keep the pen down and
  scrub to build up freely, or hold Ctrl to cut. For the gentler return
  passes from Step 3, try 1.25 on Clay and 1.50 on Clay Buildup. The value
  multiplies the fixed depth scale and effective strength. Lift to start a new layer.
  Reducing pressure leaves the previous deposit in place.
- **Dab on Contact** lets Clay Buildup stamp at the cursor orientation
  as soon as the pen touches down. Turn it off to wait for the first
  movement. A texture set to Rake still needs a direction.

To approximate the earlier Soft Clay preset, set strength to 0.38,
turn off Size pressure and use a softer falloff.

For a pressure-sensitive ribbon, turn up width pressure, depth pressure and tilt aspect in Brush Settings. Try entry and exit taper on one long stroke. Shift smoothing can temporarily switch to Edge Aware, Directional Smooth, Volume Smooth, Surface Relax, Gentle Smooth or Micro Polish. Stroke Guides draws the working tip and target depth. For relief brushes it also samples a cross-section of the dab on a flat plane. Masks, textures, existing relief and physical constraints can change the final shape.

**Shift Alt R** adds another pass along the most recent mesh form stroke. Under **Sculpt**, choose Repeat Narrow, Repeat Wide or Repeat Lightly for alternate passes. Undo removes just that pass. Keep the same view, active object and brush. Replay retains up to 4096 samples with the undo history and is unavailable after reopening a file. Replay uses the current brush settings. Narrow and wide work best on profile brushes such as Ribbon.

The new anatomy presets include Lid Fold, Cheek Plane, Hand Tendon and Palm Crease. Micro Polish smooths small bumps with boundary protection. Hair Rake builds parallel ridges. Physics brushes offer optional Self Contact, measured as a fraction of brush radius. Start with a low value and a small footprint. It uses full-resolution local collision triangles, which can be expensive.

## Sculpt layers

Press **Ctrl Shift L** or click **Layers** in the Sculpt tool header. Once a layer is active its name replaces that label. The same controls appear in Tool properties. Start with **New Layer** on a single-user mesh without shape keys. Ordinary strokes before the first layer become the rest surface.

Each percentage opens a dialog for name, group, signed influence and Replace. Enter the same group name on several layers to toggle visibility together. Negative influence reverses a relief. Replace suppresses underlying relief where the layer has offsets. Solo isolates a layer. Merge Down combines the visible result of two additive layers. Bake keeps the current visible shape and removes the stack.

A brush stroke changes the mesh directly for real-time drawing. When you change the stack, the editor captures any residual in the active layer and recomposes the visible mesh. This also preserves strokes saved before a layer change. Use a visible unlocked layer with nonzero influence for new strokes. **Use Mask** copies sculpt-mask values as coverage, **Erase Masked** attenuates offsets and **Smooth Layer** filters only the active displacement. Clear the layer mask before sculpting further. On regular meshes, **Flip X** reflects offsets using nearest rest points and is approximate on asymmetric meshes.

Multires stores highest-level tangent displacements. Use the same Multires modifier to add subdivisions with additive layers. Switch Replace layers to additive first. Grid smoothing protects shared borders. Avoid applying modifiers, changing shape keys or editing topology under a stack. On a topology mismatch, undo the edit or bake the currently visible shape.

### Copies

Use a regular single-user mesh. Copies appear beside the source without its rig or modifier stack.

- **Baked Copy** creates an independent mesh for Dyntopo. **Shape Keys** converts additive layers on a new object.
- **Voxel Copy** rebuilds the rest surface and projects offsets and masks. **Uniform Copy** creates more even triangles with feature preservation.
- **Refine Unmasked Copy** splits long edges in one pass. Curvature reduces target spacing. Masked endpoints, hidden points, open borders, seams and face set transitions are protected. Matching mirrored points share protection.
- **Show Transfer Error** loads the projection distance as a mask. A value of one corresponds to two target lengths. Check closely spaced surfaces by eye, since the nearest triangle can belong to a different sheet.

### Quad Copy

Open **Sculpt Mode → Remesh → Quad Copy** for an independent quad mesh at
the original location. The preview uses the visible Sculpt Layer mix or the
active Multires sculpt level. Finish any stroke and turn off Dyntopo first.
Use **G** for flow guides and **D** for density. Press **R** to retry, **Tab**
to compare and **Enter** to keep the copy. **Esc** cancels a solve or discards
an idle preview. See the [Quad Copy guide](../quad_remesh/README.md) for
symmetry, strict limits and the optional openclare build.

## Masks and painting

Use **Mask → Surface and Saved Masks** on a regular mesh. Generate cavity, ridge, local up, direction, thickness, selected-object proximity, density, material, face set or scalar attribute masks. Grow, shrink or feather the result. Connected and Surface Distance spread from existing masked points. Combine with Add, Subtract or Intersect. Saved masks are point attributes. They can be used again after reopening the file.

Set up the active material with the texture painting project and an active UV map. **Paint Transfer** in Sculpt Layers reads composite height into a separate layer or reads coverage, roughness or metallic into a sculpt mask. Height uses local units and respects protected points. Shared UV corners are averaged. Transfer a sculpt mask to a paint layer that has no mask, or pack signed visible relief relative to the rest mesh as a floating-point image. These are snapshots. Repeat the transfer after changing the source. Keep faces inside a single UDIM tile.

For a **combined stroke**, choose a non-fill paint layer on a regular UV mesh with no shape keys. In Sculpt Layers increase the Paint slider beside the active paint layer name. The default is zero. On release the stroke adds coverage according to displacement on the active material slot and its UDIM tiles. One undo restores both the mesh and the image alpha. This uses the layer material values and the ordinary byte coverage canvas. Hiding a sculpt layer later affects geometry only. Use **Pack Paint Images** before saving.

Bake cavity, wear, signed relief and tangent normals from Paint Transfer. Check for stale images and use Refresh to update existing references before export. Set edge padding to suit the space between UV charts.

## Gallery and verification

The [Clay benchmark](CLAY_BENCHMARK.md) reproduces six brush profiles, generates
an interactive local report and compares matched OBJ captures with the Gu baseline.

Open **Studies/Sculpt Gallery/index.html** to compare the character views, or **Brushes.html** to search the installed previews. Use Gu to open the corresponding blend files. Select the face, fringe, cape, brooch or palm and enter Sculpt Mode to edit its layers.



Run `ninja -C ~/Projects/build_gu -j 10 install` from the daily checkout. Reserve `tools/sculpt_dev/build` for the separate development worktree. Run `tools/sculpt_dev/test` for the background suite. The foreground test uses `~/Projects/build_gu/bin/blender --factory-startup --enable-event-simulate -P tests/python/sculpt_paint/native_sculpt_ui.py`. Check the log for PASS. The dense benchmark uses `~/Projects/build_gu/bin/blender -b --factory-startup --python-exit-code 1 -P tools/sculpt_dev/benchmark.py -- 317 1000 2236 3162`. Large runs require substantial RAM.

The studies are adaptations of the two existing project files. Use the **Studies/Originals** folder as input and a new folder for output with `~/Projects/build_gu/bin/blender -b --factory-startup --python-exit-code 1 -P tools/sculpt_dev/studies.py -- INPUT OUTPUT`. This replaces same-named study outputs in that folder.

To reproduce the gallery, run gallery.py with the native study directory and a separate output directory. Run hand.py and review.py with the gallery output directory. Pass paths after the Blender double dash. The gallery scripts write same-named outputs. Use a fresh directory for each run.

The remaining hardware check is a light-to-heavy pen stroke, a tilted stroke in both directions and a Shift smoothing stroke at normal and high UI scale. Compare pressure and tilt with a mouse control and check that lifting the pen ends the stroke cleanly.
