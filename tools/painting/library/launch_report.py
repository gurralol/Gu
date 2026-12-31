# SPDX-License-Identifier: GPL-2.0-or-later
"""Produce a local candidate report. This tool cannot approve or publish assets."""
from collections import Counter
import json
from pathlib import Path
import sys
import zipfile

from ledger import HERE, PACKS, read_rows, load_assets
from review import validate_history
from sources import release_blockers, register

sys.path.insert(0, str(HERE.parents[2] / 'scripts/startup/bl_operators'))
import material_pack as pack


def sources(root):
    for name in PACKS:
        folder = root.parent / 'Stage4' / 'Core' if name == 'offline' else root / 'Packs' / name
        yield name, folder


def report(root):
    ledger = load_assets()
    validate_history(ledger, read_rows(HERE / 'history.tsv', delimiter='\t'))
    rights = register(read_rows(HERE / 'sources.tsv', delimiter='\t'))
    items, inventory, archives, payloads = [], {}, {}, set()
    for name, folder in sources(root):
        data = pack.validate_pack(folder)
        items.extend(data['items'])
        archive = folder.with_suffix('.zip')
        sheets = json.loads((root / 'Sheets' / (name + '.json')).read_text())
        verified = json.loads((root / 'Install' / (name + '.json')).read_text())
        sha = pack.file_digest(archive)
        if sha != verified['sha256']:
            raise ValueError(f"{archive.name} changed after the standalone install")
        with zipfile.ZipFile(archive) as source:
            if source.read('pack.json') != (folder / 'pack.json').read_bytes():
                raise ValueError("Archive index mismatch")
        index = {r['id']: r for r in json.loads((folder / 'pack.json').read_text())['items']}
        archives[name] = dict(id=data['id'], version=data['version'], index=pack.file_digest(folder / 'pack.json'),
                              path=archive.relative_to(root.parent).as_posix(), sha256=sha, count=len(index),
                              bytes=archive.stat().st_size, installed=sum(
                                  p.stat().st_size for p in folder.rglob('*') if p.is_file()))
        for it in data['items']:
            uid = it['id']
            if uid in inventory or it['sha256'] in payloads:
                raise ValueError("Duplicate ID or payload")
            row = ledger[uid]
            if (row['pack'], row['kind']) != (name, it['kind']):
                raise ValueError("Ledger classification mismatch")
            payloads.add(it['sha256'])
            missing = []
            if not it['preview'].get('sha256') or sheets.get(uid, {}).get('sha256') != it['preview']['sha256']:
                missing.append('native')
            if not it['preview'].get('detail'):
                missing.append('detail')
            blockers = list(release_blockers(row, rights))
            if it['review']['status'] != 'approved':
                blockers.append("local-only native schema")
            if int(row['revision']) != it['version']:
                blockers.append("review ledger revision differs from local revision")
            if missing:
                blockers.append("incomplete preview evidence")
            inventory[uid] = dict(**index[uid], pack=name, kind=it['kind'], style=it['style'], title=it['title'],
                                  origin=it['source']['origin'], record=it['source']['record'],
                                  license=it['source']['license'] or 'Unspecified', credit=it['source']['credit'],
                                  minimum='.'.join(map(str, it['minimum'])), preview=it['preview']['sha256'],
                                  review=it['review']['status'], ledger=row['status'], blockers=blockers,
                                  missing=missing, dependencies=it['dependencies'])
    pack.validate_items(items)
    missing_ids = sorted(ledger.keys() - inventory.keys())
    approved = sum(not it['blockers'] for it in inventory.values())
    groups = {}
    for key in ('kind', 'pack', 'style', 'origin', 'license', 'minimum', 'review', 'ledger'):
        section = {}
        for record in inventory.values():
            group = section.setdefault(record[key], dict(count=0, bytes=0, approved=0, missing=0))
            group['count'] += 1
            group['bytes'] += record['bytes']
            group['approved'] += int(not record['blockers'])
            group['missing'] += int(bool(record['missing']))
        groups[key] = section
    return dict(schema=1, target=len(ledger), candidates=len(inventory), approved=approved,
                shortfall=len(ledger) - approved, unresolved_dependencies=0, missing_ids=missing_ids,
                blockers=dict(Counter(reason for it in inventory.values() for reason in it['blockers'])),
                archives=archives, groups=groups, items=inventory)


def write(root):
    data = report(root)
    target = root / 'ReleaseCandidate'
    if (target / "Freeze").exists():
        raise ValueError("Choose a fresh candidate directory. The inventory is frozen")
    target.mkdir(exist_ok=True)
    (target / 'inventory.json').write_text(json.dumps(data, indent=2, sort_keys=True))
    lines = ["# Local candidate inventory", "",
             f"{data['candidates']} unique candidates, {data['approved']} approved, "
             f"{data['shortfall']} short of the release target. No unresolved dependencies.",
             "", "Distribution is blocked pending independent review, provenance and permissions.",
             "Counts reflect native assets. Byte counts exclude previews and manifests.",
             "No externally licensed or community contributions are included." if not (
                 {'third_party', 'community'} & data['groups']['origin'].keys()) else ""]
    for key, rows in data['groups'].items():
        lines.extend(("", "## " + key.title(), "", "| Group | Candidates | Native bytes | Approved | Missing previews |",
                      "| --- | ---: | ---: | ---: | ---: |"))
        for title, row in sorted(rows.items()):
            lines.append(f"| {title} | {row['count']} | {row['bytes']:,} | {row['approved']} | {row['missing']} |")
    lines.extend(("", "## Open checks", "", "An item can have several blockers.", ""))
    lines.extend(f"- {reason} ({count})" for reason, count in sorted(data['blockers'].items()))
    (target / 'Inventory.md').write_text('\n'.join(lines) + '\n')
    print("CANDIDATES", data['candidates'], "APPROVED", data['approved'], "SHORT", data['shortfall'])


if __name__ == '__main__':
    write(Path(sys.argv[1]).resolve())
