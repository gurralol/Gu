# SPDX-License-Identifier: GPL-2.0-or-later
"""Compare the editable filters against Paint Style and check independent controls."""
import sys
import unittest

import bpy
import numpy as np
from bl_operators import material_designer as md, material_templates, paint_style as style
from bl_operators import material_publish as library


class Painterly(unittest.TestCase):
    def setUp(self):
        bpy.ops.wm.read_factory_settings()
        self.source = np.random.default_rng(42).random((53, 78, 4), dtype=np.float32)
        self.source[:5, :, 3] = 0.
        self.source[10:31, 25:] = (.2, .4, .55, 1.)

    def render(self, tree, **options):
        return md.evaluate(tree, 78, 53, source=self.source, **options)['color']

    def test_existing(self):
        stack = bpy.context.object.active_material.paint_stack
        stack.resolution = 64
        self.assertEqual(bpy.ops.material.paint_stack_setup(editable=True), {'FINISHED'})
        settings = stack.active.style
        original = self.source.copy()
        for key, (_, preset) in style.STYLES.items():
            with self.subTest(preset=key):
                for name in list(settings.keys()):
                    settings.property_unset(name)
                for name, value in preset.items():
                    setattr(settings, name, value)
                expected = style.finish(style.filter_steps(self.source[..., :3], self.source[..., 3:], settings))
                tree = material_templates.create(key)
                actual = self.render(tree)
                np.testing.assert_allclose(actual[..., :3], expected, atol=2.e-6)
                np.testing.assert_array_equal(actual[..., 3], self.source[..., 3])
                np.testing.assert_array_equal(original, self.source)
                self.assertEqual(tree['designer_use'], 'filter')
                report = library.validate(tree, kind='filter', preview=False)
                self.assertFalse(report['errors'], report)
                with self.assertRaisesRegex(ValueError, 'source image'):
                    md.evaluate(tree, 64, 64)
                self.assertTrue(np.isfinite(md.evaluate(tree, 1, 1, source=self.source)['color']).all())

    def test_light(self):
        tree = material_templates.create('ILLUSTRATION')
        self.assertEqual(md.required_maps(tree), {'CURVATURE', 'LIGHT'})
        with self.assertRaisesRegex(ValueError, 'map'):
            self.render(tree)
        maps = {'CURVATURE': np.full_like(self.source, .5), 'LIGHT': np.ones_like(self.source)}
        values = {control.name: control.uid for control in md.parameters(tree)}
        a = self.render(tree, maps=maps)
        dark = self.render(tree, maps=maps, overrides={values['Highlights']: 0.})
        self.assertLess(float(dark.mean()), float(a.mean()))
        changes = self.render(tree, maps=maps, overrides={values['Grain Angle']: -80.})
        self.assertGreater(float(np.abs(changes-a).max()), .05)
        np.testing.assert_array_equal(a, self.render(tree, maps=maps))
        with self.assertRaisesRegex(ValueError, 'budget'):
            self.render(tree, maps=maps, budget=78*53*24)


if __name__ == '__main__':
    if not unittest.main(argv=[__file__], exit=False).result.wasSuccessful():
        raise AssertionError("Style graph checks failed")
