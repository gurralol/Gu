# SPDX-License-Identifier: GPL-2.0-or-later
import tempfile
import unittest
from pathlib import Path

import ledger


class LedgerTest(unittest.TestCase):
    def test_plan_matches_launch_allocation(self):
        plan = (ledger.HERE.parents[2] / 'docs/plans/MATERIAL_LIBRARY_PLAN.md').read_text(encoding='utf-8')
        table = plan.split('| Primary type |')[1].split('| **Total**')[0].splitlines()[2:]
        self.assertEqual(len(table), len(ledger.KINDS))
        assets = ledger.active_assets(ledger.load_assets())
        for kind, line in zip(ledger.KINDS, table):
            quotas = [int(n) for n in line.split('|')[2:8]]
            counts = [sum(a['kind'] == kind and a['pack'] == pack for a in assets.values())
                      for pack in ledger.PACKS]
            self.assertEqual(counts + [sum(counts)], quotas)
        self.assertEqual(len(assets), 970)
        self.assertEqual(len({(a['kind'], a['brief'].casefold()) for a in assets.values()}), len(assets))

    def test_unique_approval(self):
        assets = ledger.active_assets(ledger.load_assets())
        uid = next(iter(assets))
        self.assertEqual(list(ledger.progress(assets, [uid, uid]))[-1], ('Total', 970, 1, 969))
        with self.assertRaises(ValueError):
            list(ledger.progress(assets, ['unknown']))

    def test_invalid_rows(self):
        header, first, *_ = (ledger.HERE / 'ledger.csv').read_text(encoding='utf-8').splitlines()
        with tempfile.TemporaryDirectory() as directory:
            test = Path(directory) / 'invalid.csv'
            for invalid in (first, 'short', first.replace('offline,', 'unknown,')):
                test.write_text(f'{header}\n{first}\n{invalid}\n', encoding='utf-8')
                with self.assertRaises(ValueError):
                    ledger.load_assets(test)
