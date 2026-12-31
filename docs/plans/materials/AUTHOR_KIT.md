# Material Library author kit

Build and review an editable local asset with this branch's installed Blender.
The [example source](../../../tools/painting/library/author.py) creates **Glacial Enamel**
with an adjustable grain, roughness and two presets. A built copy is available
at `~/Documents/ChatGPT/BlendPhys/Materials/Stage4/AuthorKit`.

## Start with the example

Run in Bash from the source checkout. These commands create two independent
directories and run each check in a new offline factory process.

```bash
work=$(mktemp -d)
blender=(../build_gu/bin/blender -b --factory-startup --offline-mode --disable-autoexec -t 4 -noaudio --python-exit-code 1)
kit=("${blender[@]}" -P tools/painting/library/author.py --)
"${kit[@]}" example "$work/First" --author 'Example Studio'
"${kit[@]}" revise "$work/First" "$work/Second" --title 'Matte Enamel' \
    --tags 'enamel,matte' --set Grain=12 --set Roughness=.68
"${kit[@]}" validate "$work/Second"
```

The report must say `valid` and include `enamel`, both presets and the range
checks. A failure exits nonzero. Use a new destination for every revision.
Change an input name to a stable control ID if two controls share a label.
The metadata editor also accepts `--catalog`, `--description`, `--record`,
`--author` and `--license`. Only enter license terms supported by evidence.

## Author a new graph

Open **Material Designer** in a Node Editor and create a graph. Connect one
Material Output per channel, for example `color`, `height` and `roughness`.
Expose each useful input, including a descriptive name, practical limits and
a default within its range. A filter needs **Source Image** wired into its
color output. Mesh Map nodes declare required roles. The publisher evaluates
these against synthetic geometry and bundles a reference view. Applying the
graph reads the actual target maps.

Use **Publish Local Asset** in search or the publish button in the Material
Library. Choose a type and source. Review the proposed outputs and required
bakes. Use a stable asset ID and a new version. Set the destination to a parent
directory. The tool creates an `asset-id-vN` folder, rejects conflicting files
and can register the new folder as a local library. A folder or smart mask
can exclude local paint or freeze it in the revision.

For the Mesh Generator template choose **Mask Graph**. Applying it attaches
an editable mask to the active layer. For the Brush Alpha template choose
**Brush Alpha Graph**. Applying it evaluates a new packed mask texture for
the current Draw brush. Use **Open in Designer** to edit the graph. The
**Brush** entry publishes a Blender brush with its settings and packed tip.
Changing the source in the dialog selects that source's revision or creates
a fresh ID for an unpublished item. Check the ID before publishing.

For an interactive review, register the resulting folder in **Material Library**
and choose **Open in Designer**. Change a parameter and regenerate. Compare
the source, thumbnail and painted mesh. Use the [review scene script](../../../tools/painting/library/review_scene.py)
for repeatable camera, scale and lighting references.

```bash
"${blender[@]}" -P tools/painting/library/review_scene.py -- "$work/Scenes"
```

## Revision and migration

Retain the original directory. For an editable graph, open its local copy,
preserve existing parameter IDs, change defaults or outputs and publish a
higher version under the same asset ID. The command-line `revise` action
migrates a one-graph pack, including its embedded sources and presets.
For another native asset type use the matching publishing action. Unsupported
schemas require the older compatible application to open the source and a
new export. Editing a manifest in place invalidates its checksums.

Copies stay independent. Enable **Track Versions** on the local graph and
select a newer revision in the browser to **Review Update**. Inspect the
new thumbnail and changed inputs. Reset conflicting values only if intended.
**Previous** reopens the prior local definition. Existing paint layers retain
the definition used when applied.

## Before submitting

- [ ] Verify title, immutable ID, revision, tags, catalog, author and source records.
- [ ] Document ownership and permissions for every input and preview in the
      [source register](../../../tools/painting/library/sources.tsv).
- [ ] Check defaults, extremes, random combinations, presets and each required bake.
- [ ] Inspect the native shelf icon, detail preview, repeated seams and lighting.
- [ ] Reopen on another profile, modify a control, then test offline without the source.
- [ ] Retain the validator output and review images with the revision.
- [ ] Follow the [independent review process](../../../tools/painting/library/README.md)
      before any separate distribution decision. Validation grants no release approval.
