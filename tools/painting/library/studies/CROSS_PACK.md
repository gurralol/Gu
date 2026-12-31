# Cross-pack comparisons

`launch_compare.py` compares the actual normalized 256 px catalog images
and graph signatures from `launch_sheets.py`. The current 970 local
candidates produced 22 comparisons in seven groups. No payload or thumbnail
was byte-identical. These are engineering review notes. Independent artistic
and source clearance are still outstanding for every candidate.

| Group | Reason for retaining separate candidates |
| --- | --- |
| Character Crease Softening and Industrial Edge Deburr | Both show the same smooth input. The first uses red-channel contours, fractal masking and a five-pixel blur. The second uses green-channel contours, directional grain, a different levels profile and a narrower blur. Test an image with isolated red creases and green steps. |
| Faded Safety Paint and Windblown Snow | A shared drilled test piece dominates the silhouette. The first exposes metal through dust and yellow paint. The second builds a snow cap and recessed glaze over shale with raised powder. |
| Oak and Terracotta | The same sphere and swatch layout contains longitudinal fibers in one and granular clay in the other. |
| Pine, Limestone, Concrete and Porcelain | Pale spheres share neutral lighting. Inspect the adjacent swatches for cut timber rings, limestone sediment, aggregate and the smooth glazed surface. |
| Core brushes 016–020 | Five inherited mixer brushes share an orange transfer guide. Compare actual swept-paint behavior in the Core pressure sheets for both editors, including textured smudge, soft blending and dry scumbling. Retain the existing source audit requirement. |
| Core filters 001–003 and 005–006 | The left half is deliberately identical. The right half tests distinct levels, remapping, edge response, grain and directional processing. |
| Core Reptile Scales and Hex Scales | Neighboring repeats have similar spacing. The rounded overlapping reptile motif and polygon grid use separate native pattern operations. Both require source review. |

The full comparison list and distances are in `Stage5/CrossPack.json`.
Inspect the individual cells using `Stage5/Sheets/<pack>.json` and the
full-size contact sheets. The Core pressure replays and earlier multi-seed
comparisons are in `Stage3/CoreReview`. Reassess on a change to any input,
including the preview rig.
