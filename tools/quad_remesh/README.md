# Quad Remesh

## Use the modifier

1. In Object Mode, select the sculpt and choose **Add Modifier → Generate → Quad Remesh**.
   Place it after the modifiers that define the surface you want to capture.
   For Multires, set **Levels Viewport** to the level you want to remesh.
2. Set **Target Quads** and **Quality**. Try **1** for a quick first pass or
   leave **4** for the most extensive search. Turn on **Strict Limit** if you
   need a hard upper bound. Click **Update**. The first update replaces the
   input in the viewport with the saved quads. It leaves the original mesh
   on the same object.
3. Use **Edit Guides & Density** to paint on the input. Press **G** for guides
   or **D** for density. You can also choose these tools in the lower-left panel.
   The editor reuses the saved preview if the input and settings still match.
   With **Face Sets** enabled, it refreshes the preview to pick up border changes.
   Change **Quality** in the panel and press **R** to retry. **Enter** accepts the
   displayed mesh and its settings at any quality without another solve.
   **Esc** cancels a solve. Press it while idle to leave without saving.
4. Toggle the modifier to compare with the source. In Sculpt Mode the modifier
   steps aside automatically so you can edit the original sculpt. Return to
   Object Mode and click **Update** when you want to refresh the quads.

The saved result is a fixed mesh in object space. Settings, upstream edits,
timeline changes and reopening the file never start a solve. The viewport and
render use the same saved quads. Put animated deformation or subdivision
**below** Quad Remesh if you want it to affect the saved mesh. Turn off those
modifiers while painting if they move the surface away from your brush.

The modifier saves strokes, density and the last successful result in the
`.blend` file. A failed or cancelled solve keeps them intact. After a change
to the input positions, check and redraw the guides. A new triangulation also
invalidates vertex density. The next successful update replaces incompatible
controls. Undo restores the previous settings and result.

**Apply** replaces a regular mesh with the saved geometry. Remove or disable
any upstream effects already baked into it to avoid applying them twice.
Meshes with Sculpt Layers, Multires data or shape keys are protected against
Apply. Use **Quad Copy** if you want a separate, editable object.

## Choose a quality level

| Quality | Solver behavior |
| --- | --- |
| 1 | Uses the first layout and searches up to 5,000 states per piece to close edge loops. |
| 2 | Increases the loop search to 50,000 states per piece. |
| 3 | Uses the first layout with the usual loop search budget. |
| 4 | Keeps the original quality settings, including alternative layouts where available. |

These are search budgets. All levels use your full input, target count,
paint, guides and mesh checks. Neighboring settings may produce identical
geometry if the solver finishes early. Speed depends on the shape. A strict
count or a failed geometry check can still require another pass. Existing
limits for symmetry and Face Sets apply at all levels.

## Make a separate copy

Quad Copy makes a separate quad mesh from your sculpt. The original stays active
and keeps its Sculpt Layers, masks and Multires levels. The copy contains geometry
only, in the same position as the original. Hide the sculpt in the Outliner to
inspect the copy on its own.

1. In Sculpt Mode, finish the current stroke and turn off Dyntopo. Set the layer
   mix and Multires sculpt level you want to capture. Hidden faces are included.
2. Open **Remesh → Quad Copy**. The first preview starts automatically. Orbit and
   zoom to inspect the result. Press **Tab** to toggle the wireframe and check
   the actual quad count in the lower-left panel.
3. Adjust the settings or draw on the sculpt, then press **R** to retry from the
   same snapshot. An **Outdated** preview stays visible for comparison. You can
   keep a copy only after a successful retry with the current settings.
4. Press **Enter** or click **Keep Copy** to create the object. **Esc** cancels a
   running solve. When idle, **Esc** discards the preview and temporary strokes.

## Shape the topology

| Control | How to use it |
| --- | --- |
| Target Quads | Drag or type the whole-mesh budget. The count includes the mirrored half and all separate pieces. |
| Strict Limit | Press **A** to switch. Adaptive allows a count above or below the target. Strict retries at lower counts and rejects results over budget. |
| Adaptivity | Raise this to concentrate quads on bends. Lower it for more even spacing. |
| Symmetry | Quad Copy starts with sculpt symmetry when exactly one axis is enabled. Press **X**, **Y** or **Z** to reflect the positive local side. Press the same key again to disable mirroring. |
| Face Sets | Press **F** to encourage edges along existing Face Set borders. |
| Guide | Press **G** and drag along a fold, such as an eyelid. **Ctrl**-drag erases a guide. **Backspace** removes the last one. |
| Density | Press **D** and paint orange for more quads or **Ctrl**-drag for fewer in blue. **Shift**-drag restores neutral density. |

Use **[** and **]** to adjust guide strength or brush radius in the active tool.
**Shift+Backspace** clears that tool’s strokes. Choose **Inspect** to stop drawing.

At zero strength the solver ignores guides. Intermediate strengths move an existing
row of edges toward the stroke within a limited distance. At 100% the solver can
change the layout to follow the curve. Even at full strength, a continuous loop
isn't guaranteed. Check tight folds from several angles before keeping a copy.

## Limits worth checking

- The mirror plane passes through the object origin. A source differing by
  more than 2% of its size across that plane can be rejected. Turn off Mirror
  to keep deliberate asymmetry. Only one mirror axis can be active.
- Finish the current stroke first. Dyntopo, zero-area triangles, disconnected
  face fans and inconsistent winding need attention before solving. Hidden
  **faces** stay in the mesh. Hidden **layers** contribute no displacement.
- The new geometry has no transferred layer stack, UVs, colors or rig weights.
  Keep the original as the detail source. Check lips, fingers, eye sockets
  and every intended opening before using the mesh for animation.
- On inputs of at least 100,000 triangles, symmetry or Face Sets use the
  solver's first layout to avoid long searches. All results go through the
  same geometry checks. If a layout fails, reduce constraints or try a
  different count. An unmarked sphere can be slower than a face because it
  offers few natural directions. Esc takes effect at solver checkpoints.

## Enable Quad Remesh and Quad Copy in the daily build

Builds without openclare can display saved modifier results. To enable updates
and Quad Copy in a portable Linux x86-64 build, run these commands from the checkout.
[prepare_sdk.py](prepare_sdk.py) verifies the archive’s SHA-256 and unpacks the
pinned openclare C library into the build directory. No system install is needed.

```bash
build="$HOME/Projects/build_blendphys"
archive="openclare-capi-0.44.0-linux-x64.tar.gz"
mkdir -p "$build"
curl -fL "https://github.com/marcgardent/openclare/releases/download/v0.44.0/$archive" \
  -o "$build/$archive" &&
sdk=$(python3 tools/quad_remesh/prepare_sdk.py "$build/$archive" "$build") &&
cmake -S . -B "$build" -G Ninja -DWITH_INSTALL_PORTABLE=ON -DOPENCLARE_ROOT="$sdk" &&
ninja -C "$build" -j 10 install
```

Launch `~/Projects/build_blendphys/bin/blender`. See [validation notes](VALIDATION.md)
for the comparison results and known limitations.
