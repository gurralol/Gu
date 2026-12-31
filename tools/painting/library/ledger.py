# SPDX-License-Identifier: GPL-2.0-or-later
"""Report the planned material catalog by unique asset ID. Uses only Python's standard library."""
import argparse
from collections import Counter
import csv
from math import isfinite
from pathlib import Path

from review import validate_history
from sources import approved_assets, register, release_blockers
from vocabulary import matches

HERE = Path(__file__).resolve().parent
PACKS = ('offline', 'industrial', 'nature', 'character', 'stylized')
KINDS = ('base', 'procedural', 'smart', 'mask', 'generator', 'brush',
         'stamp', 'grunge', 'decal', 'filter', 'pattern', 'environment')


def read_rows(path, delimiter=","):
    with path.open(encoding='utf-8', newline='') as file:
        for index, row in enumerate(csv.DictReader(file, delimiter=delimiter), 2):
            if None in row or None in row.values():
                raise ValueError(f"{path}:{index} incomplete or extra fields")
            yield row


def load_assets(path=HERE / 'ledger.csv'):
    assets = {}
    for row in read_rows(path):
        uid = row['id']
        if not uid.strip() or uid in assets:
            raise ValueError(f"Missing or duplicate ID {uid!r}")
        if row['pack'] not in PACKS or row['kind'] not in KINDS or not row['brief'].strip():
            raise ValueError(f"{uid}: invalid pack, type or brief")
        if int(row['revision']) < 1 or int(row['bytes'] or '0') < 0:
            raise ValueError(f"{uid}: invalid revision or size")
        for field in ('estimate_hours', 'author_hours', 'review_hours'):
            value = float(row[field] or '0')
            if not isfinite(value) or value < 0:
                raise ValueError(f"{uid}: invalid {field}")
        assets[uid] = row
    if not assets:
        raise ValueError("Empty asset ledger")
    return assets


def active_assets(assets):
    return {uid: a for uid, a in assets.items() if a['status'] not in {'retired', 'rejected'}}


def progress(assets, approved):
    approved = set(approved)
    if approved - assets.keys():
        raise ValueError(f"Unknown approved IDs: {sorted(approved - assets.keys())}")
    for field, names in (('pack', PACKS), ('kind', KINDS)):
        targets = Counter(row[field] for row in assets.values())
        accepted = Counter(assets[uid][field] for uid in approved)
        for name in names:
            yield name, targets[name], accepted[name], targets[name] - accepted[name]
    yield 'Total', len(assets), len(approved), len(assets) - len(approved)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--check', metavar='ID', help='Check one item for release')
    mode.add_argument('--search', help='Match title, type or family tags')
    args = parser.parse_args()
    assets = load_assets()
    validate_history(assets, read_rows(HERE / "history.tsv", delimiter="\t"))
    sources = register(read_rows(HERE / 'sources.tsv', delimiter='\t'))
    if args.check is not None:
        if args.check not in assets:
            parser.error(f"Unknown asset {args.check}")
        blockers = list(release_blockers(assets[args.check], sources))
        if blockers:
            raise SystemExit("\n".join(blockers))
        print(args.check, "eligible")
        return
    if args.search is not None:
        for uid, row in assets.items():
            if matches(row['kind'], row['brief'], args.search):
                print(uid, row['brief'], row['status'], sep='\t')
        return
    print(f"{'Group':16}{'Plan':>10}{'Approved':>10}{'Remaining':>12}")
    reviewed = approved_assets(assets, sources)
    for name, count, approved, remaining in progress(active_assets(assets), reviewed):
        print(f"{name:16}{count:10}{approved:10}{remaining:12}")


if __name__ == '__main__':
    main()
