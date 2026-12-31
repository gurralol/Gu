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
