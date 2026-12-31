# Local Material Paint core

In Texture Paint, open **Layers** and use the folder beside **Material Assets**.
Choose `~/Documents/ChatGPT/BlendPhys/Materials/Stage3/Core` (the folder
containing `pack.json`). Open **Material Assets** and select a thumbnail.
The browser button beside it opens the larger catalog. The first verification
reads every pack file and inspects the data in a separate offline process.

Apply procedural presets through the Material Paint shelf. The ordinary Asset
Browser knows how to assign a Blender Material, but that direct assignment
skips layer insertion, target-specific bakes and the filter or generator actions.
A smart preset's Material entry there is a swatch.

| Local items | What the shelf does |
| --- | --- |
| 12 base materials | Inserts fixed 512 px UV color, roughness and height maps plus a metallic value. Inserting into a larger stack resamples these sources. |
| 6 smart materials | Creates editable layers, with maps bound to the active mesh. |
| 6 generators and 6 masks | Targets the selected visible layer. Reveal its group and unlock at least one channel. |
| 16 patterns | Adds a live pattern layer. The first twelve use object space and the final four use UVs. |
| 6 filters | Captures filtered color in a separate layer. Adjust opacity there. Reapply after editing lower layers to refresh the snapshot. |
| 20 brushes | Activates the existing stylized presets with packed tips. |
| 24 stamps, 8 decals and 8 grunges | Select a Draw brush. Drag out a stamp or color cutout from its center. Selecting grunge restores the brush stroke method with a repeating mask. |
| 2 environments | Previews high dynamic range lighting in the viewport. |

The local collection contains 114 working items. The six remaining graph-based
materials depend on Stage 4. None of the candidates has distribution approval.
The staged directory occupies 128,717,514 file bytes, including previews and
manifests. Of that, 67,389,563 bytes are native Blender payloads.

## Rebuild and review

Run from the checkout with this branch's installed Blender and stylized brush
library. Change the build path if needed. Use a fresh directory for each run.

```bash
candidate=$(mktemp -d)
blender=(../build_gu/bin/blender -b --factory-startup --disable-autoexec --offline-mode -t 4 -noaudio --python-exit-code 1)
"${blender[@]}" -P tools/painting/library/core.py -- "$candidate/Assembly"
"${blender[@]}" -P tools/painting/library/core_review.py -- "$candidate/Assembly" "$candidate/Review"
"${blender[@]}" -P tests/python/sculpt_paint/materials/core_brush_replay.py -- "$candidate/Assembly" "$candidate/Review/brush-replay.json"
"${blender[@]}" -P tools/painting/library/core_stage.py -- "$candidate/Assembly" "$candidate/Review" "$candidate/Core"
```

The staging tool rechecks the exact index against both reports. Regenerate the
affected assets and rerun both checks whenever a shared dependency changes.
The pack has no online requirement. Source code and the ledger live in the
checkout. Review images and native assets stay outside it.

`Stage3/CoreReview` includes the eleven contact sheets in ID order, top left
first. Brush previews diagram the tip and pressure response. See
`brush-replay-2D.png` and `brush-replay-3D.png` for actual editor strokes
with synthetic pressure on a striped substrate. Decal and stamp rotation and
backface tests use an analytic sphere projector. Three similarity groups need
artist review, covering five mixers with related tips, five filters applied
to the same chart, and the Reptile Scales and Hex Scales patterns.
The duplicate detector rejected no pairs. These checks cover local use.
The full certification and review gates remain in the library plan.
