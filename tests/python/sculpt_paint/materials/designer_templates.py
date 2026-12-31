# SPDX-License-Identifier: GPL-2.0-or-later
"""Test creating independent templates, editing values and preview compatibility before publication."""
import unittest

import bpy
import numpy as np
from bl_operators import material_designer as md, material_templates as templates
from bl_operators import material_publish as library, material_publish_graph as graphs


class TestTemplates(unittest.TestCase):
    def test_create(self):
        before = bpy.context.object.active_material
        previous = None
        bpy.context.scene.material_designer = None
        for key, name, *_ in templates._TEMPLATES:
            with self.subTest(template=key):
                assert bpy.ops.material.designer_template(template=key) == {'FINISHED'}
                tree = bpy.context.scene.material_designer
                self.assertIsNotNone(tree)
                self.assertEqual(tree.name, name)
                kind = tree.get('designer_use', 'material')
                fields = templates.validate_outputs(tree, kind)
                self.assertTrue(fields)
                self.assertTrue(md.parameters(tree))
                self.assertTrue(md.validate(tree))
                if previous:
                    self.assertIn(previous.name, bpy.data.node_groups)
                    self.assertNotEqual(tree, previous)
                previous = tree
                result = graphs.evaluate(tree, 64)
                self.assertEqual(set(result), set(fields))
                self.assertTrue(all(np.isfinite(v).all() for v in result.values()))
                if key == 'GENERATOR':
                    self.assertEqual(md.required_maps(tree), {'CURVATURE'})
                    with self.assertRaisesRegex(ValueError, 'CURVATURE'):
                        md.evaluate(tree, 32, 32)
                if key == 'FILTER':
                    with self.assertRaisesRegex(ValueError, 'source image'):
                        md.evaluate(tree, 32, 32)
                    self.assertTrue(library.validate(tree, preview=False)['errors'])
                if key == 'BRUSH':
                    self.assertTrue(np.all(result['mask'][0] == 0) and result['mask'].max() > .2)
                if key == 'DECAL':
                    self.assertEqual(result['opacity'].min(), 0.)
                    self.assertEqual(result['opacity'].max(), 1.)
                if key in {'BRUSH', 'DECAL', 'TILE', 'FILTER', 'GENERATOR'}:
                    target = 'filter' if key == 'FILTER' else 'procedural'
                    report = library.validate(tree, kind=target, preview=False)
                    self.assertFalse(report['errors'], report)
        self.assertEqual(before, bpy.context.object.active_material)

    def test_reject_incompatible_graph(self):
        tree = md.new("Incorrect Color")
        field = md.add(tree, 'CONSTANT')
        sink = md.output(tree, field, 'Value', 'color')
        self.assertIn("Color needs Color", library.validate(tree, preview=False)['errors'][0])
        sink.channel = 'normal'
        self.assertIn("Normal needs Normal", library.validate(tree, preview=False)['errors'][0])
        sink.channel = 'height'
        self.assertEqual(templates.validate_outputs(tree, 'mask'), {'height': 'SCALAR'})
        with self.assertRaisesRegex(ValueError, "Source Image"):
            templates.validate_outputs(tree, 'filter')
        with self.assertRaisesRegex(ValueError, "decal"):
            templates.validate_outputs(tree, 'decal')
        ink = md.add(tree, 'COLOR')
        md.link(tree, ink, 'Color', sink, 0)
        self.assertIn("Height needs a scalar", library.validate(tree, preview=False)['errors'][0])

    def test_unused_source(self):
        tree = md.new("Unused Source")
        md.output(tree, md.add(tree, 'COLOR'), 'Color', 'color')
        md.add(tree, 'SOURCE')
        with self.assertRaisesRegex(ValueError, "Source Image"):
            templates.validate_outputs(tree, 'filter')
        self.assertEqual(templates.validate_outputs(tree, 'material'), {'color': 'COLOR'})
        with self.assertRaisesRegex(ValueError, "mask"):
            templates.validate_outputs(tree, 'brush')
        count = len(bpy.data.node_groups)
        with self.assertRaises(ValueError):
            templates.create('UNKNOWN')
        self.assertEqual(len(bpy.data.node_groups), count)


if __name__ == '__main__':
    if not unittest.main(argv=[__file__], exit=False).result.wasSuccessful():
        raise AssertionError("Template tests failed")
