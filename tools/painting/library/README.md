# Material library ledger

Run from the checkout with Python 3. No Blender session or network is required.

```sh
python3 tools/painting/library/ledger.py
python3 tools/painting/library/ledger.py --search 'metal wear'
python3 -m unittest discover -s tools/painting/library
```

Each row of `ledger.csv` describes a planned asset. Keep the assigned ID even
when renaming or moving it. Leave unknown hours and byte counts empty. Pack and type
counts follow the [library plan](../../../docs/plans/MATERIAL_LIBRARY_PLAN.md).
Use [the naming guide](NAMING.md) when refining working titles.

For a status change, append a tab-separated row to `history.tsv` and update the
corresponding ledger row in the same commit. Record the ID, revision, new status,
responsible person, reason and evidence location. Keep entries in chronological
order and retain earlier reviews. Use the reporting command to validate the change.

1. Begin at `proposed`, revision 1. No log entry is required yet.
2. Record `sourced` when inputs are identified, then `authored` when artwork is ready.
3. Attach test evidence for `validated`, visual review evidence for `reviewed` and
   the final pack manifest for `released`. Only reviewed and released IDs count as approved.
4. Send changed work back to `needs_revision`. Increment the revision on returning
   to `sourced`, then repeat authoring and both checks. This includes changed dependencies.
5. Use `rejected` before release or `retired` after release to end work on an ID.
   Give a replacement its own ID and retain the history of the old one.

## Provenance and release eligibility

Add a row to `sources.tsv` per source revision. Use `original`, `existing`,
`third_party` or `community` as the origin. Enter a repository path, upstream URL
or submission record, creator, ISO acquisition date, license, credit line and
reviewed evidence location. Keep uncertain fields empty. Set each permission
independently to `allowed`, `denied` or `pending`. Never infer a grant from the
origin. Review the evidence manually before setting a permission to allowed.

List every source ID in the ledger's source field, separated by a vertical bar.
Include embedded resources and preview inputs. Run `python3 tools/painting/library/ledger.py
--check offline-brush-001` to see why an item is held. A nonzero exit means blocked.
Use `sources.approved_assets` for the editable pack input list. It requires completed
review, cleared blockers, provenance and all four permissions for every source.
The two initial Gu records are pending review. Local inventory and release eligibility
are separate. The later dependency collector must also check this list against the
actual contents of each file.

## Stage 2 local packs

The pilot uses self-contained pack directories. Each item lives under
`assets/<id>/` as `asset.blend` plus `manifest.json`. The top level holds
`pack.json` and Blender's native catalog. All dependencies referenced by ID
must be pinned to a version and digest in the same pack. Build in an empty
working directory. Use a separate, existing directory for installed revisions.

Inside Blender's Python console, with a local material active, a minimal test is

```python
from pathlib import Path
import tempfile
from bl_operators import material_pack
store = Path(tempfile.mkdtemp())
source = store / "working"
item = material_pack.write_asset(source, "steel", "base", bpy.context.object.active_material, "Studio/Steel")
report = material_pack.build_pack(source, uid="studio", version=1)
active = material_pack.install(source, store)
print(active, report["counts"], report["payload_bytes"])
```

Register the returned revision directory through the folder beside Material
Assets. Material Paint inspects contents before registering a pack. Use
`material_pack.current("studio", store)` to check the active revision.
`repair(source, store)` requires the original pack digest and returns a fresh
directory. To upgrade, build a higher version with the same pack ID and install
it. Update the path in Blender's Asset Libraries after changing revisions.
`remove("studio", store)` deactivates the installation and returns its previous
path. It retains files needed by older projects. Remove the matching preference
separately. These transactions never rewrite the user's saved preferences.

Inspection checks a private copy during installation. A separate offline
Blender process checks the native IDs with automatic scripts disabled. The
pilot rejects loose files, links, unsupported data types, script nodes and
drivers. It only supports local directories. The current caps are 10,000
items, 4 GiB per pack and 8 MiB per metadata file. Use trusted sources.
Checksums detect file changes and do not establish authorship.

## Pilot revisions

The six Stage 2 pilot items were rebuilt as revision 2 in Stage 3. Stage 4
kept these exact payloads. The ledger now records that history through local
authoring. The five original items reference the Core builder and the existing
brush retains its Gu brush source record. No source was granted permission.

The initial Stage 5 freeze predates these history entries. Run
`python3 tools/painting/library/pilot_revisions.py "$stage5"` from the checkout
root to compare the pilot and both Core manifests and generate
`ReleaseCandidate/RevisionAudit.json`. The audit supplements the historical
inventory without replacing any frozen file. Verification checks the historical
manifest first and rejects any changes to the candidate payloads or approvals.
