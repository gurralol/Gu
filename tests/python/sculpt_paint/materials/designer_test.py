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


if __name__ == "__main__":
    unittest.main(argv=["designer"], exit=False).result.wasSuccessful() or sys.exit(1)
