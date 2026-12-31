# SPDX-License-Identifier: GPL-2.0-or-later
"""Material graph editing and evaluation contracts in a factory file."""
import unittest
import sys
import bpy
import numpy as np
from bl_operators import material_designer as md


class DesignerTest(unittest.TestCase):
    def setUp(self):
        self.tree = md.new()

    def tearDown(self):
        bpy.data.node_groups.remove(self.tree)

    def test_graph(self):
        t = self.tree
        md.activate(bpy.context, t)
        self.assertEqual(md.active(bpy.context), t)
        src = md.add(t, 'CONSTANT', Value=.3)
        sink = md.output(t, src, 0, 'Height')
        self.assertEqual(sink.channel, 'height')
        self.assertEqual(sink.inputs[0].links[0].from_node, src)
        self.assertAlmostEqual(src.p_Value, .3)
        self.assertTrue(t.use_fake_user)
        with self.assertRaises(KeyError):
            md.add(t, 'CONSTANT', Unknown=0.)
        self.assertEqual(len(t.nodes), 2)
        for key in md.OPERATIONS:
            md.add(t, key)


    def test_sockets(self):
        from bl_operators.material_graph import convert, connection
        t = self.tree
        colors = md.add(t, 'COLOR')
        value = md.add(t, 'CLAMP')
        md.link(t, colors, 0, value, 0)
        with self.assertRaisesRegex(ValueError, "Value needs Scalar"):
            connection(value.inputs[0])
        src = np.array([[[-1.], [2.]]], np.float32)
        np.testing.assert_array_equal(convert(src, 'SCALAR', 'MASK'), [[[0], [1]]])
        np.testing.assert_array_equal(convert(src, 'HEIGHT', 'COLOR'), [[[-1]*3+[1], [2]*3+[1]]])
        for a in md.COMPONENTS:
            for b in md.COMPONENTS:
                if a != b and (a in {'VECTOR', 'NORMAL', 'ID', 'MATERIAL', 'COLOR'} or
                               b in {'VECTOR', 'NORMAL', 'ID', 'MATERIAL'}):
                    with self.assertRaises(ValueError):
                        convert(src, a, b)
        md.output(t, colors, 0, 'color')
        self.assertEqual(md.outputs(t), {'color': 'COLOR'})


    def test_diamond(self):
        from bl_operators.material_stack_v2 import Request
        t = self.tree
        src = md.add(t, 'CONSTANT', Value=.4)
        one = md.add(t, 'MATH', Operation='MULTIPLY', B=2.)
        two = md.add(t, 'REMAP', ToMax=.5)
        end = md.add(t, 'MATH', Operation='ADD')
        for node in one, two:
            md.link(t, src, 0, node, 0)
        md.link(t, one, 0, end, 0)
        md.link(t, two, 0, end, 1)
        md.output(t, end, 0, 'height')
        unused = md.add(t, 'IMAGE')
        md.output(t, unused, 0, 'color')
        stats = {}
        values = md.evaluate(t, 31, 17, outputs='height', stats=stats)
        np.testing.assert_allclose(values['height'], .4*2 + .4*.5)
        self.assertEqual(stats[src.name], 1)
        self.assertNotIn(unused.name, stats)
        job = Request(t.session_uid, t.name, 0, 'height', 1001, 1, (2, 1, 7, 5), 'PREVIEW', 4)
        result = md.snapshot(t, job, 31, 17)
        self.assertEqual(result.channels['height'][0].shape, (4, 5, 1))
        self.assertIn(t.session_uid, result.dependencies)
        with self.assertRaisesRegex(ValueError, "Choose an image"):
            md.evaluate(t)
        md.link(t, end, 0, one, 0)
        with self.assertRaisesRegex(ValueError, "Cycle"):
            md.validate(t)

    def test_nested(self):
        parent = self.tree
        child = md.new()
        self.addCleanup(bpy.data.node_groups.remove, child)
        source = md.add(child, 'CONSTANT', Value=.7)
        md.output(child, source, 0, 'height')
        node = md.group(parent, child)
        md.output(parent, node, 'height', 'height')
        np.testing.assert_allclose(md.evaluate(parent)['height'], .7)
        group = md.group(child, parent)
        sink = next(n for n in child.nodes if n.bl_idname == md.OUTPUT)
        md.link(child, group, 0, sink, 0)
        with self.assertRaisesRegex(ValueError, "group cycle"):
            md.validate(parent)
        child.nodes.remove(group)


if __name__ == "__main__":
    unittest.main(argv=["designer"], exit=False).result.wasSuccessful() or sys.exit(1)
