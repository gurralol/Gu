# SPDX-License-Identifier: GPL-2.0-or-later
"""Run in factory Blender, offline, with --python-exit-code 1."""
import unittest

import bpy
import numpy as np
from bl_operators import material_bake as bake
from bl_operators import material_recipe


def select(obj):
    bpy.ops.object.select_all(action='DESELECT')
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.context.view_layer.update()


def mesh(name, verts, faces, uvs=None):
    data = bpy.data.meshes.new(name)
    data.from_pydata(verts, [], faces)
    data.update()
    if uvs:
        layer = data.uv_layers.new()
        layer.uv.foreach_set("vector", np.asarray(uvs, np.float32).ravel())
    obj = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(obj)
    return obj


def plane(name, height=0.):
    return mesh(name, [(-1, -1, height), (1, -1, height), (1, 1, height), (-1, 1, height)],
                [(0, 1, 2, 3)], [(0, 0), (1, 0), (1, 1), (0, 1)])


class BakeTest(unittest.TestCase):
    def setUp(self):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        self.context = bpy.context
        self.low = plane("Panel_low")
        select(self.low)
        self.mat = material_recipe.apply_base(self.context, resolution=32)
        self.stack = self.mat.paint_stack
        self.options = self.context.scene.material_bake

    def choose(self, *names):
        for role in bake.MAPS:
            setattr(self.options, bake.switch(role), role in names)

    def test_preflight(self):
        settings = self.options
        self.choose('NORMAL', 'AO')
        self.assertEqual({'FINISHED'}, bpy.ops.material.check_bake())
        self.assertEqual(bake.estimate(bake.prepare(self.context, settings), bake.roles(settings)), 32*32*2*16)
        settings.resolution = 64
        self.assertEqual({'CANCELLED'}, bpy.ops.material.check_bake())
        settings.resolution = 0
        settings.cage = mesh("Cage", [(0, 0, 0), (1, 0, 0), (0, 1, 0)], [(0, 1, 2)])
        with self.assertRaisesRegex(ValueError, "cage topology"):
            bake.prepare(self.context, settings)
        settings.cage = None
        self.low.data.vertices[1].co = self.low.data.vertices[0].co
        self.low.data.update()
        with self.assertRaisesRegex(ValueError, "degenerate"):
            bake.prepare(self.context, settings)
        self.low.data.uv_layers.remove(self.low.data.uv_layers.active)
        self.assertEqual({'CANCELLED'}, bpy.ops.material.check_bake())
        self.assertFalse(self.stack.maps)

    def test_overlaps_and_winding(self):
        verts = [(0, 0, 0), (1, 0, 0), (0, 1, 0), (1, 1, 0)]
        a = mesh("Inconsistent", verts, [(0, 1, 2), (1, 2, 3)])
        with self.assertRaisesRegex(ValueError, "inconsistent"):
            bake.check_mesh(a.data, a.name)
        b = mesh("Overlap", verts, [(0, 1, 2), (2, 1, 3)], [(0, 0), (1, 0), (0, 1)] * 2)
        with self.assertRaisesRegex(ValueError, "overlap"):
            bake.check_mesh(b.data, b.name, slots={0})
        bake.check_mesh(b.data, b.name, slots={0}, allow_overlap=True)


if __name__ == "__main__":
    if not unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(BakeTest)).wasSuccessful():
        raise AssertionError("Material bake test failed")
