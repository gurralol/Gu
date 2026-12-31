# SPDX-License-Identifier: GPL-2.0-or-later
"""Compare reviewed catalog payloads, native preview signatures, dependencies and registration orders."""
from collections import defaultdict
from itertools import permutations
import json
from pathlib import Path
import sys
import tempfile
import time

import numpy as np
from bl_operators import material_pack as pack
from bl_operators.material_catalog import Catalog

sys.path.insert(0, str(Path(__file__).parent))
from ledger import PACKS
from quality import comparisons


def check(root, core):
    samples, previews, reports, installed = {}, defaultdict(list), {}, []
    for theme in PACKS:
        folder = core if theme == 'offline' else root / 'Packs' / theme
        report = pack.validate_pack(folder)
        reports[folder] = report
        cards = json.loads((root / 'Sheets' / (theme + '.json')).read_text())
        verified = root / 'Install' / (theme + '.json')
        if verified.is_file():
            snapshot = json.loads(verified.read_text())
            assert snapshot['sha256'] == pack.file_digest(folder.with_suffix('.zip'))
            assert snapshot['ids'] == [it['id'] for it in report['items']]
            installed.append(theme)
        with np.load(root / 'Sheets' / (theme + '.npz'), allow_pickle=False) as signatures:
            for item in report['items']:
                uid = item['id']
                assert uid not in samples and cards[uid]['sha256'] == item['preview']['sha256']
                previews[cards[uid]['sha256']].append(uid)
                samples[uid] = dict(digest=item['sha256'], kind=item['kind'], graph=cards[uid]['graph'],
                                    seeds={'native': signatures[uid]})
    pack.validate_items([item for report in reports.values() for item in report['items']])
    review = comparisons(samples)
    review.update(standalone=installed, duplicates=[v for v in previews.values() if len(v) > 1])
    print("CHECK", sorted(review), review['rejected'], review['duplicates'], review['review'], flush=True)
    times = []
    with tempfile.TemporaryDirectory() as work:
        for sequence in permutations(reports):
            start = time.perf_counter()
            index = Catalog(work)
            for folder in sequence:
                index.add(folder, reports[folder])
            rows = index.search('Local')
            assert len(rows) == len(samples) and {e.item['id'] for e in rows} == samples.keys()
            times.append(time.perf_counter() - start)
    review.update(registrations=len(times), registration_seconds_median=float(np.median(times)))
    (root / 'CrossPack.json').write_text(json.dumps(review, indent=2))
    assert not review['rejected'] and not review['duplicates'] and installed == list(PACKS)
    print("PASS", len(samples), "items,", len(times), "orders,", len(review['comparisons']), "pairs to review")


if __name__ == '__main__':
    check(*map(Path, sys.argv[sys.argv.index('--') + 1:]))
