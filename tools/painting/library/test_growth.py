# SPDX-License-Identifier: GPL-2.0-or-later
import tempfile
from pathlib import Path
import unittest

from growth import GATES, MATURE, generate, plan, rows
from ledger import HERE, PACKS, load_assets


class Allocation(unittest.TestCase):
    def test_monotonic(self):
        tables = dict(plan(load_assets()))
        self.assertEqual(list(tables), list(GATES))
        for gate, table in tables.items():
            self.assertEqual(table.total(), gate)
            self.assertEqual(sum(v for (p, _), v in table.items() if p == 'offline'), 120)
        for previous, current in zip(GATES, GATES[1:]):
            self.assertLessEqual(tables[previous], tables[current])
        self.assertEqual({k: sum(table[pack, k] for pack in PACKS) for k in MATURE}, MATURE)

    def test_subtract_by_unique_id(self):
        assets = load_assets()
        revision = dict(assets['nature-base-001'], revision=100)
        table = list(rows(assets, {'nature-base-001': revision}))
        self.assertEqual([r[-2] for r in table if r[2:4] == ('nature', 'base')], [1]*5)
        for gate in GATES:
            self.assertEqual(sum(r[-1] for r in table if r[1] == gate), gate - 1)
        with self.assertRaises(ValueError):
            list(rows(assets, {'fresh': dict(revision, pack='unplanned')}))

    def test_snapshot(self):
        with tempfile.TemporaryDirectory() as work:
            output = Path(work) / 'new.csv'
            generate(output)
            self.assertEqual(output.read_bytes(), (HERE / 'allocation-v1.csv').read_bytes())
            with self.assertRaises(FileExistsError):
                generate(output)
