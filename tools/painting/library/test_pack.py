# SPDX-License-Identifier: GPL-2.0-or-later
"""Offline metadata and pin validation without opening any blend files."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'scripts/startup/bl_operators'))
import material_pack as pack


def example(uid='steel', deps=()):
    return dict(schema=1, id=uid, version=1, kind='base', title='Steel',
                path=f"assets/{uid}/asset.blend", bytes=5, sha256='a'*64,
                catalog='Material Paint/Steel', catalog_id='ab413833-cf53-44c8-8334-54d08fd43caf',
                tags=['Steel'], synonyms=['Metal'], style='Studio', dimensions_m=None, tiling='NONE',
                minimum=[5, 3, 0], features=[], type='MATERIAL', inputs={}, outputs=['color'],
                mapping='UV', required_maps=[], optional_maps=[], images=[],
                dependencies=[dict(id=k, version=1, sha256='a'*64) for k in deps],
                source=dict(origin='existing', author=None, record=None, acquired=None, license=None,
                            credit=None, permissions=[], evidence=None),
                review=dict(status='local', reviewer=None, evidence=None, validator=1),
                preview=dict(camera=None, rig=None, settings=None, seed=0, sha256=None))


class ManifestTest(unittest.TestCase):
    def test_valid(self):
        pack.validate_items([example('recipe', ['steel']), example()], (5, 3, 0))
        pack.validate_index(dict(schema=1, id='pilot', version=1, catalog_sha256='1'*64,
                                 items=[dict(id='steel', version=1, sha256='a'*64,
                                             manifest_sha256='b'*64, bytes=5)]))

    def test_relations(self):
        for items, reason in (([example(), example()], "Duplicate"),
                              ([example('paint', ['no-such-item'])], "missing"),
                              ([example('paint', ['steel']), dict(example(), version=2)], "incompatible"),
                              ([example('paint', ['steel']), dict(example(), sha256='b'*64)], "incompatible"),
                              ([example('paint', ['steel']), example('steel', ['paint'])], "cycle")):
            with self.assertRaisesRegex(ValueError, reason):
                pack.validate_items(items)

    def test_metadata(self):
        for change in (dict(schema=2), dict(tiling='Z'), dict(bytes=True), dict(version=0),
                       dict(tags=[1]), dict(catalog='a/../b'), dict(title=''), dict(id='../data'),
                       dict(dimensions_m=[1, float('nan')]), dict(install_hook='setup.py'),
                       dict(inputs={'age': dict(min=0, max=1, default=3, unit='years')})):
            with self.assertRaises(ValueError):
                pack.validate_items([dict(example(), **change)])
        with self.assertRaisesRegex(ValueError, "newer application"):
            pack.validate_items([example()], (5, 2, 0))
