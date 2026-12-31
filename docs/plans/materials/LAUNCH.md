# Local material collection

Select a mesh. In **Material Properties → Material Library** open settings
and use **Install Material Pack** for one archive or **Queue Offline Packs**
for several. Each pack works independently. The [library guide](LIBRARY.md)
covers browsing, trying assets and restoring a damaged installation.

The local build stores these files under `~/Documents/ChatGPT/Gu/Materials`.
Keep the archive if you need to use **Repair** later.

| Pack | Local ZIP | Items | What to try |
| --- | --- | ---: | --- |
| Core | `Stage4/Core.zip` | 120 | Weathered steel, layered brick or woven cloth |
| Industrial | `Stage5/Packs/industrial.zip` | 237 | A brushed panel with a pressure dial and chipped enamel housing |
| Nature | `Stage5/Packs/nature.zip` | 213 | Moss buildup and dark streaks on damp slate |
| Character | `Stage5/Packs/character.zip` | 209 | Dragon scales, woven canvas and stitched leather |
| Stylized | `Stage5/Packs/stylized.zip` | 191 | An iridescent flask, paper texture or a gilded border |

## Explore the examples

Each theme has a self-contained `.blend` in `Stage5/Examples`. Open the
version named after the pack. The matching Eevee and Cycles images show the
original look. You can experiment without installing the packs first.

- **Industrial** — Select Compressor. In Layers hide the primer, oxidation
  and exposed steel to see the clean cabinet beside the inspection lamp.
- **Nature** — Compare the left, center and right sandstone blocks at one,
  three and eight repeats. Toggle Growth on Garden wall or Water on Runoff.
- **Character** — Scrub from frame 1 to 24 and back to 48. Inspect the two
  stitched Side pouch tiles, 1001 and 1003, and the satchel seams.
- **Stylized** — Select Night elixir. Toggle Flare and Edge to control the
  painted highlights. Compare the three flask renders in `Stage5/Probes` to
  distinguish those layers from reflections caused by the scene lighting.

Browse all native thumbnails under `Stage5/Sheets`. The `-index.png` files
are compact. Open the full-size sheets to inspect narrow profiles and fine
brush tips. Each JSON index gives the row and column of every item.

## Candidate status

This is a local working collection. None of the 970 items is cleared for
redistribution. `Stage5/ReleaseCandidate/Inventory.md` lists the shortfalls.
The frozen manifest, per-source acknowledgments, evidence register, notes,
size tables and build instructions are in `Stage5/ReleaseCandidate/Freeze`.
See the [build recipe](../../../tools/painting/library/studies/REBUILD.md)
for verification commands and clean rebuilds. Keep the prior archives for
existing projects and repeat review for any changed source or dependency.
