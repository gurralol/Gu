# Weathered Painted Steel

Start with the **Enclosure** on the box or the **Crown** on the helmet. Only the
active material slot changes. The lid, vents, fasteners, visor and trim keep
their own finishes. Use Material Preview or Rendered shading to see the result.

## Make the first material

1. Select the mesh and the slot to paint. Use an editable object with a UV map
   in tile 1001. Overlapping faces share paint. The recipe currently uses one tile.
2. Open **Material Properties → Material Painting → Material Paint Workspace**.
   On a plain material, set **Resolution** to 1024 or 2048. Leave **UDIM Tiles**
   at one. Expand **Material Library** above the Paint panel and select **All**.
   Choose **Apply Weathered Painted Steel** to assign a new local material and
   bake curvature, cavities and ambient occlusion. On a painted material,
   **Insert Weathered Painted Steel** adds the group on a copy at its current
   resolution. If a library supplies the preset, search for **Weathered Painted
   Steel**, select the asset and choose **Use Paint Asset**.
3. Select a row in the steel group. Under **Steel Settings**, adjust
   **Paint Color**, **Edge Wear**, **Dirt**, **Scale** and **Seed**. Wear
   reveals the underlying steel. Dirt darkens recesses. Higher Scale produces
   finer breakup. Change Seed to move it around.
   The folder toggles the group. Each row has its own visibility and opacity.
4. Switch to **Texture Paint** and open **Layers** in the tool header, just
   before **Patterns**. Select **Scratches** if it is no longer active.
   Check **Canvas → Scratches** and **Painting → Layer Coverage** before dragging
   a Draw brush. If another image is active, use the brush icon beside Canvas.
   The stroke reveals shiny metal and cuts into the height. **Scratch edges**
   adds roughness around the mark using its coverage. Hold **Ctrl** and drag
   with the Draw brush to erase alpha. Use **Ctrl Z** to undo the last stroke.
5. For a wider rough edge, select **Scratch edges → Mask → Edge Width**.
   The source is **Scratches · Coverage**. Removing a referenced layer offers
   **Freeze** to keep a packed snapshot, **Relink** to choose another lower
   source, or Cancel. Leave Scratches below Scratch edges for a live result.
6. If geometry changes, **Rebake Material Maps** refreshes the generated masks.
   Keep the same active UV map. Rebaking preserves the paint in its original
   pixel positions, so moving UV islands can move the mark across the model.

## Reuse the finish

Select a steel layer and use **Steel Settings → Save Steel Recipe**.
Choose a parent directory. Each save creates a new local pack. In Texture
Paint, open **Layers** and use the folder beside **Material Assets** to
**Add Material Library**. Select the new pack directory containing `pack.json`.

On the second object, open Material Paint and set **Resolution**. To keep
the current shader, choose **Start Painting**, open **Material Assets** and
select the steel thumbnail. The recipe inserts its group above the selected
layer. To replace a plain material instead, expand **Material Library**,
select the registered recipe and choose **Use Paint Asset** before creating a
layer. Check the object and material names before confirming **Replace**.

The saved recipe carries the five group settings. Each new destination gets
its own geometry maps and an empty Scratches layer. Keep a working `.blend`
for hand-painted marks, extra layers and per-effect changes. The local pack
is only needed to apply the recipe again.

## Check the delivery

1. In **Material Painting → Output → Export**, select **Base Color + ORM**.
   Choose **Linear EXR** for 32-bit floating-point output or **16-bit PNG**.
   Set **Normal Format** and **Normal Strength** for the destination.
2. Choose **Preview Export → Material**. Inspect **Base Color**, **Roughness**,
   **Metallic** or **Height** from **Inspect Export**. The preview is a static
   snapshot. Choose **Return to Live Material** before changing a setting or
   painting. Preview again after editing.
3. Click **Export Paint Maps**, pick a parent directory and confirm. One action
   writes all four maps to a new subdirectory. Existing files are left intact.
   A stale map warning means the geometry needs a rebake. A shader output
   warning means the original Material Output must target **All** for preview.
4. Return to the live material and save the project. To check portability,
   reopen with a fresh profile in offline mode. Inspect the active UV, the
   scratch and the four channels. The material and its maps stay editable
   without registering the library.

| File stem | EXR | PNG |
| --- | --- | --- |
| `color` | Scene-linear, premultiplied RGBA | sRGB, straight alpha |
| `orm` | R occlusion, G roughness, B metallic | Same packing, linear data |
| `height` | Signed height | Linear data, zero at 0.5. Decode with `2 × value − 1` |
| `normal` | Tangent normal encoded in [0, 1] | Same encoding. OpenGL uses +Y, DirectX uses −Y |

