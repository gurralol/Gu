# SPDX-License-Identifier: GPL-2.0-or-later
"""Reconcile the six pilot-to-Core revisions against the immutable local snapshot."""
from copy import deepcopy
import json
from pathlib import Path
import sys

from ledger import load_assets
from launch_report import pack, report

REVISED = {'offline-' + kind + '-001' for kind in ('base', 'brush', 'generator', 'mask', 'smart', 'grunge')}


def reconcile(frozen, current):
    """Only historical ledger changes for six already authored, still blocked entries are permitted."""
    expected = deepcopy(frozen)
    for uid in REVISED:
        old, new = expected['items'][uid], current['items'][uid]
        if (old['version'] != 2 or old['ledger'] != 'proposed' or new['ledger'] != 'authored' or
                'review ledger revision differs from local revision' not in old['blockers'] or
                'review ledger revision differs from local revision' in new['blockers'] or
                not {'awaiting review', 'local-only native schema'} <= set(new['blockers'])):
            raise ValueError(f"{uid} does not match the pilot correction")
        old.update(ledger=new['ledger'], blockers=new['blockers'])
    expected['groups']['ledger'] = current['groups']['ledger']
    expected['blockers'] = current['blockers']
    if current != expected:
        raise ValueError("Unexpected change outside the six review records")


def audit(root, current):
    def index(path):
        data = pack.validate_pack(root.parent / path)
        return {it['id']: it for it in data['items']}
    pilot = index('Stage2/Pilot')
    previous = index('Stage3/Core')
    newest = index('Stage4/Core')
    if set(pilot) != REVISED:
        raise ValueError("Unexpected pilot IDs")
    assets = load_assets()
    changes = {}
    for uid in sorted(REVISED):
        old, item = pilot[uid], newest[uid]
        entry = assets[uid]
        if (old['version'] != 1 or item['version'] != 2 or item != previous[uid] or
                old['sha256'] == item['sha256'] or current['items'][uid]['sha256'] != item['sha256'] or
                int(entry['revision']) != item['version'] or entry['source'] != item['source']['record']):
            raise ValueError(f"{uid} pilot history differs from the native records")
        changes[uid] = dict(pilot_sha256=old['sha256'], core_sha256=item['sha256'], revision=item['version'],
                            status=entry['status'], source=entry['source'])
    return changes


if __name__ == '__main__':
    root = Path(sys.argv[1]).resolve()
    target = root / 'ReleaseCandidate'
    frozen = json.loads((target / 'Freeze/Manifest.json').read_text())
    current = report(root)
    if frozen != current:
        reconcile(frozen, current)
    changes = audit(root, current)
    result = dict(reconciled=changes, approved=current['approved'], shortfall=current['shortfall'],
                  blockers=current['blockers'], freeze=pack.file_digest(target / 'Freeze/Checksums.json'))
    (target / 'RevisionAudit.json').write_text(json.dumps(result, indent=2))
    print("PASS", len(changes), "reconciled pilot revisions,", current['approved'], "release approvals")
