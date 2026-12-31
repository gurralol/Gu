# SPDX-License-Identifier: GPL-2.0-or-later
"""Versioned cumulative planning quotas. Assign stable IDs only after recording new briefs."""
from collections import Counter
import csv
from pathlib import Path
import sys

from ledger import HERE, PACKS, KINDS, load_assets, read_rows
from review import validate_history
from sources import approved_assets, register

GATES = (970, 1500, 3000, 5000, 7600)
MATURE = dict(base=1000, procedural=500, smart=500, mask=200, generator=150, brush=500,
              stamp=2000, grunge=1000, decal=1000, filter=150, pattern=500, environment=100)
VERSION = 1


def split(count, weights):
    total = sum(weights.values())
    if not total or count < 0:
        raise ValueError("Check allocation weights")
    units = {key: count * w // total for key, w in weights.items()}
    ranked = sorted(weights, key=lambda key: (-((count * weights[key]) % total), key))
    for key in ranked[:count-sum(units.values())]:
        units[key] += 1
    return units


def plan(assets):
    baseline = Counter((a['pack'], a['kind']) for a in assets.values())
    if baseline.total() != GATES[0] or set(MATURE) != set(KINDS) or sum(MATURE.values()) != GATES[-1]:
        raise ValueError("Version 1 requires the launch ledger and its approved category targets")
    quota = baseline.copy()
    yield GATES[0], quota.copy()
    for gate in GATES[1:]:
        capacity = {k: MATURE[k] - sum(quota[p, k] for p in PACKS) for k in KINDS}
        for kind, add in split(gate - quota.total(), capacity).items():
            for pack, n in split(add, {p: baseline[p, kind] for p in PACKS if p != 'offline'}).items():
                quota[pack, kind] += n
        yield gate, quota.copy()


def rows(baseline, released):
    filled = Counter((a['pack'], a['kind']) for a in released.values())
    if any(key[0] not in PACKS or key[1] not in KINDS for key in filled):
        raise ValueError("Revise the allocation before using new packs or types")
    previous = Counter()
    for gate, counts in plan(baseline):
        for (pack, kind), total in sorted(counts.items()):
            done = filled[pack, kind]
            yield (VERSION, gate, pack, kind, total, total - previous[pack, kind],
                   min(total, done), max(0, total - done))
        previous = counts


def generate(path):
    assets = load_assets()
    validate_history(assets, read_rows(HERE / 'history.tsv', delimiter='\t'))
    rights = register(read_rows(HERE / 'sources.tsv', delimiter='\t'))
    released = {uid: row for uid, row in approved_assets(assets, rights).items() if row['status'] == 'released'}
    with path.open('x', newline='', encoding='utf-8') as file:
        writer = csv.writer(file, lineterminator='\n')
        writer.writerow(['version', 'gate', 'pack', 'type', 'target', 'planned_step', 'released', 'remaining'])
        writer.writerows(rows(assets, released))


if __name__ == '__main__':
    generate(Path(sys.argv[1]))
