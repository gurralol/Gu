# Material Library offline collection

## Install or open

Use the local Stage 4 build. In Texture Paint, open **Layers**. Click the
magnifying glass beside **Material Assets** to open **Material Library**,
then the gear button for **Library Storage**. Choose the
install folder and **Install Material Pack**. Select
`~/Documents/ChatGPT/Gu/Materials/Stage4/Core.zip`.
Return to the library and choose **Installed**. The first verification checks
all files and opens the assets in a separate offline process.

For direct use without installing a copy, select the folder button in Material
Library and choose `~/Documents/ChatGPT/Gu/Materials/Stage4/Core`.
That registration appears under **Local**. Register just one copy to avoid
duplicate search results. The [earlier core](CORE.md) is a subset of this one.

Under **Procedural Materials**, choose an asset and **Open in Designer** to
edit the graph. Use the Material Paint shelf to apply it to a mesh. Each asset
supplies color, metallic, roughness, height, normal and ambient occlusion.
A local copy retains its source and controls after the library is removed.

| Editable graph | Example adjustments | Preset |
| --- | --- | --- |
| Chipped Brick | Mortar gap, chip depth and firing variation | Narrow Mortar |
| Woven Twill | Thread width, twill run and warp contrast | Fine Twill |
| Growth-Ring Wood | Elongation, knot seed and latewood contrast | Tight Grain |
| Hammered Metal | Strike count, irregularity, pitting and polish | Planished |
| Layered Reptile Scales | Overlap, rotation and pore frequency | Armor |
| Cracked Clay | Fracture seed, seam width and sandy grain | Parched Earth |

To uninstall, open **Library Storage → Active Libraries → Remove Pack**.
This removes the installed revision from the browser and shelf. It retains
the files on disk for existing projects and leaves favorites intact. Use
**Preferences → File Paths → Asset Libraries** to unregister a direct folder.
Clear the preview cache separately if desired.

## Local verification

The ZIP contains 120 unique IDs across twelve catalogs. The item counts and
IDs match the offline rows of [the ledger](../../../tools/painting/library/ledger.csv).

| Category | Items | Category | Items |
| --- | ---: | --- | ---: |
| Fixed PBR materials | 12 | Editable procedural materials | 6 |
| Smart materials | 6 | Smart masks | 6 |
| Generators | 6 | Brushes | 20 |
| Stamps | 24 | Grunge textures | 8 |
| Decals | 8 | Filters | 6 |
| Patterns | 16 | Lighting environments | 2 |

The pack contains 84 original assets and 36 existing assets. Licensed
third-party and community counts are both zero. This is a local development
collection. Distribution approvals remain zero.

| Core revision 2 | Bytes |
| --- | ---: |
| ZIP | 136,690,939 |
| Installed file contents, including previews and catalogs | 138,107,487 |
| Native Blender files within that total | 68,662,076 |

The installed count excludes filesystem allocation, the installation record,
optional caches and retained revisions. Most native files and PNGs are already
compressed. During installation allow space for temporary extraction and the
installed copy.

Release Blender 5.3.1 with checkout scripts passed two factory sessions with
online access disabled and separate user configurations. The first installed
the ZIP, resolved all twelve catalogs, activated every item and saved a project.
The check used 96-pixel paint layers on a cube, the selected Draw brush for
stamps and a temporary lighting preview for each environment. It rejected a
stale removal, unregistered the current revision and confirmed that other
libraries were unchanged. After the temporary installation directory disappeared,
the second process reopened the project. All six embedded graphs evaluated
offline and changing to each supplied preset changed the output.

See `Stage4/OfflineReview/report.json` for the index checksum and each tested ID.
`Stage4/OfflineReview/Tiles.png` shows the six regenerated tiles in table order.
These checks cover first use. The [Stage 3 guide](CORE.md) records the separate
brush stroke and preview review.

## Rebuild and certify

Run in Bash from the checkout with this branch's installed build. Start with
a validated 114-item core built using the [Stage 3 instructions](CORE.md).
The commands create fresh output and evidence directories.

```bash
work=$(mktemp -d)
blender=(../build_gu/bin/blender -b --factory-startup --offline-mode --disable-autoexec -t 4 -noaudio --python-exit-code 1)
base=~/Documents/ChatGPT/Gu/Materials/Stage3/Core
"${blender[@]}" -P tools/painting/library/offline.py -- "$base" "$work/Core"
"${blender[@]}" -P tools/painting/library/certify.py -- "$work/Core.zip" "$work/Review"
```

A successful run ends with `PASS offline core`. Use the [author kit](AUTHOR_KIT.md)
to create a separate local revision with editable defaults and metadata.
