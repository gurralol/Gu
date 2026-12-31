# SPDX-License-Identifier: GPL-2.0-or-later
"""Factory Blender regression tests for editable surface tools."""

import sys
import unittest

import bpy
import numpy as np
from bl_operators import material_surface_mesh as surf, paint_stack


def setup(multi=False, tiles=''):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    mesh = bpy.data.meshes.new("Panels")
    mesh.from_pydata([(x, y, 0.) for y in range(2) for x in range(5)], [],
                     [(x, x+1, x+6, x+5) for x in range(4)])
    obj = bpy.data.objects.new("Rivet Strip", mesh)
    bpy.context.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    uv = mesh.uv_layers.new()
    for loop in mesh.loops:
        x, y = mesh.vertices[loop.vertex_index].co[:2]
        uv.uv[loop.index].vector = x*.25, y
    for i in range(1+multi):
        mat = bpy.data.materials.new(f"Paint {i}")
        mesh.materials.append(mat)
        obj.active_material_index = i
        mat.paint_stack.resolution = 64
        mat.paint_stack.tile_list = tiles
        assert bpy.ops.material.paint_stack_setup(editable=True) == {'FINISHED'}
    if multi:
        for i in (2, 3):
            mesh.polygons[i].material_index = 1
    obj.active_material_index = 0
    mesh.update()
    bpy.context.view_layer.update()
    return obj


def alpha(obj, slot=0, tile=1001):
    stack = obj.material_slots[slot].material.paint_stack
    return surf.pixels(paint_stack.layer_canvas(stack.active), tile)[..., 3]


class Fill(unittest.TestCase):
    def test_fill(self):
        obj = setup()
        mesh = obj.data
        self.assertEqual(surf.fill(obj, mesh, 0, None), 1024)
        surf.fill(obj, mesh, 1, None)
        np.testing.assert_array_equal(alpha(obj)[32], [1]*32+[0]*32)
        surf.fill(obj, mesh, 1, None, action='SUBTRACT')
        np.testing.assert_array_equal(alpha(obj)[32], [1]*16+[0]*48)
        surf.fill(obj, mesh, 2, None, action='REPLACE')
        np.testing.assert_array_equal(alpha(obj)[32], [0]*32+[1]*16+[0]*16)
        mesh.polygons[2].hide = True
        surf.fill(obj, mesh, 0, None, mode='ELEMENT')
        np.testing.assert_array_equal(alpha(obj)[32], [1]*48+[0]*16)
        with self.assertRaisesRegex(ValueError, "visible"):
            surf.fill(obj, mesh, 2, None)
        surf.fill(obj, mesh, 0, None, mode='MATERIAL')
        self.assertEqual(alpha(obj).min(), 1.)

    def test_island_and_mask(self):
        obj = setup()
        mesh = obj.data
        uv = mesh.uv_layers.active
        for loop in list(mesh.loops)[8:]:
            coord = uv.uv[loop.index].vector
            coord.x = 1.5-coord.x
        self.assertEqual(surf.fill(obj, mesh, 0, None, mode='ISLAND'), 2048)
        self.assertEqual(alpha(obj)[:, 32:].max(), 0.)
        paint_stack.add_mask(obj.active_material.paint_stack.active)
        surf.fill(obj, mesh, 2, None, mode='ISLAND', action='REPLACE')
        np.testing.assert_array_equal(alpha(obj)[32], [0]*32+[1]*32)

    def test_multiset(self):
        obj = setup(True)
        layer = obj.material_slots[1].material.paint_stack.active
        layer.locked = True
        with self.assertRaisesRegex(ValueError, "Unlock"):
            surf.fill(obj, obj.data, 1, None, mode='ELEMENT', sets=True)
        self.assertEqual(alpha(obj).max(), 0.)
        layer.locked = False
        self.assertEqual(surf.fill(obj, obj.data, 1, None, mode='ELEMENT', sets=True), 4096)
        np.testing.assert_array_equal(alpha(obj)[0], [1]*32+[0]*32)
        np.testing.assert_array_equal(alpha(obj, 1)[0], [0]*32+[1]*32)

    def test_baked_id(self):
        obj = setup()
        stack = obj.active_material.paint_stack
        with self.assertRaisesRegex(ValueError, "Bake"):
            surf.fill(obj, obj.data, 0, (.1, .2), mode='ID')
        entry = stack.maps.add()
        entry.name = 'MATERIAL_ID'
        entry.stale = False
        entry.image = paint_stack.new_canvas(stack, "IDs", floating=True)
        data = np.ones((64, 64, 4), np.float32)
        data[::2, :, 0] = 27.
        entry.image.pixels.foreach_set(data.ravel())
        surf.fill(obj, obj.data, 0, (.1, .01), mode='ID')
        np.testing.assert_array_equal(alpha(obj)[:, 0], [1, 0]*32)


if __name__ == '__main__':
    if not unittest.main(argv=[__file__], exit=False).result.wasSuccessful():
        raise AssertionError("Surface tool checks failed")
