# SPDX-License-Identifier: GPL-2.0-or-later
"""Offline catalog preparation tests with Blender's active color configuration."""
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest

import bpy
import numpy as np
from bl_operators.material_shelf_preview import encode_png

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / 'tools/painting/library'))
import import_maps
import quality


class CatalogQuality(unittest.TestCase):
    def test_duplicates(self):
        mat = bpy.data.materials.new("Sample")
        copy = mat.copy()
        original = quality.graph_signature(mat.node_tree)
        copy.node_tree.nodes['Principled BSDF'].label = "Changed"
        self.assertEqual(original, quality.graph_signature(copy.node_tree))
        copy.node_tree.nodes.new('ShaderNodeMath')
        self.assertNotEqual(original, quality.graph_signature(copy.node_tree))
        bpy.data.materials.remove(mat)
        bpy.data.materials.remove(copy)
        seeds = {s: np.random.default_rng(s).random((128, 128)) for s in (7, 9)}
        samples = {}
        for uid, fn in [('a', lambda x: x), ('b', lambda x: .3+.2*x),
                        ('c', lambda x: x**1.25), ('d', lambda x: x.T), ('e', lambda x: x)]:
            samples[uid] = dict(digest='a' if uid == 'e' else uid, graph=original, kind='surface',
                                seeds={s: quality.impression(fn(v)) for s, v in seeds.items()})
        report = quality.comparisons(samples)
        self.assertIn(('a', 'e', 'identical payload'), report['rejected'])
        self.assertTrue(any(pair[:2] == ('a', 'b') for pair in report['rejected']))
        self.assertIn('c', report['review'][0])
        self.assertNotIn('d', report['review'][0])
        y, x = (np.mgrid[0:128, 0:128]+.5)*(8*np.pi*2/128.)
        weave = np.sin(x)*np.sin(y)
        self.assertGreater(np.linalg.norm(quality.impression(weave)-quality.impression(weave > 0)), .16)

    def test_tiling(self):
        y, x = np.mgrid[0:128, 0:128]/128.
        relief = .5 + .21*np.sin(6*x*np.pi+.8*np.sin(16*y*np.pi)) + .2*np.cos(8*y*np.pi)
        self.assertFalse(any(axis['review'] for axis in quality.seams(relief).values()))
        self.assertTrue(quality.seams(x)['X']['review'])
        self.assertFalse(quality.seams(x, 'NONE'))
        self.assertEqual(list(quality.seams(x, 'Y')), ['Y'])
        np.testing.assert_allclose(quality.repeat(relief, 3, 384), np.tile(relief, (3, 3)), atol=1e-6)
        for count in (.5, 3, 9):
            image = quality.grazing(relief, count)
            self.assertGreater(image.std(), .015)
            if '--' in sys.argv:
                root = Path(sys.argv[-1])
                with (root / f'grazing-{count}.png').open('xb') as file:
                    file.write(encode_png(image))

    def test_map_audit(self):
        tile = np.full((16, 16), .5)
        normal = np.full((16, 16, 3), (.5, .5, 1.))
        invalid = dict()
        invalid['normal', 1001] = normal
        invalid['roughness', 1001] = tile*0
        invalid['metallic', 1001] = tile
        invalid['height', 1001] = np.full((4, 4), np.nan)
        invalid['opacity', 1001] = tile*3
        invalid['color', 1001] = np.empty((0, 0, 4))
        result = quality.audit(invalid, tiles=[1001, 1011], exceptions={
            'normal.1001/flat-normal': 'Reference UV plane has no relief', 'roughness.1001/clipped': ' '})
        self.assertEqual(len(result['exceptions']), 1)
        for expected in ('nonfinite', 'dimensions', 'channel count', 'invalid alpha', 'missing [1011]'):
            self.assertIn(expected, str(result['errors']))
        for expected in ('roughness-extreme', 'mostly-partial-metal', 'clipped', 'empty'):
            self.assertIn(expected, str(result['review']))
        clean = quality.audit({('roughness', n): tile for n in (1001, 1011)}, tiles=(1001, 1011))
        self.assertFalse(any(clean.values()))

    def test_import(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = np.full((16, 16, 3), [.5, .25, 1.])
            paths = [root / f'wall_{key}.1011.png' for key in ['BaseColor', 'ORM', 'Normal']]
            for path in paths:
                path.write_bytes(encode_png(data))
            old = set(bpy.data.user_map())
            args = SimpleNamespace(maps=paths, output=root/'converted', color_space='sRGB', confirm=[])
            with self.assertRaisesRegex(ValueError, 'Confirm'):
                import_maps.prepare(args)
            self.assertFalse(args.output.exists())
            args.confirm = ['wall_Normal.1011.png=normal_dx']
            import_maps.prepare(args)
            self.assertEqual(set(bpy.data.user_map()), old)
            for path in paths:
                self.assertEqual(path.read_bytes(), encode_png(data))
            for key, default in [('ao', 128/255), ('roughness', 64/255), ('metallic', 1.)]:
                np.testing.assert_allclose(np.load(args.output / (key+'.1011.npy')), default, atol=1e-5)
            rgb = np.load(args.output/'color.1011.npy')
            self.assertAlmostEqual(rgb[0, 0, 0], .21586, places=4)
            normal = np.load(args.output/'normal.1011.npy')
            self.assertGreater(normal[0, 0, 1], .7)
            np.testing.assert_allclose(np.linalg.norm(normal*2-1, axis=2), 1., atol=1e-6)
            with self.assertRaisesRegex(ValueError, 'Conflicting'):
                import_maps.read([paths[1], root/'wall_rough.1011.png'])
            with self.assertRaises(FileExistsError):
                import_maps.prepare(args)


if __name__ == '__main__':
    result = unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(CatalogQuality))
    if not result.wasSuccessful():
        raise RuntimeError("Catalog quality test failed")
