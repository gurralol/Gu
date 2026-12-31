# Material library production and distribution

Companion to [Material Paint and Material Designer](MATERIALS_PLAN.md). Work on `gu`
with the same one-step, one-tested-commit rule. Each library section belongs to the
[same five review stages](MATERIALS_PLAN.md#five-review-stages) as its engineering work.
There are no separate library approval rounds. L0 can start immediately. Build a
small offline library alongside the first material. Scale content production only
after dependency collection, visual review and version upgrades work end to end.

## Usability while browsing and applying assets

Apply the [shared usability standard](MATERIALS_PLAN.md#usability-standard-for-every-ui-change)
from the first shelf prototype. Use [Painter's Assets window](https://experienceleague.adobe.com/en/docs/substance-3d-painter/using/interface/assets/assets)
as a workflow reference. Use Blender's Asset Browser for browsing and organization
and the contextual shelf for quick access while working. Keep names, previews and
application behavior consistent across both.

Test a real sequence. Filter for a material, preview it, cancel, then insert it
above the selected layer. Keep the search, scroll position and selection through
preview and cancel. Show the destination and whether a drop will insert, replace
or attach before release. Offer the same action through a menu. Try dropping a
mask on a locked layer and applying a recipe with a missing bake. Explain how to
proceed without silently changing the target. Verify that undo restores the prior
stack and paint target. Record the result with the relevant library step.

## Catalog targets

The columns are cumulative except for the four themed packs, which are additions.
The first 120 items are proposed for offline installation. The four packs together
add 850 items for a launch catalog of 970. The long-term target includes launch.
These are planning allocations, not current inventory or promises about Adobe's counts.

| Primary type | Offline | Industrial | Nature | Character | Stylized | Launch | Mature |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Base PBR materials | 12 | 24 | 28 | 20 | 16 | 100 | 1000 |
| Procedural materials | 6 | 12 | 12 | 10 | 10 | 50 | 500 |
| Smart materials | 6 | 14 | 10 | 10 | 10 | 50 | 500 |
| Smart masks | 6 | 10 | 8 | 8 | 8 | 40 | 200 |
| Generators | 6 | 6 | 6 | 6 | 6 | 30 | 150 |
| Brushes | 20 | 15 | 15 | 25 | 25 | 100 | 500 |
| Alphas and stamps | 24 | 65 | 55 | 60 | 46 | 250 | 2000 |
| Grunge textures | 8 | 28 | 28 | 16 | 20 | 100 | 1000 |
| Decals | 8 | 32 | 20 | 20 | 20 | 100 | 1000 |
| Filters and effects | 6 | 6 | 6 | 6 | 6 | 30 | 150 |
| Procedural patterns | 16 | 20 | 20 | 24 | 20 | 100 | 500 |
| HDRI environments | 2 | 5 | 5 | 4 | 4 | 20 | 100 |
| **Total** | **120** | **237** | **213** | **209** | **191** | **970** | **7600** |

**Counting policy.** One reviewed asset ID, one primary type, one count across all
packs. A base material is a fixed map set. A procedural material generates several
channels. A smart material combines layers that adapt to a target. A smart mask is
a reusable mask recipe. A generator produces a configurable signal. A pattern
is a reusable spatial motif. A filter transforms an existing input. Classify by
the artist's main use when an item could belong in several categories.

Do not count alternate resolutions, LODs, changed seeds, color swatches, thumbnails,
translations, versions, identical mirrors, graph internals, hidden dependencies or
external search results as extra assets. A stamp that is also a brush dependency
counts separately only when independently useful, intentionally published and
reviewed. Existing BlendPhys assets may count after passing the same checks.
Report original, existing, licensed external and community items separately.

## Proposed offline collection

This is an authoring brief. Confirm actual existing asset names and rights in L0.
Replace a failed candidate with a distinct reviewed asset in the same category.

| Type | Brief |
| --- | --- |
| 12 base materials | Steel, brass, aluminum, oak, pine, limestone, concrete, terracotta, porcelain, leather, cotton canvas, rubber |
| 6 procedural | Chipped brick, woven twill, growth-ring wood, hammered metal, reptile scales, cracked clay |
| 6 smart | Weathered Painted Steel, Tarnished Brass, Worn Satchel Leather, Dusty Stone, Glazed Pottery, Hand-Painted Wood |
| 6 masks | Convex wear, cavity dirt, upward dust, patchy oxidation, thread abrasion, painted highlight |
| 6 generators | Edge band, recess depth, slope, elevation, curvature breakup, directional streaks |
| 20 brushes | Audit the current stylized library including Draw and mixer families. Provide neutral swatches, pressure traces and tool-specific demonstrations |
| 24 stamps | Four each of fasteners, surface damage, stitching, pores, foliage and geometric ornaments |
| 8 grunges | Fine dust, coarse dirt, dried drops, scratches, fibers, chipped edges, mottling, streaks |
| 8 decals | Plate, rivet strip, vent, seam patch, stitched repair, scar, leaf imprint, hand-painted ornament |
| 6 filters | Levels, gradient remap, edge accent, palette reduction, grain finish, directional brush finish |
| 16 patterns | Audit existing pores, fur, wrinkles, fish scales, reptile scales, hex scales, veins, cracks, cells, bark, rock, wood grain, weave, dots, stripes and checker |
| 2 environments | Neutral soft studio and overcast exterior, with aligned lighting direction and documented exposure |

**Minimal Stage 2 pack.** Start with steel, one grunge, edge band, convex wear, a Draw brush
and the steel recipe. These six count toward the offline collection. Use simple image
fixtures while awaiting full artwork. Test fixtures never count toward release totals.

## Asset data contract

Use existing Blender assets, catalogs, tags and previews wherever possible. Begin with
`scripts/startup/bl_operators/paint_library.py`, `scripts/startup/bl_operators/assets.py`,
`source/blender/asset_system/AS_{asset_library,asset_catalog,remote_library}.hh` and
`source/blender/editors/asset/`. Reuse the shelf, index, remote cache and import APIs
where they meet the requirements. Keep additional metadata in a versioned manifest.
Do not add a competing global asset database.

Proposed layout within an installed pack. Keep indexes and previews cheap to read.

```text
pack.json
blender_assets.cats.txt
assets/<id>/asset.blend
assets/<id>/manifest.json
assets/<id>/previews/{thumb,detail,example}.webp
assets/<id>/maps/<role>.<udim>.<extension>
licenses/<source-id>.txt
```

Allow consolidated library files for small assets if startup profiling favors them.
Keep the logical ID independent of the disk path. Binary files belong in approved
distribution storage. Keep recipes, manifests, tests and generation tools in source
control according to the checkout's existing content policy.

| Fields | Validation and use |
| --- | --- |
| schema version, immutable ID, asset version, primary type, title | Reject duplicate IDs in a release and unsupported schema majors. Localized text never identifies a dependency |
| author, origin, source URL or internal source record, acquisition date, license, credit, permitted uses, evidence path | Trace every published file, including previews and embedded inputs, to a reviewed source |
| catalog path, tags, synonyms, style, physical dimensions, unit, tiling axes | Normalize units and controlled vocabulary. Allow multiple search facets and one primary catalog |
| minimum application version, required features, datablock type and name | Report incompatibility before download or append. Use a static fallback only when the user chooses it |
| inputs, output roles, ranges, defaults, required mesh maps, optional inputs, mapping | Validate socket identifiers, units, missing maps and fallback behavior |
| files, relative paths, byte counts, checksums, resolution, tile IDs, color spaces, normal convention, alpha mode | Reject missing files, collisions, inconsistent map dimensions and invalid encodings |
| dependencies with ID, exact version and digest | Resolve a complete acyclic closure. Pin exact versions in saved instances. Never silently replace a dependency |
| preview camera, lighting rig, render settings, sample seed, preview digests | Rebuild thumbnails consistently. Label hand-authored example renders separately |
| review status, reviewer, evidence, validation tool version, release pack | Publish only approved revisions. Invalidate review on content or dependency changes |

## Stage 1 · Baseline and library inventory

### L0. Inventory and production controls

- [x] **L0.1** Enumerate existing installed brushes, pattern kinds, UV motifs, material and style presets, examples and portable assets using a clean Blender profile. Record paths, hashes, capabilities, provenance and missing dependencies. Compare to the existing twenty-brush regression test.
- [x] **L0.2** Create a production ledger with one row per intended asset. Track brief, type, pack, owner, status, blockers, source, estimates, actual authoring and review time, file sizes and revision. Generate remaining counts from approved IDs.
- [x] **L0.3** Establish naming and tags. Use artist-facing nouns, controlled material families and synonyms such as metal/steel and cloth/fabric. Test search with alternate spellings and non-ASCII names.
- [x] **L0.4** Define status transitions from proposed through sourced, authored, validated, visually reviewed and released. Add rejected, needs revision and retired states. Require reasons and keep prior version records.
- [x] **L0.5** Build a source register for original work, existing assets, third-party maps and community submissions. Record rights separately for local use, modification, redistribution and previews. Quarantine uncertain items from release builds.

## Stage 2 · First editable material

### L1. Local format and validation

- [x] **L1.1** Define pack and item schemas using the table above. Add fixtures for one valid item, missing dependencies, duplicate IDs, incompatible versions, malformed metadata and a cycle. Validate without opening Blender where possible.
- [x] **L1.2** Export existing marked materials and brushes to an isolated local library. Preserve tags and catalogs. Reopen using a second profile with the original directory unavailable.
- [x] **L1.3** Extend dependency collection to masks, pattern images, channel bakes, linked graphs, stroke tips, fonts where applicable and nested groups. Separate reusable dependencies from mesh-specific bindings. Detect absolute author paths.
- [x] **L1.4** Implement a deterministic pack builder. Sort the index, normalize paths, hash final payloads and produce an inventory and size report. Compare semantic content across two builds even if Blender file metadata changes.
- [x] **L1.4a** Reject linked or unexpected staging files before writing the catalog, and report oversized numbers and deeply nested metadata as validation errors.
- [x] **L1.5** Add safe local import. Stage under a fresh directory, enforce byte and file limits, disallow escaping paths, links and duplicate case-folded names. Never run pack scripts, drivers or arbitrary install hooks. Reject unsupported executable dependencies.
- [x] **L1.6** Add an atomic install, remove and repair transaction with dependency checks. Simulate an interrupted write and a read-only destination. Preserve the previous working revision and user-created files.

### L2. Pilot shelf and proof of reuse

- [x] **L2.1** Register the local catalog with Blender's Asset Browser and show a contextual shelf in Paint. Reuse existing brush activation. Filter unsupported item types without hiding them from the full browser.
- [x] **L2.2** Implement drop targets. A material offers replace or insert, a smart group inserts above the selection, a mask attaches to the target, an alpha equips the brush and an environment affects preview only. One undo restores the old state.
- [x] **L2.3** Assemble the six-item Stage 2 pack alongside Materials 3. Capture a neutral sphere, beveled box and helmet. Verify a recipe from one object adapts to the second and survives deletion of the source library.
- [x] **L2.4** Measure time and bytes per pilot item including cleanup, dependency repair, previews and review. Use actuals to forecast the next pack. Record missing tools before commissioning more source material.

## Stage 3 · Everyday painting and baking

### L3. Content preparation and quality control

- [x] **L3.1** Create reproducible preview scenes. Use sphere and plane for surfaces, a hard-edge prop for wear, curved cloth for textile, linear and pressure-varying strokes for brushes, grayscale views for masks and chrome plus gray spheres for lighting.
- [x] **L3.2** Generate 256 px shelf thumbnails, 1024 px detail images and an optional usage example. Standardize exposure, framing, transform, background and scale references. Render transparent and dark items against suitable contrast. Test at actual shelf size.
- [x] **L3.3** Build a map importer that recognizes common role suffixes and packed channels. Request confirmation for ambiguous roles. Preserve originals. Convert color through the selected color configuration once, interpret data linearly and normalize normal orientation.
- [x] **L3.4** Check dimensions, empty channels, nonfinite values, invalid alpha, flat normals, missing UDIM tiles and accidental clipping. Flag unusual roughness or metallic distributions for visual review. Allow documented artistic exceptions.
- [x] **L3.5** Compare repeated edge strips with interior gradients and inspect a 3 × 3 tiling render under grazing light. Test small, real-world and exaggerated scale. Classify deliberately nonrepeating decals correctly.
- [x] **L3.6** Detect exact duplicate payloads and generate perceptual similarity groups for human review. Compare graph structure and multiple rendered seeds. Reject recolors or trivial parameter changes counted as separate assets.
- [x] **L3.7a** Exercise native insert, attach, texture and filter actions before checking authored assets.
- [x] **L3.7** Run the per-type tests below. Record review images, failures, fixes and final version. Revalidate dependents when a shared graph or image changes.
- [x] **L3.8** Assemble the 120-item collection using working native asset types. Where full graph support depends on Stage 4, use a clearly labeled interim preview or defer that asset. Do not count placeholders. Certify the full offline target at L5.5.
- [x] **L3.8a** Preserve Draw brush behavior across stamp, decal and grunge switches.

### L4. Browser and installation experience

- [x] **L4.1** Add All, Installed, Local, Favorites, Recent and Updates views. Filter by type, family, style, mapping, resolution, source, license and availability. Keep favorites stable on rename or upgrade.
- [x] **L4.2** Show detail preview, physical size, maps, supported uses, editable inputs, required bakes, package size, installed size and provenance. Add one-click preview on the current object with explicit apply or cancel.
- [x] **L4.3** Add lazy thumbnail loading, incremental indexing and cancellable search. Benchmark 120, 970, 7600 and 25000 synthetic entries. Target warm search under 100 ms on the reference machine. Report cold time and memory separately.
- [x] **L4.4** Support local folders, removable media and offline pack archives. Show missing libraries without deleting catalog records. Offer relink and repair. Exercise case-sensitive paths, Unicode, spaces and unavailable drives.
- [x] **L4.5** Add a storage panel for library location, download queue, shared dependencies, used space and removable cached files. Never delete installed originals or project data to satisfy a cache budget.

## Stage 4 · Procedural authoring

### L5. Graph and community authoring

- [x] **L5.1** Add publish actions for graph, material group, mask, brush, stamp, filter, environment and export template. Require type-specific fields and provide a validation report before writing.
- [x] **L5.1a** Preserve the template use when publishing a mask or brush alpha graph and when applying it from the Material Library.
- [x] **L5.2** Implement portable input roles and graph defaults. Bundle a preview asset for missing external geometry. Validate graph instances with default, minimum, maximum and randomized valid controls on a clean profile.
- [x] **L5.3** Offer independent local copies by default and explicit version tracking. Update on a copy, show changed inputs and unresolved overrides, preview and allow rollback. Old projects retain pinned dependencies.
- [x] **L5.4** Provide an author kit with example pack, submission checklist, metadata editor, preview rig, offline validator and migration guide. Test a pack built from the guide by a second author.
- [x] **L5.5** Certify the offline 120. Verify exact category counts, startup without network, catalog paths, first use, clean uninstall and offline reopen. Publish compressed and installed sizes. If too large, reduce source resolution or change the proposed split explicitly.

## Stage 5 · Production, release and expansion

### L6. Optional online libraries

- [x] **L6.1** Evaluate existing remote library metadata and caching against the manifest. Choose compatible hosted indexes first. Document any missing behavior before adding an adapter. Respect Blender's online access setting and fully offline operation.
- [x] **L6.2** Review [Poly Haven](https://polyhaven.com/about-contact) and [ambientCG](https://ambientcg.com/) separately as candidate sources. Verify current provider rules for API use, caching, previews, attribution and distribution before enabling access. Store dated evidence per source. A source may be eligible for local import only.
- [x] **L6.3** Implement one provider at a time behind an adapter for search, metadata, thumbnails and user-requested resolution downloads. Use saved permitted fixtures for tests. Respect rate limits, timeouts and retry delays. No background bulk mirroring.
- [x] **L6.4** Display download size and origin. Stage requested payloads, validate hashes and manifests, resume interrupted downloads when supported and handle low disk space. Reject unexpected file types or version changes during transfer.
- [x] **L6.5** Keep remote discovery, installed content and distributable packs distinct. If a provider is unavailable, preserve installed work, show cached metadata age and offer local file import. Never imply remote listings are bundled.
- [x] **L6.6** Test upgrades and revocations using a local fixture server. A retired item disappears from new discovery while saved local work is preserved. Document replacement and repair procedures. Publish only through a separately authorized release process.

### L7. Launch packs

For each pack, allocate the exact column above into five to ten item work orders.
Group similar source types together. Each work order gets its own numbered checkbox,
tested commit and evidence before closing the pack. Produce one representative item of
each relevant type before scaling. Avoid generating an entire family from an unreviewed
template. External assets must be cleared for the actual distribution method.

- [x] **L7.0a** Allocate the fixed surfaces, graphs, paint recipes, lighting and brush orders.
- [x] **L7.0b** Add reusable profile operations and typed pattern, generator and fixed surface shelf routes.
- [x] **L7.0c** Add authoring, repeatable validation and review tools for the launch work orders.
- [x] **L7.1a01** Industrial · review one prototype for each of the ten source types (10).
- [x] **L7.1a02** Industrial · base 002–010 (9).
- [x] **L7.1a03** Industrial · base 011–019 (9).
- [x] **L7.1a04** Industrial · base 020–024, environment 002–005 (9).
- [x] **L7.1a05** Industrial · procedural 002–006 (5).
- [x] **L7.1a06** Industrial · procedural 007–012 (6).
- [x] **L7.1a07** Industrial · smart 002–007 (6).
- [x] **L7.1a08** Industrial · smart 008–014 (7).
- [x] **L7.1a09** Industrial · mask 002–010 (9).
- [x] **L7.1a10** Industrial · generator 002–006 (5).
- [x] **L7.1a11** Industrial · brush 002–008 (7).
- [x] **L7.1a12** Industrial · brush 009–015 (7).
- [x] **L7.1a13** Industrial · grunge 002–010 (9).
- [x] **L7.1a14** Industrial · grunge 011–019 (9).
- [x] **L7.1a15** Industrial · grunge 020–028 (9).
- [x] **L7.1a16** Industrial · filter 002–006 (5).
- [x] **L7.1a17** Industrial · pattern 002–010 (9).
- [x] **L7.1a18** Industrial · pattern 011–020 (10).
- [x] **L7.0d** Allocate and test the original vector stamp and cutout production line.
- [x] **L7.1d01** Industrial · Phillips Screw to Arrow Pair (7).
- [x] **L7.1d02** Industrial · Castle Nut to Eye Bolt (8).
- [x] **L7.1d03** Industrial · Blind Plug to Raised Boss (9).
- [x] **L7.1d04** Industrial · Grommet to Wire Clip (9).
- [x] **L7.1d05** Industrial · Cable Tie to Weld Pool (8).
- [x] **L7.1d06** Industrial · Spot Weld to Acid Pit (9).
- [x] **L7.1d07** Industrial · Hammer Dent to Skid Mark (9).
- [x] **L7.1d08** Industrial · Oily Palm to Load Hook (9).
- [x] **L7.1d09** Industrial · No Entry Mark to Serial Plate (9).
- [x] **L7.1d10** Industrial · Painted Scale to Weld Seam (10).
- [x] **L7.1d11** Industrial · Access Slot to Shipping Ribbon (10).
- [x] **L7.1 Industrial · 237.** Cover machine finishes, brushed and cast metals, painted steel, welding, primer, oxidation, oil, bolts, vents, fasteners, concrete and ceramic. Demonstrate a clean tool, a worn factory prop and a hard-surface panel with crisp normal details.
- [x] **L7.2a01** Nature · review one prototype for each of the ten source types (10).
- [x] **L7.2a02** Nature · base 002–008 (7).
- [x] **L7.2a03** Nature · base 009–016 (8).
- [x] **L7.2a04** Nature · base 017–024 (8).
- [x] **L7.2a05** Nature · base 025–028, environment 002–005 (8).
- [x] **L7.2a06** Nature · procedural 002–006 (5).
- [x] **L7.2a07** Nature · procedural 007–012 (6).
- [x] **L7.2a08** Nature · smart 002–010 (9).
- [x] **L7.2a09** Nature · mask 002–008 (7).
- [x] **L7.2a10** Nature · generator 002–006 (5).
- [x] **L7.2a11** Nature · brush 002–008 (7).
- [x] **L7.2a12** Nature · brush 009–015 (7).
- [x] **L7.2a13** Nature · grunge 002–010 (9).
- [x] **L7.2a14** Nature · grunge 011–019 (9).
- [x] **L7.2a15** Nature · grunge 020–028 (9).
- [x] **L7.2a16** Nature · filter 002–006 (5).
- [x] **L7.2a17** Nature · pattern 002–010 (9).
- [x] **L7.2a18** Nature · pattern 011–020 (10).
- [x] **L7.2d01** Nature · Maple Leaf to Fallen Twig (7).
- [x] **L7.2d02** Nature · Clover Sprig to Dandelion Head (8).
- [x] **L7.2d03** Nature · Mushroom Cap to Crust Lichen (9).
- [x] **L7.2d04** Nature · Cup Fungus to Sea Star (8).
- [x] **L7.2d05** Nature · Sea Fan to Mud Curl (9).
- [x] **L7.2d06** Nature · Mud Splash to Frost Fern (8).
- [x] **L7.2d07** Nature · Ice Lens to Beetle Trail (9).
- [x] **L7.2d08** Nature · Maple Seed Pair to Pebble Cluster (8).
- [x] **L7.2d09** Nature · Salt Rim to Pine Needle Fan (9).
- [x] **L7.2 Nature · 213.** Cover wood, bark, sandstone, granite, gravel, mud, moss, snow, wet surfaces, roots, leaves and runoff. Demonstrate slope-dependent accumulation, water staining and tiling at three distances.
- [x] **L7.3a01** Character · review one prototype for each of the ten source types (10).
- [x] **L7.3a02** Character · base 002–008 (7).
- [x] **L7.3a03** Character · base 009–015 (7).
- [x] **L7.3a04** Character · base 016–020, environment 002–004 (8).
- [x] **L7.3a05** Character · procedural 002–010 (9).
- [x] **L7.3a06** Character · smart 002–010 (9).
- [x] **L7.3a07** Character · mask 002–008 (7).
- [x] **L7.3a08** Character · generator 002–006 (5).
- [x] **L7.3a09** Character · brush 002–009 (8).
- [x] **L7.3a10** Character · brush 010–017 (8).
- [x] **L7.3a11** Character · brush 018–025 (8).
- [x] **L7.3a12** Character · grunge 002–008 (7).
- [x] **L7.3a13** Character · grunge 009–016 (8).
- [x] **L7.3a14** Character · filter 002–006 (5).
- [x] **L7.3a15** Character · pattern 002–008 (7).
- [x] **L7.3a16** Character · pattern 009–016 (8).
- [x] **L7.3a17** Character · pattern 017–024 (8).
- [x] **L7.3d01** Character · Nose Pores to Nose Bandage (7).
- [x] **L7.3d02** Character · Crow's Feet to Knuckle Wrinkle (9).
- [x] **L7.3d03** Character · Nail Bed to Fur Collar (9).
- [x] **L7.3d04** Character · Feather Tip to Hoof Ridge (10).
- [x] **L7.3d05** Character · Shell Scute to Buttonhole (9).
- [x] **L7.3d06** Character · Four-Hole Button to Herringbone Stitch (9).
- [x] **L7.3d07** Character · Darning Grid to Cord Tassel (10).
- [x] **L7.3d08** Character · Eyeliner Wing to Woven Badge (8).
- [x] **L7.3d09** Character · Elbow Patch to Embossed Leather Crest (9).
- [x] **L7.3 Character · 209.** Cover skin variation, pores, wrinkles, scales, fur, horn, eyes, leather, canvas, denim, knit, embroidered seams and repairs. Demonstrate a creature and satchel across seams, UDIMs and deformed poses.
- [x] **L7.4a01** Stylized · review one prototype for each of the ten source types (10).
- [x] **L7.4a02** Stylized · base 002–010 (9).
- [x] **L7.4a03** Stylized · base 011–016, environment 002–004 (9).
- [x] **L7.4a04** Stylized · procedural 002–010 (9).
- [x] **L7.4a05** Stylized · smart 002–010 (9).
- [x] **L7.4a06** Stylized · mask 002–008 (7).
- [x] **L7.4a07** Stylized · generator 002–006 (5).
- [x] **L7.4a08** Stylized · brush 002–009 (8).
- [x] **L7.4a09** Stylized · brush 010–017 (8).
- [x] **L7.4a10** Stylized · brush 018–025 (8).
- [x] **L7.4a11** Stylized · grunge 002–010 (9).
- [x] **L7.4a12** Stylized · grunge 011–020 (10).
- [x] **L7.4a13** Stylized · filter 002–006 (5).
- [x] **L7.4a14** Stylized · pattern 002–010 (9).
- [x] **L7.4a15** Stylized · pattern 011–020 (10).
- [x] **L7.4d01** Stylized · Crescent Moon to Winged Shield (7).
- [x] **L7.4d02** Stylized · Sun Disk to Snowflake Crest (8).
- [x] **L7.4d03** Stylized · Rose Bloom to Cat Paw (8).
- [x] **L7.4d04** Stylized · Feather Flourish to Book Corner (9).
- [x] **L7.4d05** Stylized · Wax Seal to Greek Key Corner (8).
- [x] **L7.4d06** Stylized · Spiral Tile to Speech Bubble (9).
- [x] **L7.4d07** Stylized · Laurel Wreath to Dragon Sigil (8).
- [x] **L7.4d08** Stylized · Gem Inlay to Glowing Rune Circle (9).
- [x] **L7.4 Stylized · 191.** Cover hand-painted wood and metal, graphic edge accents, broken color, ink, watercolor, gouache, fantasy surfaces, handmade ornaments and stylized foliage. Demonstrate control of baked lighting in unlit and lit views.
- [x] **L7.5a** Replay pressure strokes with each additional brush in both paint editors and verify undo and pack integrity.
- [x] **L7.5b** Assemble verified themed packs and offline archives from ledger-matched work orders.
- [x] **L7.5** Run cross-pack review. Merge duplicate sources, update dependency pins and replace rejected items. Verify each pack installs alone with declared dependencies and in arbitrary order. Count shared items once.

### L8. Catalog release

- [x] **L8.1** Generate a report by category, style, origin, license, pack, bytes, minimum build, missing previews and review state. Verify 970 distinct approved IDs and zero unresolved dependencies. Publish actual shortfalls if a target is missed.
- [x] **L8.2a** Test offline archive install, repair, rollback, migration from the pilot, user-created content preservation and packed project reopen.
- [x] **L8.2b** Test clean online installation with controlled fixtures and confirm offline default startup.
- [x] **L8.2** Test a clean online install, offline archive install, repair, rollback, migration from the pilot, user-created content preservation and complete project packing. Verify the default startup requires no external service.
- [x] **L8.3a** Extract and inspect the native catalog thumbnails in each pack including Core.
- [x] **L8.3** Render a contact sheet per pack and usage examples in Eevee and Cycles. Inspect all thumbnails and representative full-size results. Recheck every flagged edge case and changed dependency.
- [x] **L8.4** Freeze the manifest, dependency list, acknowledgments, evidence register, release notes, size tables and reproducible build recipe. Verify the release artifact against the frozen manifest before distribution.

- [x] **L8.4a** Reconcile pilot revisions against the retained Core files without changing approvals or frozen archives.

### L9. Growth toward 7,600

- [x] **L9.1a** Evaluate catalog searches with scripted examples and record the voluntary feedback still needed.
- [x] **L9.1b** Match useful word prefixes and targeted synonyms in the local catalog. Repeat the scripted search review.
- [ ] **L9.1** Review search gaps and failed artist tasks from voluntary feedback. Compare the usefulness of new materials, brushes and reusable generators. Rebalance future category targets only with a recorded decision.
- [x] **L9.2** Plan cumulative review gates at 1500, 3000, 5000 and 7600 items. Create a versioned pack allocation before each wave, subtract released IDs and repeat L7 and L8. The proposed increments are 530, 1500, 2000 and 2600.
- [x] **L9.3** Rebuild older assets against each supported graph schema. Keep regression renders and support pinned versions. Document deprecated items, replacements and last compatible builds.
- [x] **L9.4** Review storage and indexing at each gate. Split heavy packs by theme and resolution. Measure unique payload bytes, dependency reuse and install time. Keep existing projects usable without any catalog service.

## Minimum acceptance by asset type

| Item | Required evidence |
| --- | --- |
| Base material | Map role audit, physical scale, seam check, neutral and grazing-light renders, clean reimport |
| Procedural material | Deterministic seed, multiple resolutions, exposed control extremes, independent instances, complete outputs |
| Smart material | Two unrelated target meshes, missing-map guidance, clean and worn states, rebake preserving hand edits |
| Mask or generator | Inspect raw signal, invert and contrast, known geometry response, deterministic replay, missing input behavior |
| Brush | Activate from shelf, pressure trace, seam crossing, undo, packed tips and representative stroke. Test both painting editors where supported |
| Stamp or decal | Transparent edge check, projection on curved surface, orientation and tangent rotation, no backface leakage |
| Grunge or pattern | Repetition review, frequency response at different scales, deterministic variation where applicable |
| Filter | Identity settings, extremes, alpha behavior, tile boundary test and reference comparison |
| Environment | Dynamic range, orientation, horizon, visible seams, exposure, preview isolation and source evidence |

## Capacity planning

Sample at least three production items per type after the pilot. Record active artist
hours, automated render time, median and high-end review time, rejection rate, download
bytes and deduplicated disk usage. Forecast separately by role and type. For example,
if 50 smart materials take eight active hours each and two hours of review each,
that category alone needs 500 person-hours before revisions. This is an illustration,
not a measured estimate. Recalculate after each batch.

Track engineering, technical art, source preparation, visual review and release work
separately even when one person performs all five. Budget replacement work for rejected
items. Do not convert an asset count into a delivery date before measuring throughput.

## Results

Append step ID, build, ledger revision, tests, accepted and rejected counts, review
evidence, measured time and bytes, and remaining limitations.

**L0.1** — Factory Release 629a77eb5e2b, `inventory.py` plus `stylized/assets_test.py`. Found 166 brushes, 35 texture including all 20 stylized, 21 generators, four UV motifs, three stamps, six material and six style presets, zero installed marked materials. Recorded 17 reference images and two test-only examples in `~/Documents/ChatGPT/BlendPhys/Materials/Inventory/inventory.json`. V1 portable asset passed. Hatchling reported a missing canvas on a live Reptile Scales layer. Distinguish procedural layers during L1.3. No user library or distribution approval included.

**L0.2** — [Launch ledger](../../tools/painting/library/ledger.csv) lists 970 proposed items. `python3 tools/painting/library/ledger.py` reported zero approved. All 60 type-by-pack allocations matched the plan. Blank hours, owners and byte sizes mean unknown. Twenty brushes and sixteen patterns are audit candidates.

**L0.3** — [Naming conventions](../../tools/painting/library/NAMING.md). Seven Python tests passed, including accented and non-Latin titles. `python3 tools/painting/library/ledger.py --search 'weathered metal'` finds Weathered Painted Steel. These tags are suggestions for artist review.

**L0.4** — [Review workflow](../../tools/painting/library/README.md) and `python3 -m unittest discover -s tools/painting/library` passed 11 tests. Checked invalid shortcuts, missing reviewers, evidence, rejection, retirement and re-review with a new revision. History starts empty for 970 proposals.

**L0.5** — [Source register](../../tools/painting/library/sources.tsv) and release checks cover original, existing, third-party and community inputs. Existing Gu sources remain pending. A blocked brush and missing dependencies were excluded. No third-party material acquired. `python3 -m unittest discover -s tools/painting/library` passed 16 tests. Stage 1 CTest selection in `../build_gu` passed 25/25 in 34.69 s including all five new tests. The six [test scenes](../../tests/python/sculpt_paint/materials/scenes.py) have a rendered overview at `~/Documents/ChatGPT/BlendPhys/Materials/Review/Scenes.png`.

**L1.1** — `python3 -m unittest discover -s tools/painting/library -p "test_pack*.py"` passed three tests including duplicate IDs, malformed metadata, unsupported versions, missing and cyclic dependencies. The Stage 2 schema only accepts local review status and embedded payloads. No release approval conferred.

**L1.2** — Release 629a77eb5e2b `pack_export.py` passed. A second offline factory process appended marked Material and Brush IDs from a moved folder under a separate preferences directory. Original names, tags and catalog UUID survived. The source IDs retained their original metadata.

**L1.3** — `pack_dependencies.py` and `pack_export.py` passed on factory Blender 629a77eb5e2b. Verified packed masks, channel bakes, nested graph and tip image roles. Linked graphs, object references, scripts, drivers, external paths and unpacked images were rejected. Exported recipes must drop target-specific map bindings. Packed fonts are checked by the ID walk but lack a dedicated font fixture.

**L1.4** — `test_pack.py` passed four tests. Reverse insertion order produced identical indexes, catalogs and byte counts with identical payloads. Two new `pack_export.py` builds in separate folders on Blender 629a77eb5e2b agreed on normalized metadata, roughness and Draw brush mode. Changed payloads and manifests were rejected. Native blend hashes remain per build.

**L1.5** — Six `test_pack.py` tests and background `pack_install.py` passed. Checked fresh staging, path and byte limits, unexpected payloads, links, case collisions and rejection of a driver even after repacking with updated checksums. Native inspection appends data in a separate offline, factory process with automatic scripts disabled. The local directory format excludes loose files and install hooks. This is not an OS sandbox for hostile binary files.

**L2.1** — Factory Release 629a77eb5e2b with checkout scripts. `shelf.py` checked idempotent registration, custom reference handling, filtering, native brush activation and a rejected outside path. `shelf_window.py` clicked the first brush in the actual popover at 1280 × 940 with `--enable-event-simulate`. An unsupported filter remained available in the full library. Use Layers → Material Assets in Texture Paint. Use the adjacent folder to add an installed pack.

**L1.6** — `pack_install.py` passed in offline factory Blender with both successful and interrupted updates, simulated read-only publication, mismatched repairs, exact repair and removal. Prior revisions and user files survived. The [local pack API](../../tools/painting/library/README.md#stage-2-local-packs) publishes a single revision pointer. Removal deactivates the pack and retains files. Asset Browser preference changes remain explicit. Windows locking is untested.

**L1.4a** — `python3 -m unittest discover -s tools/painting/library` passed 24 tests. Dangling output links, extra files, excessive nesting and numbers outside finite floating-point range were rejected. Offline Release 629a77eb5e2b passed `pack_export.py`, `pack_dependencies.py` and `pack_install.py` again.

**L2.2** — Release 629a77eb5e2b with checkout scripts. `shelf_apply.py` verified insert, replace, hidden and locked mask rejection, brush alpha undo and redo, viewport lighting restoration, new bake inputs and one-step undo to the original layer and paint image. `shelf_window.py -- <pilot>` filtered for weather, dragged the preview, canceled, reused the same result and checked the drop and undo. The 1280 × 940 context menu and 1040 × 840 replace dialog are captured in Stage2/Review. The six assets fit one row, so long-list scrolling remains untested. Use the contextual shelf for recipe actions. The full Asset Browser retains its native drop behavior.

**L2.3** — `pilot.py` built Steel, Fine Dust, Edge Band, Convex Wear, Gouache and Weathered Painted Steel in `~/Documents/ChatGPT/BlendPhys/Materials/Stage2/Pilot`. `pilot_review.py` checked all six stored previews and dependencies. A box recipe transferred to a helmet with identical controls and different curvature. All three projects reopened with no linked libraries after deleting the temporary source packs. Cycles CPU renders and editable files are in sibling `Review`. First-pass broad patches prompted tuning the default wear to 0.39 and scale to 48. Five original candidates and one existing brush remain local only. No release decisions were made.

**L2.4** — [Pilot measurements](materials/PILOT.md) cover each native payload, automated preparation, cleanup, previews and review, a 0.981 s pack repair and 1,109,995 total bytes. The six types cover 58 of 120 planned offline items. Their weighted estimate is 10.46 MB and 36.8 s of measured automated work including shared operations in six-item batches. Remaining types and human hours are unknown. Review tooling and missing-source reporting are listed before commissioning.

**L3.1** — Factory 994d26fe574c, `review_scene.py -- <stage>/Scenes` saved, reopened and rendered six Cycles scenes. Inspected surface sphere and plane, bored bevel, drape, two pressure guides, grayscale ramp and chrome/18% gray pair in `~/Documents/ChatGPT/BlendPhys/Materials/Stage3/Scenes`. Brush curves are reference trajectories, separate from the stroke replay.

**L3.2** — `catalog_views.py` on 994d26fe574c verified quantized previews, exact 1024 px RGB detail and example round trips, separate light/dark checker contrast and rejection of modified files. `test_pack.py` passed eight tests. A factory foreground shelf at 1280 × 940 showed both silhouettes clearly at actual size, recorded in `Stage3/Scenes/contrast.png`. Existing packs still validate without supplemental PNGs.

**L3.3** — `import_maps.py` is an offline authoring command. It accepts explicit `--confirm filename=role` for ambiguous channels. `catalog_quality.py` loaded a color map, ORM and DirectX normal at tile 1011. Verified 128/255 sRGB became 0.21586 in scene linear, data remained 128/255, normals were normalized and inverted to OpenGL Y, and originals and scene IDs were unchanged. Unknown roles, conflicts and reused outputs were blocked.

**L3.4** — `catalog_quality.py` passed two tests. Invalid alpha, nonfinite values, empty shapes, inconsistent dimensions and missing tile 1011 block import. Clipping, mostly partial metals, extreme roughness, flat normals and blank channels prompt review. An explicit artistic reason waives a named advisory only. `sources.json` records review results.

**L3.5** — Three `catalog_quality.py` tests passed. A ramp was flagged across X, a periodic relief passed, and nonrepeating data skipped seam scoring. The 3 × 3 reconstruction matched a repeated reference within 1e-6. Inspected `Stage3/Scenes/grazing-3.png` for uninterrupted highlights. The same 20 cm reference was rendered at 0.5 and 9 repeats.

**L3.6** — Four `catalog_quality.py` tests passed. Exact bytes and recolors were rejected. A nonlinear contrast change entered a human review group while a transposed sample stayed distinct. Compared two seeds and tested graph stability under relabeling and sensitivity to a new operation. These are review checks, not automatic certification.

**L3.7a** — `core_actions.py` on 38a79b89215c verified fixed color, roughness and height inserts at the selected resolution, a separate filter result, a live pattern, mask, generator, smart preset and anchored decal undo and redo. Stage 2 `shelf.py` and `shelf_apply.py` still passed. Filters produce a snapshot above the visible stack.

**L4.1** — `browser_test.py` and `shelf.py` passed with a clean Blender profile. Covered six views, all eight filters, rename across a new version, retained favorites, successful-use history and empty search. `browser_live.py` checked the 114-item working pack in a 1024 × 768 window at 100% and 125%. Examined `Stage3/browser-library.png` and `browser-filters.png` for readable names, actions and reset controls.

**L3.7** — Factory cdb024ffe34e. `core_review.py` reopened all 114 local items, verified embedded thumbnails, map and tip round trips, analytic projection on a sphere, masks, rebakes on two meshes, filters and isolated lighting. Checks took 52.56 s within the item loop. `core_brush_replay.py` exercised 40 pressure traces plus exact undo on packed brushes. `stylized/seam_test.py` confirmed byte and float pigment transfer on split UVs. Recess tests now use a pocket with a floor. A second sampling frequency resolved the Weave versus Checker alias. Zero rejected pairs. Mixer, filter and two pattern similarities remain flagged for artist review. Contact sheets and JSON are in `~/Documents/ChatGPT/BlendPhys/Materials/Stage3/CoreReview/`. Six procedural items remain deferred.

**L3.8** — `core_stage.py` revalidated the complete content against the exact two review reports on Release cdb024ffe34e. [Local core guide](materials/CORE.md). Staged 114 working items in `~/Documents/ChatGPT/BlendPhys/Materials/Stage3/Core`, 67,389,563 native payload bytes and 128,717,514 total file bytes. Counts match all eleven supported categories. Six procedural materials depend on Stage 4. No graph previews counted. Release approvals remain zero and full offline certification remains L5.5.

**L4.2** — `browser_test.py` and `shelf_apply.py` passed. Tried material, smart group and mask, with apply, repeated cancel, no active slot, shared mesh and no extra image, group or material IDs. The last-slot test found Blender can leave an empty slot after pop. Cancellation now clears the sole preview slot. Foreground `browser_live.py` showed Core Aluminum on a cube, details, target, Apply and Cancel, then restored the original on Escape. Switched from a transient popup to a native panel after a missed details screenshot. See `Stage3/browser-details.png` and `browser-preview.png`. Brushes use the native paint target and lighting uses the existing temporary viewport preview.

**L4.3** — `browser_live.py` verified zero icons until opening the panel and six loaded for the first page. `browser_test.py` covered cancelled searches, interrupted index publication and unchanged reindex. `browser_benchmark.py` ran each size in a fresh Linux Python process with 11 warm queries. For 120, 970, 7,600 and 25,000 synthetic items, median search took 0.074, 0.74, 5.83 and 15.34 ms. Cold metadata indexing took 1.72, 17.14, 100.24 and 377.30 ms. Peak process RSS was 16,356, 18,672, 31,932 and 67,160 KiB. See Stage3/catalog-search.json. The benchmark excludes pack hashing, isolated Blender inspection and thumbnail decoding. New pack verification still runs synchronously.

**L4.4** — `browser_test.py` passed actual folder and ZIP installs, a renamed Älvsjö Drive folder with spaces and changed case, source removal across a fresh catalog, wrong-pack relink refusal, favorite retention, damaged payload and atomic repair. Validated traversal, absolute paths, duplicate names, backslashes and symlinks are refused. `browser_live.py` captured the Missing state at 125% with Relink in Stage3/browser-missing.png. The local archive picker accepts a ZIP rooted at pack.json or pack.json itself. Archive and directory installs share the existing verified revision store.

**L4.5** — `browser_test.py` checked exact active pack sizes, queue deduplication, cancellation, installation and cleanup with unrelated files, symlinks, mismatched hashes and installed originals preserved. `browser_live.py` verified a filtered Aluminum preview, Escape, insertion, Undo and retained selection. Inspected Stage3/browser-storage.png at 125% with the 122.75 MiB Core and 3.17 MiB removable previews. The queue handles downloaded ZIPs and local pack files. Network discovery and transfers belong to L6. See [Material Library](materials/LIBRARY.md) for user steps.

**L3.8a** — 43afb19dc828 with checkout scripts passed `core_actions.py` and `shelf_apply.py`. Stamps now use anchored view-plane masks on a separate local brush. Switching from decal to stamp clears the previous pigment, switching to grunge restores the pre-placement stroke method, and Undo reselects the stamp. The original Draw brush is unchanged.

**L5.1** — Factory d36aa08f6e1a with checkout scripts. `library_publish.py` validated all eight asset kinds, checked native icons, catalog metadata, standalone packed copies, retained dirty source images and export template reuse. Invalid filter wiring, mismatched source types, duplicate tags and unsafe paths were rejected. `browser_test.py` passed. The Material Library publish action writes a new local revision only after validation. External distribution remains outside these local authoring tools.

**L5.2** — Factory d36aa08f6e1a passed `library_graph.py` and `library_publish.py`. Embedded an edited image without the private source path. Reopened the nested graph on a factory reset. Presets, current and default settings, minimum, maximum and three seeded combinations evaluated successfully. An unresolved control and invalid physical scale were blocked. A missing curvature bake required binding. The separately labeled reference-geometry preview never became production data.

**L5.3** — Factory d36aa08f6e1a `library_versions.py` opened a second copy through the browser, verified independent nested graphs and images, then opted into version tracking. Review matched a renamed control by ID and flagged a removed override. The update required an explicit reset and preserved the compatible value. The original, updated copy and exact source digests survived saving the project and moving both packs. Rollback reopened the retained graph with its prior controls. Existing painted instances keep their pinned definitions.

**L5.4** — [Author kit](materials/AUTHOR_KIT.md). `author.py` generated and validated the Glacial Enamel example, including two presets and three seeded combinations. A separate authoring agent followed the guide independently in three offline factory runs, changing v1 to Satin Fjord Enamel v2 with new tags, Grain 9 and Roughness 0.55. The stable ID and original settings survived. Evidence under `~/Documents/ChatGPT/BlendPhys/Materials/Stage4/AuthorKit` and `Stage4/SecondAuthor`. Human review and release approval remain separate.

**L5.5** — [Offline guide](materials/OFFLINE.md). Release d36aa08f6e1a with checkout scripts passed `offline.py`, `certify.py`, `pack_install.py`, `browser_test.py` and all four library tests. The local ZIP contains 84 original and 36 existing assets across twelve catalogs. All 120 native actions succeeded. Two separate offline factory profiles verified installation, removal, reopening without the installation and regeneration with six distinct presets. Stored 136,690,939 compressed bytes and 138,107,487 installed file bytes. See `Stage4/OfflineReview/Tiles.png` and `report.json`. Remove Pack detaches only the selected active revision and preserves the files. Release approvals remain zero.

**L5.1a** — Release e8e52fdffba7 with checkout scripts passed `library_publish.py`, `browser_test.py`, `shelf.py` and `shelf_apply.py`. The Mesh Generator template attached a graph mask to the active layer and Brush Alpha produced a packed tip for the active Draw brush. Native brush activation and blocked layer targets remained intact. At 1280 × 940, `Stage4/publish-brush.png` shows Brush Alpha Graph, its mask output and a new revision ID. Changing the source resets the proposed revision to that asset.

**L7.0a** — `launch_orders.py` validated ledger revision 1. The 68 work orders allocate each of 532 IDs exactly once in groups of 5–10. Each pack starts with a ten-item pilot. Stamp and decal orders account for the remaining 318 IDs. Development counts are separate from release approval.

**L7.0b** — `library_motifs.py` passed on f50030167c5e with checkout scripts. All 58 analytic profiles produced distinct finite signals at 127 × 93 with repeatable warping, low memory budget rejection and staggered odd row counts. A stand-alone fixed material, pattern and generator published and applied from a fresh local library. Their editable mask and pattern sources survived. No catalog items counted.

**L7.0c** — `launch_build.py` rebuilt four ten-item prototypes after visual corrections. `studies/README.md` documents the local recipe format. Each order passed native reimport, isolated content inspection and thumbnail comparison. Graphs passed 64, 127, 256 and 1024 px checks. Smart layer recipes were exercised on two unrelated meshes. Work-order results give wall times and file sizes. Technical candidates alone confer no art or distribution approval.

**L7.1a01** — f50030167c5e · ledger 1 · 10 local candidates, 0 release approvals · 11.777 s · 13,380,208 bytes. Corrected elongated rivets to round heads before scaling. Verified the distinct perforation and hex profiles. See `Stage5/Review/L7.1a01/report.json` and `sheet.png`.

**L7.2a01** — f50030167c5e · ledger 1 · 10 local candidates, 0 release approvals · 12.128 s · 12,539,922 bytes. Softened the moss breakup and increased tuft size for visibility at shelf scale. Snow responds to upward faces. See `Stage5/Review/L7.2a01/report.json` and `sheet.png`.

**L7.3a01** — f50030167c5e · ledger 1 · 10 local candidates, 0 release approvals · 12.372 s · 12,808,588 bytes. Reduced freckle size and contrast. The three portrait studies preserve distinct pores, pigmentation and broad skin tone. See `Stage5/Review/L7.3a01/report.json` and `sheet.png`.

**L7.4a01** — f50030167c5e · ledger 1 · 10 local candidates, 0 release approvals · 12.108 s · 12,265,431 bytes. Replaced overlapping dots with clear offset tile edges. Checked ink falloff and gold edge accents. See `Stage5/Review/L7.4a01/report.json` and `sheet.png`.

**L7.0d** — cutouts.py allocated 318 ledger IDs across 37 orders of 5–10. Inspected one seven-item mixed pilot per theme under Stage5/Cutouts. cutout_build.py checked actual byte range, border, thumbnail, packed image import and alpha before scaling. Vector drawing requires system Python, pycairo and Pillow only at build time.

**L7.1a02** — f50030167c5e · ledger 1 · 9 local candidates, 0 release approvals · 7.415 s · 43,398,156 bytes. Compared zinc flake sizes, linear brushing, solder pooling and carbon weave. Adjusted the chrome control off a float boundary. See `Stage5/Review/L7.1a02/report.json` and `sheet.png`.

**L7.1a03** — f50030167c5e · ledger 1 · 9 local candidates, 0 release approvals · 7.451 s · 43,465,932 bytes. Verified acrylic, grain, foam pores, cement joints and glazing at tile scale. Frosted glass represents an opaque finish. See `Stage5/Review/L7.1a03/report.json` and `sheet.png`.

**L7.1a04** — f50030167c5e · ledger 1 · 9 local candidates, 0 release approvals · 6.329 s · 32,715,153 bytes. Checked five surface maps and the distinct horizontal key layouts and reflected color temperatures of four light rigs. See `Stage5/Review/L7.1a04/report.json` and `sheet.png`.

**L7.1a05** — f50030167c5e · ledger 1 · 5 local candidates, 0 release approvals · 6.297 s · 7,229,929 bytes. Reviewed ridges, roof fluting, crosshatch, radial scoring and powder grain on the editable heights. See `Stage5/Review/L7.1a05/report.json` and `sheet.png`.

**L7.1a06** — f50030167c5e · ledger 1 · 6 local candidates, 0 release approvals · 7.119 s · 5,651,923 bytes. Checked wire crossings, forge dents, diamond mesh, stone fragments, PCB traces and tread notches. See `Stage5/Review/L7.1a06/report.json` and `sheet.png`.

**L7.1a07** — f50030167c5e · ledger 1 · 6 local candidates, 0 release approvals · 32.336 s · 3,940,508 bytes. Checked the six editable wear recipes on curved and recessed shapes, including copper runoff and gear recesses. See `Stage5/Review/L7.1a07/report.json` and `sheet.png`.

**L7.1a08** — f50030167c5e · ledger 1 · 7 local candidates, 0 release approvals · 37.87 s · 3,823,626 bytes. Inspected upper dust, corner exposure and lower pooling. The amber stair coating remained visible underneath the wear. See `Stage5/Review/L7.1a08/report.json` and `sheet.png`.

**L7.1a09** — f50030167c5e · ledger 1 · 9 local candidates, 0 release approvals · 7.827 s · 10,015,129 bytes. Inspected raw directional, cavity, curvature and height responses with their complements. See `Stage5/Review/L7.1a09/report.json` and `sheet.png`.

**L7.1d01** — Reviewed 7 original silhouettes with cutouts.py. cutout_build.py verified transparent margins, packed image, unique shelf previews and clean 1024 px readback. Local results in Stage5/Review/L7.1d01/report.json.

**L7.2d01** — Reviewed 7 original silhouettes with cutouts.py. cutout_build.py verified transparent margins, packed image, unique shelf previews and clean 1024 px readback. Local results in Stage5/Review/L7.2d01/report.json.

**L7.3d01** — Reviewed 7 original silhouettes with cutouts.py. cutout_build.py verified transparent margins, packed image, unique shelf previews and clean 1024 px readback. Local results in Stage5/Review/L7.3d01/report.json.

**L7.4d01** — Reviewed 7 original silhouettes with cutouts.py. cutout_build.py verified transparent margins, packed image, unique shelf previews and clean 1024 px readback. Local results in Stage5/Review/L7.4d01/report.json.

**L7.1a10** — f50030167c5e · ledger 1 · 5 local candidates, 0 release approvals · 4.29 s · 2,366,307 bytes. Reviewed welding, pitting, vertical droplet, radial and panel masks. Threshold and inversion remain editable. See `Stage5/Review/L7.1a10/report.json` and `sheet.png`.

**L7.1a11** — f50030167c5e · ledger 1 · 7 local candidates, 0 release approvals · 2.815 s · 3,652,179 bytes. Increased airbrush density after the first stroke was too faint. Checked rake and random-angle thumbnails. See `Stage5/Review/L7.1a11/report.json` and `sheet.png`.

**L7.1a12** — f50030167c5e · ledger 1 · 7 local candidates, 0 release approvals · 2.948 s · 3,431,112 bytes. Inspected the circular polishing tip, rag fibers, sealant line, rusty flakes, grout, wheel rings and tire chevrons. See `Stage5/Review/L7.1a12/report.json` and `sheet.png`.

**L7.1a13** — f50030167c5e · ledger 1 · 9 local candidates, 0 release approvals · 4.413 s · 6,137,467 bytes. Checked coarse and fine response including dark oil mist, sparse pitting and bright peeling margins. See `Stage5/Review/L7.1a13/report.json` and `sheet.png`.

**L7.1a14** — f50030167c5e · ledger 1 · 9 local candidates, 0 release approvals · 4.177 s · 5,596,924 bytes. Compared high-frequency pinholes against wider tire contact bands and soot. See `Stage5/Review/L7.1a14/report.json` and `sheet.png`.

**L7.1a15** — f50030167c5e · ledger 1 · 9 local candidates, 0 release approvals · 4.167 s · 5,834,713 bytes. Checked diagonal wire wear, concentric scoring and the distinct edge networks of crazing. See `Stage5/Review/L7.1a15/report.json` and `sheet.png`.

**L7.1a16** — f50030167c5e · ledger 1 · 5 local candidates, 0 release approvals · 4.532 s · 3,481,951 bytes. Added actual edge response and Gaussian sampling to Edge Deburr. Checked angle, hue, heat and exposed primer with zero-intensity and alpha tests. See `Stage5/Review/L7.1a16/report.json` and `sheet.png`.

**L7.1a17** — f50030167c5e · ledger 1 · 9 local candidates, 0 release approvals · 6.598 s · 2,695,969 bytes. Adjusted louver width off a float boundary. Inspected cable crossings, sprocket notches and grille spacing. See `Stage5/Review/L7.1a17/report.json` and `sheet.png`.

**L7.1a18** — f50030167c5e · ledger 1 · 10 local candidates, 0 release approvals · 7.32 s · 3,808,824 bytes. Reviewed offset hardware, circuits, welds and threads. Checked stripe separation and chain-link orientation. See `Stage5/Review/L7.1a18/report.json` and `sheet.png`.

**L7.1d02** — Reviewed 8 original silhouettes with cutouts.py. cutout_build.py verified transparent margins, packed image, unique shelf previews and clean 1024 px readback. Local results in Stage5/Review/L7.1d02/report.json.

**L7.1d03** — Reviewed 9 original silhouettes with cutouts.py. cutout_build.py verified transparent margins, packed image, unique shelf previews and clean 1024 px readback. Local results in Stage5/Review/L7.1d03/report.json.

**L7.1d04** — Reviewed 9 original silhouettes with cutouts.py. cutout_build.py verified transparent margins, packed image, unique shelf previews and clean 1024 px readback. Local results in Stage5/Review/L7.1d04/report.json.

**L7.1d05** — Reviewed 8 original silhouettes with cutouts.py. cutout_build.py verified transparent margins, packed image, unique shelf previews and clean 1024 px readback. Local results in Stage5/Review/L7.1d05/report.json.

**L7.1d06** — Reviewed 9 original silhouettes with cutouts.py. cutout_build.py verified transparent margins, packed image, unique shelf previews and clean 1024 px readback. Local results in Stage5/Review/L7.1d06/report.json.

**L7.1d07** — Reviewed 9 original silhouettes with cutouts.py. cutout_build.py verified transparent margins, packed image, unique shelf previews and clean 1024 px readback. Local results in Stage5/Review/L7.1d07/report.json.

**L7.1d08** — Reviewed 9 original silhouettes with cutouts.py. cutout_build.py verified transparent margins, packed image, unique shelf previews and clean 1024 px readback. Local results in Stage5/Review/L7.1d08/report.json.

**L7.1d09** — Reviewed 9 original silhouettes with cutouts.py. cutout_build.py verified transparent margins, packed image, unique shelf previews and clean 1024 px readback. Local results in Stage5/Review/L7.1d09/report.json.

**L7.1d10** — Reviewed 10 original silhouettes with cutouts.py. cutout_build.py verified transparent margins, packed image, unique shelf previews and clean 1024 px readback. Local results in Stage5/Review/L7.1d10/report.json.

**L7.1d11** — Reviewed 10 original silhouettes with cutouts.py. cutout_build.py verified transparent margins, packed image, unique shelf previews and clean 1024 px readback. Local results in Stage5/Review/L7.1d11/report.json.

**L7.2a02** — f50030167c5e · ledger 1 · 7 local candidates, 0 release approvals · 6.319 s · 31,638,333 bytes. Reviewed the grain and cavities of salt, granite, chalk, gravel, basalt, slate and travertine. See `Stage5/Review/L7.2a02/report.json` and `sheet.png`.

**L7.2a03** — f50030167c5e · ledger 1 · 8 local candidates, 0 release approvals · 7.071 s · 42,076,212 bytes. Verified contrast in dark glass and soil. Inspected silt fissures against ash and packed snow. See `Stage5/Review/L7.2a03/report.json` and `sheet.png`.

**L7.2a04** — f50030167c5e · ledger 1 · 8 local candidates, 0 release approvals · 6.765 s · 37,637,691 bytes. Added grid warp and replaced the regular palm bumps. Checked birch streaks, cedar joins, cane rings and moss. See `Stage5/Review/L7.2a04/report.json` and `sheet.png`.

**L7.2a05** — f50030167c5e · ledger 1 · 8 local candidates, 0 release approvals · 5.475 s · 22,730,031 bytes. Broke up uniform seaweed and pine rows. Compared shore, snow, desert and canyon lighting. See `Stage5/Review/L7.2a05/report.json` and `sheet.png`.

**L7.2a06** — f50030167c5e · ledger 1 · 5 local candidates, 0 release approvals · 6.855 s · 6,641,803 bytes. Reviewed basalt columns, dunes, pebbles, ice channels and glass facets across three repeat scales. See `Stage5/Review/L7.2a06/report.json` and `sheet.png`.

**L7.2a07** — f50030167c5e · ledger 1 · 6 local candidates, 0 release approvals · 8.379 s · 9,589,845 bytes. Deformed the overly regular root and mulch grids, then rechecked bark, vein, lichen and coral detail. See `Stage5/Review/L7.2a07/report.json` and `sheet.png`.

**L7.2a08** — f50030167c5e · ledger 1 · 9 local candidates, 0 release approvals · 47.765 s · 5,539,164 bytes. Checked moss, downward rain trails, sun fading, silt, freezing, lava and lichen response on both fixtures. See `Stage5/Review/L7.2a08/report.json` and `sheet.png`.

**L7.2a09** — f50030167c5e · ledger 1 · 7 local candidates, 0 release approvals · 6.472 s · 6,569,158 bytes. Inspected the seven spatial masks. Confirmed inversion preserves a complementary response. See `Stage5/Review/L7.2a09/report.json` and `sheet.png`.

**L7.2a10** — f50030167c5e · ledger 1 · 5 local candidates, 0 release approvals · 4.572 s · 4,110,756 bytes. Compared banding, snow drift, colony breakup, growth rings and erosion paths. See `Stage5/Review/L7.2a10/report.json` and `sheet.png`.

**L7.2a11** — f50030167c5e · ledger 1 · 7 local candidates, 0 release approvals · 2.71 s · 3,618,894 bytes. Increased snow powder coverage after faint dabs. Checked leaf orientation and rake widths. See `Stage5/Review/L7.2a11/report.json` and `sheet.png`.

**L7.2a12** — f50030167c5e · ledger 1 · 7 local candidates, 0 release approvals · 2.874 s · 2,805,978 bytes. Inspected grass fans, ivy, forked roots, foamy buildup, fracture marks, soft glow and pebbles. See `Stage5/Review/L7.2a12/report.json` and `sheet.png`.

**L7.2a13** — f50030167c5e · ledger 1 · 9 local candidates, 0 release approvals · 4.158 s · 5,665,169 bytes. Replaced sparse negative gaps with actual mud droplets and inspected leaf and resin detail. See `Stage5/Review/L7.2a13/report.json` and `sheet.png`.

**L7.2a14** — f50030167c5e · ledger 1 · 9 local candidates, 0 release approvals · 4.364 s · 6,440,400 bytes. Inspected contrasting coarse and fine sediment, dust, sand and rock marks. See `Stage5/Review/L7.2a14/report.json` and `sheet.png`.

**L7.2a15** — f50030167c5e · ledger 1 · 9 local candidates, 0 release approvals · 4.596 s · 6,418,057 bytes. Checked foam, rain grooves, algal streaks, tide line, scorched grain, blisters, snow and frost. See `Stage5/Review/L7.2a15/report.json` and `sheet.png`.

**L7.2a16** — f50030167c5e · ledger 1 · 5 local candidates, 0 release approvals · 6.693 s · 4,004,180 bytes. Verified directional erosion and bark blur against the original alpha. Compared wetting, frost and mineral tint. See `Stage5/Review/L7.2a16/report.json` and `sheet.png`.

**L7.2a17** — f50030167c5e · ledger 1 · 9 local candidates, 0 release approvals · 7.467 s · 8,123,925 bytes. Inspected veining, lichen cells, needle tips, scars, joints, gills, seeds and tree profiles. See `Stage5/Review/L7.2a17/report.json` and `sheet.png`.

**L7.2a18** — f50030167c5e · ledger 1 · 10 local candidates, 0 release approvals · 9.358 s · 10,630,310 bytes. Checked cobbles, bands, lava, facets, coral, shells, foam and ice. Mud margins and water highlights remain distinct. See `Stage5/Review/L7.2a18/report.json` and `sheet.png`.

**L7.2d02** — Reviewed 8 original silhouettes with cutouts.py. cutout_build.py verified transparent margins, packed image, unique shelf previews and clean 1024 px readback. Local results in Stage5/Review/L7.2d02/report.json.

**L7.2d03** — Reviewed 9 original silhouettes with cutouts.py. cutout_build.py verified transparent margins, packed image, unique shelf previews and clean 1024 px readback. Local results in Stage5/Review/L7.2d03/report.json.

**L7.2d04** — Reviewed 8 original silhouettes with cutouts.py. cutout_build.py verified transparent margins, packed image, unique shelf previews and clean 1024 px readback. Local results in Stage5/Review/L7.2d04/report.json.

**L7.2d05** — Reviewed 9 original silhouettes with cutouts.py. cutout_build.py verified transparent margins, packed image, unique shelf previews and clean 1024 px readback. Local results in Stage5/Review/L7.2d05/report.json.

**L7.2d06** — Reviewed 8 original silhouettes with cutouts.py. cutout_build.py verified transparent margins, packed image, unique shelf previews and clean 1024 px readback. Local results in Stage5/Review/L7.2d06/report.json.

**L7.2d07** — Reviewed 9 original silhouettes with cutouts.py. cutout_build.py verified transparent margins, packed image, unique shelf previews and clean 1024 px readback. Local results in Stage5/Review/L7.2d07/report.json.

**L7.2d08** — Reviewed 8 original silhouettes with cutouts.py. cutout_build.py verified transparent margins, packed image, unique shelf previews and clean 1024 px readback. Local results in Stage5/Review/L7.2d08/report.json.

**L7.2d09** — Reviewed 9 original silhouettes with cutouts.py. cutout_build.py verified transparent margins, packed image, unique shelf previews and clean 1024 px readback. Local results in Stage5/Review/L7.2d09/report.json.

**L7.3a02** — f50030167c5e · ledger 1 · 7 local candidates, 0 release approvals · 6.199 s · 36,849,341 bytes. Reviewed hide gloss and variation beside white fleece, denim twill, felt and directional silk. See `Stage5/Review/L7.3a02/report.json` and `sheet.png`.

**L7.3a03** — f50030167c5e · ledger 1 · 7 local candidates, 0 release approvals · 5.954 s · 31,601,305 bytes. Inspected warp spacing, colored velvet pile, contrasting webbing and jersey loops. See `Stage5/Review/L7.3a03/report.json` and `sheet.png`.

**L7.3a04** — f50030167c5e · ledger 1 · 8 local candidates, 0 release approvals · 6.053 s · 31,128,255 bytes. Checked five fabric and horn finishes plus window, mirror and backstage lighting. See `Stage5/Review/L7.3a04/report.json` and `sheet.png`.

**L7.3a05** — f50030167c5e · ledger 1 · 9 local candidates, 0 release approvals · 9.642 s · 12,255,892 bytes. Replaced broad iris bands, sparse feather rows and uniform fur spacing. Checked the resulting maps at multiple scales. See `Stage5/Review/L7.3a05/report.json` and `sheet.png`.

**L7.3a06** — f50030167c5e · ledger 1 · 9 local candidates, 0 release approvals · 43.841 s · 5,684,826 bytes. Inspected nine editable surface responses including raised hide ridges, denim fray, wool snags and leather polish. See `Stage5/Review/L7.3a06/report.json` and `sheet.png`.

**L7.3a07** — f50030167c5e · ledger 1 · 7 local candidates, 0 release approvals · 6.22 s · 6,867,707 bytes. Compared crease response, pores, scale edges, seam stress, abrasion and mud accumulation. See `Stage5/Review/L7.3a07/report.json` and `sheet.png`.

**L7.3a08** — f50030167c5e · ledger 1 · 5 local candidates, 0 release approvals · 5.522 s · 3,976,711 bytes. Added the actual UV coverage distance transform for seam falloff. Verified exposed width and complementary mask output. See `Stage5/Review/L7.3a08/report.json` and `sheet.png`.

**L7.3a09** — f50030167c5e · ledger 1 · 8 local candidates, 0 release approvals · 3.125 s · 2,582,310 bytes. Increased faint freckle coverage. Inspected pore edges, vessel strokes, scars and tapered marks. See `Stage5/Review/L7.3a09/report.json` and `sheet.png`.

**L7.3a10** — f50030167c5e · ledger 1 · 8 local candidates, 0 release approvals · 3.231 s · 2,837,034 bytes. Strengthened the undercoat dabs and compared fur combs, hair ribbons, whiskers and horn tips. See `Stage5/Review/L7.3a10/report.json` and `sheet.png`.

**L7.3a11** — f50030167c5e · ledger 1 · 8 local candidates, 0 release approvals · 3.272 s · 3,768,013 bytes. Reviewed radial iris tips and thread profiles alongside wool buildup, leather grain and powder spray. See `Stage5/Review/L7.3a11/report.json` and `sheet.png`.

**L7.3a12** — f50030167c5e · ledger 1 · 7 local candidates, 0 release approvals · 3.485 s · 4,378,931 bytes. Checked mottling, lip striations, sparse stubble and scale loss. Reviewed low-density marks at shelf size. See `Stage5/Review/L7.3a12/report.json` and `sheet.png`.

**L7.3a13** — f50030167c5e · ledger 1 · 8 local candidates, 0 release approvals · 4.135 s · 5,290,365 bytes. Inspected woven breakup, sweat rings, dye borders, directional fibers and crazing. See `Stage5/Review/L7.3a13/report.json` and `sheet.png`.

**L7.3a14** — f50030167c5e · ledger 1 · 5 local candidates, 0 release approvals · 5.14 s · 4,347,934 bytes. Compared low-pass smoothing, focused iris contrast, spot glaze, directional nap and wear with alpha preserved. See `Stage5/Review/L7.3a14/report.json` and `sheet.png`.

**L7.3a15** — f50030167c5e · ledger 1 · 7 local candidates, 0 release approvals · 6.101 s · 10,451,165 bytes. Checked seven motifs including whiskers, feathers, horn bands, iris rays and offset paw prints. See `Stage5/Review/L7.3a15/report.json` and `sheet.png`.

**L7.3a16** — f50030167c5e · ledger 1 · 8 local candidates, 0 release approvals · 6.328 s · 7,731,293 bytes. Reviewed shell relief, belly bands, spine rows, cable loops and fabric crossings. See `Stage5/Review/L7.3a16/report.json` and `sheet.png`.

**L7.3a17** — f50030167c5e · ledger 1 · 8 local candidates, 0 release approvals · 5.79 s · 5,129,783 bytes. Compared block and stripe checks, lace intersections, braid direction, tooth spacing, stitch length and buttons. See `Stage5/Review/L7.3a17/report.json` and `sheet.png`.

**L7.3d02** — Reviewed 9 original silhouettes with cutouts.py. cutout_build.py verified transparent margins, packed image, unique shelf previews and clean 1024 px readback. Local results in Stage5/Review/L7.3d02/report.json.

**L7.3d03** — Reviewed 9 original silhouettes with cutouts.py. cutout_build.py verified transparent margins, packed image, unique shelf previews and clean 1024 px readback. Local results in Stage5/Review/L7.3d03/report.json.

**L7.3d04** — Reviewed 10 original silhouettes with cutouts.py. cutout_build.py verified transparent margins, packed image, unique shelf previews and clean 1024 px readback. Local results in Stage5/Review/L7.3d04/report.json.

**L7.3d05** — Reviewed 9 original silhouettes with cutouts.py. cutout_build.py verified transparent margins, packed image, unique shelf previews and clean 1024 px readback. Local results in Stage5/Review/L7.3d05/report.json.

**L7.3d06** — Reviewed 9 original silhouettes with cutouts.py. cutout_build.py verified transparent margins, packed image, unique shelf previews and clean 1024 px readback. Local results in Stage5/Review/L7.3d06/report.json.

**L7.3d07** — Reviewed 10 original silhouettes with cutouts.py. cutout_build.py verified transparent margins, packed image, unique shelf previews and clean 1024 px readback. Local results in Stage5/Review/L7.3d07/report.json.

**L7.3d08** — Reviewed 8 original silhouettes with cutouts.py. cutout_build.py verified transparent margins, packed image, unique shelf previews and clean 1024 px readback. Local results in Stage5/Review/L7.3d08/report.json.

**L7.3d09** — Reviewed 9 original silhouettes with cutouts.py. cutout_build.py verified transparent margins, packed image, unique shelf previews and clean 1024 px readback. Local results in Stage5/Review/L7.3d09/report.json.

**L7.4d02** — Reviewed 8 original silhouettes with cutouts.py. cutout_build.py verified transparent margins, packed image, unique shelf previews and clean 1024 px readback. Local results in Stage5/Review/L7.4d02/report.json.

**L7.4d03** — Reviewed 8 original silhouettes with cutouts.py. cutout_build.py verified transparent margins, packed image, unique shelf previews and clean 1024 px readback. Local results in Stage5/Review/L7.4d03/report.json.

**L7.4d04** — Reviewed 9 original silhouettes with cutouts.py. cutout_build.py verified transparent margins, packed image, unique shelf previews and clean 1024 px readback. Local results in Stage5/Review/L7.4d04/report.json.

**L7.4d05** — Reviewed 8 original silhouettes with cutouts.py. cutout_build.py verified transparent margins, packed image, unique shelf previews and clean 1024 px readback. Local results in Stage5/Review/L7.4d05/report.json.

**L7.4d06** — Reviewed 9 original silhouettes with cutouts.py. cutout_build.py verified transparent margins, packed image, unique shelf previews and clean 1024 px readback. Local results in Stage5/Review/L7.4d06/report.json.

**L7.4d07** — Reviewed 8 original silhouettes with cutouts.py. cutout_build.py verified transparent margins, packed image, unique shelf previews and clean 1024 px readback. Local results in Stage5/Review/L7.4d07/report.json.

**L7.4d08** — Reviewed 9 original silhouettes with cutouts.py. cutout_build.py verified transparent margins, packed image, unique shelf previews and clean 1024 px readback. Local results in Stage5/Review/L7.4d08/report.json.

**L7.4a02** — f50030167c5e · ledger 1 · 9 local candidates, 0 release approvals · 7.72 s · 46,096,756 bytes. Inspected directional paper fibers, woven tooth and tin scratches against the smoother wax and clay. See `Stage5/Review/L7.4a02/report.json` and `sheet.png`.

**L7.4a03** — f50030167c5e · ledger 1 · 9 local candidates, 0 release approvals · 6.999 s · 37,041,119 bytes. Checked faceted foil, mottled dye, enamel flow and all three environment reflection strips. See `Stage5/Review/L7.4a03/report.json` and `sheet.png`.

**L7.4a04** — f50030167c5e · ledger 1 · 9 local candidates, 0 release approvals · 10.623 s · 8,540,759 bytes. Reviewed broken facets, board grain, shingles, cloth checks and fine print dots at shelf scale. See `Stage5/Review/L7.4a04/report.json` and `sheet.png`.

**L7.4a05** — f50030167c5e · ledger 1 · 9 local candidates, 0 release approvals · 46.66 s · 5,824,647 bytes. Inspected rendered corners, recesses, crackle and worn gilding on the drilled prop. See `Stage5/Review/L7.4a05/report.json` and `sheet.png`.

**L7.4a06** — f50030167c5e · ledger 1 · 7 local candidates, 0 release approvals · 6.422 s · 7,108,977 bytes. Compared positive and negative outlines, crosshatch density and high-frequency wear in the map probe. See `Stage5/Review/L7.4a06/report.json` and `sheet.png`.

**L7.4a07** — f50030167c5e · ledger 1 · 5 local candidates, 0 release approvals · 4.014 s · 2,627,282 bytes. Checked clustered dabs, shadow contours, dotted falloff and irregular star scatter. See `Stage5/Review/L7.4a07/report.json` and `sheet.png`.

**L7.4a08** — f50030167c5e · ledger 1 · 8 local candidates, 0 release approvals · 3.089 s · 3,029,609 bytes. Checked hard and porous tips, tapered lines, parallel sweeps, dotted tone and woodcut chatter. See `Stage5/Review/L7.4a08/report.json` and `sheet.png`.

**L7.4a09** — f50030167c5e · ledger 1 · 8 local candidates, 0 release approvals · 3.196 s · 4,100,196 bytes. Inspected interrupted crayon lines, oblique nibs, fan traces and the narrow rigger. See `Stage5/Review/L7.4a09/report.json` and `sheet.png`.

**L7.4a10** — f50030167c5e · ledger 1 · 8 local candidates, 0 release approvals · 3.095 s · 3,694,300 bytes. Checked contrast between broad wash, angular block, broken stitches and dispersed glitter. See `Stage5/Review/L7.4a10/report.json` and `sheet.png`.

**L7.4a11** — f50030167c5e · ledger 1 · 9 local candidates, 0 release approvals · 4.223 s · 5,054,773 bytes. Compared cloudy bleed, narrow ink boundaries, charcoal dust, missing dots and plate chatter. See `Stage5/Review/L7.4a11/report.json` and `sheet.png`.

**L7.4a12** — f50030167c5e · ledger 1 · 10 local candidates, 0 release approvals · 4.585 s · 6,474,715 bytes. Reviewed tracks, scattered marks, crackle and the distinct broad and fibrous paper profiles. See `Stage5/Review/L7.4a12/report.json` and `sheet.png`.

**L7.4a13** — f50030167c5e · ledger 1 · 5 local candidates, 0 release approvals · 5.554 s · 3,741,503 bytes. Checked grading against the reference ramp. Contours act at input edges while the other effects change the interior. See `Stage5/Review/L7.4a13/report.json` and `sheet.png`.

**L7.4a14** — f50030167c5e · ledger 1 · 9 local candidates, 0 release approvals · 6.974 s · 5,486,317 bytes. Reworked the dark glass panel and verified blue facets against the ornament, lattice and paisley designs. See `Stage5/Review/L7.4a14/report.json` and `sheet.png`.

**L7.4a15** — f50030167c5e · ledger 1 · 10 local candidates, 0 release approvals · 7.703 s · 7,297,941 bytes. Inspected stacked waves, radial ink, graphic dots and repeated border spacing. See `Stage5/Review/L7.4a15/report.json` and `sheet.png`.

**L7.5a** — Ran `launch_replay.py` in four clean offline profiles. All 80 additional brushes activated by asset reference and changed at least 334 channel values on a pressure ramp. All 160 canvas undos were pixel exact and the indexes were unchanged. Blender logged an object mode warning during editor setup, so the test specifically checks the resulting brush name and packed tip before each stroke. Reports and stroke cards in `Stage5/BrushReview`.

**L6.1** — Factory offline f50030167c5e with checkout scripts. remote_metadata.py validated the same top-level JSON with the native v1 parser and an optional Gu companion link, refused unsupported hosts and dangerous URL forms, checked cache scoping and effective offline denial. [Compatibility review](materials/ONLINE.md) records missing atomic pack behavior, cache boundaries and reuse before implementing transfers. No contact or registration on startup.

**L6.2** — Reviewed current first-party Poly Haven API terms and license and ambientCG v3, assets, overview and license. [Dated evidence](materials/ONLINE.md) includes seven direct references, credit conditions and unresolved cache and preview permissions. Checked both records and link counts. Neither adapter is enabled. No third-party fixtures copied.

**L7.5b** — `launch_packs.py` matched all 850 additional IDs, briefs, kinds, versions and native digests to the local work orders. Clean offline inspections and ZIP verification passed for all four independent archives at `Stage5/Packs`. Industrial has 237 candidates and 222,399,507 archive bytes, Nature 213 and 250,427,559, Character 209 and 208,187,592, Stylized 191 and 173,532,676. None approved for distribution.

**L6.3** — Factory offline f50030167c5e, checkout scripts. remote_adapter.py used two generated original copper packs and in-memory HTTP fixtures. Case-independent search, one resolution only, PNG and verified ZIP, throttling, timeouts, HTTP 429 Retry-After, changed digest and same-version refusal passed. remote_metadata.py also passed. Network remains disabled except for explicit user actions. No third-party service accessed.

**L8.3a** — `launch_sheets.py` reopened the 970 native previews in clean offline Blender, verified every 256 px digest and visible pixel range and produced full contact sheets, compact indexes and title/cell maps in `Stage5/Sheets`. Inspected all five indexes. Fine pale marks are easier to distinguish at detail size. Filter gradients and isolated steel swatches warranted a separate similarity review. No missing or blank previews.

**L7.5** — `launch_install.py` installed each of the five ZIPs alone, applied a procedural material, removed the temporary installation and reevaluated the copy. `launch_compare.py` checked all 120 catalog registration orders and dependency closure. Median full registration was 30.5 ms after validation. All 970 IDs, native payloads and native thumbnail digests were distinct. No dependency pins needed changes. Reviewed 22 neighboring pairs in seven groups in [comparison notes](../../tools/painting/library/studies/CROSS_PACK.md). Candidate status only.

**L8.1** — `launch_report.py` generated `Stage5/ReleaseCandidate/Inventory.md` and `inventory.json`. 970 distinct local candidates match the 12 category allocations, with 934 originals, 36 pre-existing items and no external or community sources. All 507,201,833 native bytes verified, every minimum version is 5.3.1, no missing previews and zero unresolved dependencies. All 970 lack approved rights and review evidence. Six local revisions differ from the review ledger. The native schema only admits local packs. Approved count 0, release shortfall 970.

**L6.4** — Factory f50030167c5e, checkout scripts. remote_download.py exercised truncated response, If-Range ETag resume with HTTP 206, insufficient download and unpack space, mismatched type, manifest, archive, revision change and cancellation. Offline adapter and browser regressions passed. delivery_live.py -- hosted Stage5/Delivery used isolated online mode and a loopback-only generated fixture. Refresh, one selected preview, cancel, download and local installation passed at 1×/1.25×. Reviewed hosted-1.25.png. Hashes provide integrity, not origin authentication. Use only a trusted library. No production host tested.

**L9.2** — `growth.py` and `test_growth.py` passed three tests for the five cumulative totals, fixed offline footprint, monotone pack/category counts, exact mature allocation, subtraction once per released ID and refusal to overwrite the previous snapshot. `allocation-v1.csv` records zero released IDs. Future production remains gated on closing release gaps and rerunning L7 and L8.

**L9.3** — `launch_regress.py` reopened the 216 pinned sources using the only supported Designer graph schema. The rebuilt 1,024 px PNGs matched all 216 stored detail digests exactly, including the six earlier Core graphs. Rechecked output sets, required maps, presets and parameter probes. Regression renders and per-source pins are in `Stage5/Regression`. Added a compatibility register and explicit retirement rules. No currently deprecated sources.

**L8.2a** — `launch_migrate.py` repaired a deliberately broken pilot, retained the edited copy and private recipe, upgraded real Core v1 to v2, rolled back by retiring and reinstalling v1 and restored v2 from ZIP. Installed all five archives in one clean library in a mixed order. All 970 IDs were searchable. Packed, discarded the installation and opened `Stage5/Install/Migration.blend` in a new offline factory process. The pilot and five embedded procedural sources remained editable and output finite color. Reports in `Stage5/Install`.

**L9.4** — `launch_storage.py` measured 507,201,833 unique native bytes, 886 distinct embedded images, no repeated image digests or reused dependency pins and offline ZIP install times of 9.94–17.82 s. Actual local metadata indexing took 25.06 ms and median warm search 0.38 ms. Synthetic medians for the four future review gates were 0.90, 1.78, 2.97 and 4.44 ms. `Stage5/Storage.json` proposes resolution buckets per theme. Every current pack fits the provisional 256 MiB review threshold. New content still needs a measured review at each gate.

**L6.5** — Factory f50030167c5e with checkout scripts in isolated profiles. delivery_live.py -- hosted Stage5/Delivery installed through a loopback fixture, shut down the provider and verified a failed refresh kept the installed revision, query and cached listing. delivery_live.py -- cached Stage5/Delivery denied offline access while rendering metadata age, thumbnail and local import controls without adding a single local item. Tested at 1×/1.25×. See hosted-unavailable.png, cached-1.25.png and [Material Library](materials/LIBRARY.md).

**L7.1** — Industrial work orders and cutouts account for all 237 candidates. Reopened the eight-source compressor and inspection lamp scene. `launch_probe.py` verified both original engine renders, a clean enamel variant, live wear and the panel normal path. Hiding wear changed mean color by 0.103 and removing bump changed the close render by 0.0148. Inspected the nickel relief and undamaged tool. See `Stage5/Examples` and `Stage5/Probes`.

**L6.6** — remote_lifecycle.py passed twice in f50030167c5e with checkout scripts. A disposable online factory process connected only to an ephemeral 127.0.0.1 fixture. Installed v1, edited roughness, saved, refused stale selection, upgraded to v2 and withdrew the listing. Only two ZIPs transferred. Discovery became empty, installed v2 remained usable at roughness .5, saved v1 reopened with the local .125 edit after server shutdown. [Replacement and repair](materials/ONLINE.md) documented. No external publication.

**L8.3** — launch_examples.py -- Stage5 used 26 catalog IDs on a chipped compressor with handheld lamp, moss wall, courier dragon with a two-tile satchel and a gilded flask. Both renderers wrote 912 × 752 views, all four packed stacks reopened. Full-size inspection revealed discontinuous flask panels. Preserving the continuous spherical UVs removed the artifact in the fresh render. Native thumbnail review, near neighbors and graph rebuilds are under L8.3a, L7.5 and L9.3.

**L7.2** — All 213 Nature candidates and both demonstration renders verified. Reopened the wall and slate stacks. Disabling growth or water changed peak color by 0.138 and 0.125 respectively. Inspected sandstone at one, three and eight repeats in perspective from 7, 11 and 17 units, including fine distant bands. See `Stage5/Probes/nature.json` and the three distance renders.

**L7.3** — Reopened the 209-candidate Character example in an offline profile, verified six source IDs and both renderer outputs. The two stitched pouch tiles 1001 and 1003 retained the same 288 painted pixels with correct gap at the UV wrap. Checked surface variation on the satchel and creature, inspected the raised pose, measured the head at frames 1, 24 and 48 and confirmed a return to rest. See `Stage5/Probes/character.json`.

**L7.4** — Verified the 191 Stylized candidates, both example renders and seven referenced assets. Reopened the corrected UVs and inspected the flask lit, unlit with baked directional and edge accents, and unlit with those layers hidden. The changes measured 0.0188 and 0.0125 mean absolute RGB. The moon retained its separate emission input. See `Stage5/Probes/stylized-{lit,baked,neutral}.png`.

**L8.2b** — remote_install.py passed with factory db331e0ce8e0 and checkout scripts. Generated demo installed in 2.80 s. Repeated with real Stage5/Packs/stylized.zip in an isolated profile using a loopback-only server. One explicit 173,532,676-byte archive request installed all 191 IDs in 30.36 s. No thumbnail or startup requests. A separate offline factory process re-registered the local pack and found all 191 IDs with the host shut down. See Stage5/Install/Hosted.json. No external service or publication.

**L8.2** — Combined gate for L8.2a and L8.2b. Checked Stage5/Install/Migration.json and Hosted.json against SHA-256 of Migration.blend and Packs/stylized.zip, both offline reopen flags and exactly one ZIP request. The five per-pack reports in migration order contain 970 IDs, all unique, including every pilot ID. The 191-item Stylized offline report matches the independent loopback installation. [Repeat procedure](materials/ONLINE.md). No public deployment.

**L8.4** — `launch_freeze.py freeze` and a separate `verify` passed against all five exact archives and the supporting evidence. `Stage5/ReleaseCandidate/Freeze/Checksums.json` SHA-256 `379ffd4fe85ebde41c02912c24f6f02b0629ff8ca568dfe07605149c4b197c15`. All 29 library unit tests passed, including changed or missing evidence and overwrite refusal. The [collection guide](materials/LAUNCH.md) links the [build recipe](../../tools/painting/library/studies/REBUILD.md). Frozen for internal review only. No public release, no inferred permissions and no uploads.

**L8.4a** — The six pilot records were authored in Stage 2 as revision 1 and rebuilt in Stage 3 as revision 2. Stage 4 retained the exact revision 2 payloads. Recorded their local source and authoring transitions through revision 2, with no permission or release approval inferred. `pilot_revisions.py`, `launch_freeze.py verify` and all 30 unit tests passed, including rejection of payload, status and approval changes. `Stage5/ReleaseCandidate/RevisionAudit.json` supplements the unmodified historical freeze. All 970 ledger revisions now match and the original checksum remains valid.

**L9.1a** — `search_review.py` indexed all 970 candidates from the five local packs and ran 24 scripted queries, eight with no matches. [Search notes](materials/LAUNCH.md#search-and-voluntary-feedback) record wording, type filters, false-positive groups and voluntary prompts. Full results are in `Stage5/SearchReview.json`. No user activity was collected. The parent L9.1 review remains open pending voluntary artist feedback. No allocation changed.

**L9.1b** — `browser_test.py` passed on 90310ea9631b, including partial words, filters, punctuation, accents, CJK titles, IDs, previews and shelf state. All 30 library tests passed. Repeated 24 scripted probes with unchanged pack indexes. Empty results fell from eight to five. Freckles, edge wear and plaid found one intended result each. Dust narrowed from 245 to 10 and rain from 12 to 5. The other 19 queries retained the same counts and top results. Synthetic median at 7,600 entries was 5.48 ms. See `Stage5/SearchReviewPrefix.json`. L9.1 still awaits voluntary feedback.
