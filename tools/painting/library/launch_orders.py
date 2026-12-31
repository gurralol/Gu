# SPDX-License-Identifier: GPL-2.0-or-later
"""Work orders for locally authored launch assets. Cutout and stamp orders run separately."""
import csv
from collections import Counter
from pathlib import Path

HERE = Path(__file__).parent
PACKS = ('industrial', 'nature', 'character', 'stylized')
# The initial ten cover every assigned type before building the rest.
KINDS = ('base', 'procedural', 'smart', 'mask', 'generator', 'brush', 'grunge', 'filter', 'pattern', 'environment')


def rows():
    with (HERE/'ledger.csv').open(encoding='utf-8', newline='') as csvfile:
        return list(csv.DictReader(csvfile))


def batches(series):
    """Split consecutive briefs into balanced groups, keeping any tail large enough for review."""
    n = (len(series) + 9) // 10
    for i in range(n):
        yield series[i*len(series)//n:(i+1)*len(series)//n]


def orders():
    ledger = rows()
    result = {}
    for number, name in enumerate(PACKS, 1):
        keys = {kind: [r for r in ledger if r['pack'] == name and r['kind'] == kind] for kind in KINDS}
        queue = [[rows.pop(0) for rows in keys.values()]]
        # Include the 3–4 lighting references with the last fixed-surface studies.
        keys['base'] += keys.pop('environment')
        for series in keys.values():
            queue.extend(batches(series))
        for i, batch in enumerate(queue, 1):
            if not 5 <= len(batch) <= 10:
                raise ValueError(f"{name} order {i} has {len(batch)} items")
            result[f'L7.{number}a{i:02}'] = batch
    expected = Counter(row['id'] for row in ledger if row['pack'] in PACKS and row['kind'] in KINDS)
    actual = Counter(row['id'] for batch in result.values() for row in batch)
    if actual != expected or set(actual.values()) != {1}:
        raise ValueError("Check missing or repeated work order IDs")
    return result


def line(key, batch):
    if key.endswith('a01'):
        detail = "review one prototype for each of the ten source types"
    else:
        def span(kind):
            ids = [row['id'][-3:] for row in batch if row['kind'] == kind]
            return f"{kind} {ids[0]}–{ids[-1]}" if len(ids) > 1 else f"{kind} {ids[0]}"
        detail = ', '.join(map(span, dict.fromkeys(row['kind'] for row in batch)))
    return f"- [ ] **{key}** {batch[0]['pack'].title()} · {detail} ({len(batch)})."


if __name__ == '__main__':
    work = orders()
    print(len(work), 'orders', sum(map(len, work.values())), 'items')
    for key, batch in work.items():
        print(line(key, batch))
