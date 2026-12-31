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

## Search and voluntary feedback

Type the beginning of each word in any order. For example, **dark rain**
finds Rain-Darkened Slate. **Dust** matches Dusty Stone and excludes items
that matched only because they were in the Industrial pack.

`search_review.py` ran 24 scripted searches against the same 970 IDs before
and after the change. Eight previously returned nothing. Five still do.
The other 19 searches outside these five changed rows gave the same results.

| Search | Before | After |
| --- | ---: | --- |
| Brush · freckles | 0 | Freckle Spray |
| Mask · edge wear | 0 | Convex Wear |
| Pattern · plaid | 0 | Tartan |
| dust | 245 | 10 dust-related entries |
| rain | 12 | 5 rain-related entries |

The remaining empty searches cover rusty steel and dried mud in Smart,
wear and moss in Generator, and anodized aluminium in All. See
`Stage5/SearchReview.json` and `Stage5/SearchReviewPrefix.json` for the
original and revised terms, filters and top results. Both use identical
pack checksums.

For L9.1, volunteers can share a task they tried, their search words and
filter, what they expected and whether a result worked. If they got stuck,
what did they use instead? For a repeated task like weathering a prop, which
would save more work, a ready material, a brush or a reusable generator?
No personal details or project files are needed. These probes cannot establish
artist preferences. Keep category targets unchanged until that feedback is
reviewed and the decision recorded.
