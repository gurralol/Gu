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
                       dict(dimensions_m=[1, 10**400]),
                       dict(inputs={'age': dict(min=0, max=1, default=3, unit='years')})):
            with self.assertRaises(ValueError):
                pack.validate_items([dict(example(), **change)])
        with self.assertRaisesRegex(ValueError, "newer application"):
            pack.validate_items([example()], (5, 2, 0))


class BuilderTest(unittest.TestCase):
    def stage(self, parent, names):
        from tempfile import TemporaryDirectory
        folder = TemporaryDirectory(dir=parent)
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        for name in names:
            item = example(name)
            path = root / item['path']
            path.parent.mkdir(parents=True)
            path.write_bytes(b'blend')
            item['sha256'] = pack.file_digest(path)
            pack._write_json(path.with_name('manifest.json'), item)
        return root

    def test_order_and_integrity(self):
        first = self.stage(None, ('wood', 'steel'))
        second = self.stage(None, ('steel', 'wood'))
        report = pack.build_pack(first)
        self.assertEqual(report, pack.build_pack(second))
        for filename in ('pack.json', pack.CATALOG):
            self.assertEqual((first / filename).read_bytes(), (second / filename).read_bytes())
        self.assertEqual(report['payload_bytes'], 10)
        self.assertEqual(report['counts'], {'base': 2})
        self.assertEqual(report, pack.validate_pack(second))
        (first / 'assets/wood/asset.blend').write_bytes(b'wrong')
        with self.assertRaisesRegex(ValueError, "Payload changed"):
            pack.validate_pack(first)
        (second / 'assets/steel/manifest.json').write_text('{}', encoding='utf-8')
        with self.assertRaises(ValueError):
            pack.validate_pack(second)

    def test_links_and_unexpected_files(self):
        for name, mode in (('setup.py', 'file'), ('assets/steel/other.bin', 'file'),
                           ('assets/Steel', 'duplicate'), ('external', 'link'), ('c:/escape', 'file')):
            if name == 'c:/escape' and sys.platform == 'win32':
                continue
            root = self.stage(None, ('steel',))
            pack.build_pack(root)
            if mode == 'link':
                try:
                    (root / name).symlink_to(root.parent, target_is_directory=True)
                except OSError:
                    continue
            elif mode == 'duplicate':
                if (root / name).exists():
                    continue
                (root / name).mkdir()
            else:
                (root / name).parent.mkdir(exist_ok=True)
                (root / name).write_bytes(b'unknown')
            with self.assertRaises(ValueError):
                pack.validate_pack(root)

    def test_limits(self):
        from unittest.mock import patch
        root = self.stage(None, ('steel',))
        pack.build_pack(root)
        for key in ('MAX_FILES', 'MAX_BYTES', 'MAX_METADATA'):
            with patch.object(pack, key, 1), self.assertRaises(ValueError):
                pack.validate_pack(root)

    def test_build_rejects_bad_staging(self):
        root = self.stage(None, ('steel',))
        manifest = root / 'assets/steel/manifest.json'
        manifest.write_text('['*5000 + ']'*5000, encoding='utf-8')
        with self.assertRaises(ValueError):
            pack.build_pack(root)
        self.assertFalse((root / pack.CATALOG).exists())
        root = self.stage(None, ('steel',))
        (root / 'extra.blend').write_bytes(b'unknown')
        with self.assertRaises(ValueError):
            pack.build_pack(root)
        self.assertFalse((root / pack.CATALOG).exists())

    def test_build_rejects_dangling_output_link(self):
        root = self.stage(None, ('steel',))
        target = root / 'unexpected.json'
        try:
            (root / 'pack.json').symlink_to(target)
        except OSError:
            self.skipTest("Cannot create symlinks")
        with self.assertRaises(ValueError):
            pack.build_pack(root)
        self.assertFalse(target.exists())
        self.assertFalse((root / pack.CATALOG).exists())