The shaded proof uses the exported paint contribution with height as bump at
distance 0.02. It has no separate AO or tangent-normal inspector. Normal Strength
and the green-channel sign affect the normal file. Use the normal **or** a
bump from height to avoid applying the same relief twice. PNG clamps values
outside its range. Choose EXR to retain linear values beyond that range.

## Interaction notes

Click counts start in the Material Paint workspace with the mesh selected,
the Material Paint panel open and the file picker at the desired directory. They count
menu and dialog choices, excluding scrolls, strokes and text entry.

| Task | Clicks |
| --- | ---: |
| Apply the built-in steel finish from Material Library at the displayed resolution | 2 |
| Save the recipe to a visible folder | 2 |
| Register a visible local pack directory with the folder icon | 2 |
| Insert a registered steel recipe above an existing layer | 2 |
| Replace a plain material with a listed recipe, including selection and confirmation | 4 |
| Expand Output and Export from the live stack | 2 |
| Preview a channel with Export open | 2 |
| Export all four maps with the destination visible | 2 |
| Return from the snapshot to the live stack | 1 |

On narrow windows, pan the tool header horizontally to find Layers. The
Material Painting panel provides a second route to steel settings and export.
Use Material Preview for this task. Solid shading can show the brush canvas
without the shaded material.

### Observed waits

Times are seconds per operation on a Ryzen 9 3900X running Blender 5.3.1
build `629a77eb5e2b` with checkout scripts and four Blender threads. Each row
reports the median of three measured trials following a warm-up. Trials use
a newly loaded fixture and fixed seeds. The timings exclude rendering, file
picker navigation, window redraw and input latency. Other work was running
on the same machine during some trials.

| Fixture | Apply | Preview | EXR | PNG | Save | Open |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Box 1K | 0.863 | 0.321 | 0.321 | 0.789 | 0.163 | 0.050 |
| Box 2K | 3.698 | 1.630 | 1.699 | 2.891 | 0.808 | 0.318 |
| Helmet 1K | 1.907 | 0.321 | 0.317 | 0.806 | 0.173 | 0.055 |
| Helmet 2K | 5.814 | 1.744 | 1.763 | 3.105 | 0.933 | 0.373 |

The main pause was applying steel to the 2K helmet. Previewing a single channel
also computes all four. Export evaluates again even if a preview is visible.
These operations run synchronously. There is no progress indicator or cancel
control during evaluation. Use 1K for a quick test. Choose the intended size
before starting production paint because this workflow has no resize control.

## Verification

The small `bl_material_paint_steel_delivery` test uses a 64 px cube, DirectX
normals and temporary files. For the offline retained cases use an installed
build with Cycles, the Stage 1 scenes and two independent Blender processes per
fixture. Run from the checkout. The following commands create a fresh review
directory and print its location.

```sh
set -e
blender=../build_gu/bin/blender
tests=tests/python/sculpt_paint/materials
review=$(mktemp -d)
echo "$review"
run_material_delivery_blender() {
  BLENDER_USER_RESOURCES="$(mktemp -d)" "$blender" -b --offline-mode --factory-startup \
    --disable-autoexec -t 4 -noaudio --python-exit-code 1 -P "$@"
}
run_material_delivery_blender "$tests/scenes.py" -- "$review/scenes"
for model in box helmet
do
  for size in 1024 2048
  do
    dest="$review/$model-$size"
    source="$review/scenes/$model.blend"
    run_material_delivery_blender "$tests/steel_delivery.py" -- --save "$dest" --source "$source" --size "$size"
    run_material_delivery_blender "$tests/steel_delivery.py" -- --verify "$dest"
    run_material_delivery_blender "$tests/steel_delivery.py" -- --timings "$dest-timings.json" \
      --source "$source" --size "$size"
  done
done
```

The test puts a repeatable UV-space scratch on the orange enclosure and the
teal crown. It checks metal exposure, the roughness rim, signed relief and
packed scratch coverage. Before saving and again after reopening it compares
every map texel to the preview, packing AO into red and deriving normals from
height differences independently. Tolerances are 1e-5 for linear EXR and
alpha, 1° for encoded normals and one code for 16-bit PNG.

The first process renders `preview.png` before saving `steel.blend`. The
second builds an independent Principled material from color, the green and
blue channels of ORM, and height EXRs. It renders `reimport.png` with the same
camera, studio lights, Cycles CPU, 24 samples, denoising and seed 7834.
The two images matched within one 8-bit display code at every pixel on all
four cases. These comparisons cover the export snapshot and reimport into
Blender. Other renderers, external engines and tablets were outside this test.
