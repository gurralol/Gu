# SPDX-License-Identifier: GPL-2.0-or-later
import unittest

import ledger
from review import validate_history
from sources import ORIGINS, RIGHTS, approved_assets, register, release_blockers


class SourcesTest(unittest.TestCase):
    def setUp(self):
        self.row = dict(id='coat', origin='original', location='coat.blend', author='Artist',
                        acquired='2026-01-01', license='Example', credit='Artist',
                        evidence='review/coat.txt', **dict.fromkeys(RIGHTS, 'allowed'))
        self.asset = dict(status='reviewed', source='coat', blocker='')

    def test_registered_inputs(self):
        assets = ledger.load_assets()
        validate_history(assets, ledger.read_rows(ledger.HERE / 'history.tsv', delimiter='\t'))
        sources = register(ledger.read_rows(ledger.HERE / 'sources.tsv', delimiter='\t'))
        for uid, asset in assets.items():
            if asset['source']:
                self.assertTrue(set(asset['source'].split('|')) <= sources.keys(), uid)
            if asset['status'] == 'released':
                self.assertFalse(list(release_blockers(asset, sources)), uid)

    def test_origin_does_not_grant_rights(self):
        for origin in ORIGINS:
            for field in RIGHTS:
                for value in ('pending', 'denied'):
                    records = register([dict(self.row, origin=origin, **{field: value})])
                    self.assertFalse(approved_assets({'a': self.asset}, records))

    def test_dependencies(self):
        assets = {'a': dict(self.asset, source='coat|dirt')}
        self.assertFalse(approved_assets(assets, register([self.row])))
        dirt = dict(self.row, id='dirt')
        self.assertEqual(approved_assets(assets, register([self.row, dirt])), assets)
        self.assertFalse(approved_assets(assets, register([self.row, dict(dirt, evidence='')])))

    def test_blocker_or_unreviewed(self):
        for updates in (dict(blocker='Seam'), dict(status='validated'), dict(source='')):
            self.assertFalse(approved_assets({'a': dict(self.asset, **updates)}, register([self.row])))

    def test_invalid_records(self):
        for rows in ([self.row, self.row], [dict(self.row, acquired='bad')], [dict(self.row, previews='maybe')]):
            with self.assertRaises(ValueError):
                register(rows)
