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


if __name__ == "__main__":
    unittest.main(argv=["designer"], exit=False).result.wasSuccessful() or sys.exit(1)
