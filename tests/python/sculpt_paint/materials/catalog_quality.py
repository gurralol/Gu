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


class CatalogQuality(unittest.TestCase):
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
