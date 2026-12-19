# SPDX-License-Identifier: GPL-2.0-or-later

"""Exercise the actual modifier operators and presets exposed by Generate > Remesh."""

from types import SimpleNamespace

import bpy
from bl_ui.properties_data_modifier import OBJECT_MT_modifier_add_remesh


class MenuLayout:
    def __init__(self):
        self.items = {}

    def operator(self, operator, *, text, **kwargs):
        assert operator == "object.modifier_add"
        props = SimpleNamespace()
        self.items[text] = props
        return props


bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_cube_add()
obj = bpy.context.object
mesh = obj.data
first = obj.modifiers.new("Existing", 'TRIANGULATE')

menu = SimpleNamespace(layout=MenuLayout(), operator_modifier_add=OBJECT_MT_modifier_add_remesh.operator_modifier_add)
OBJECT_MT_modifier_add_remesh.draw(menu, bpy.context)
items = menu.layout.items

expected = {}
if "quad_remesh_update" in dir(bpy.ops.object):
    expected["Quads"] = ('QUAD_REMESH', None)
expected["Uniform Triangles"] = ('REMESH', 'UNIFORM_TRIANGLES')
if bpy.app.build_options.openvdb:
    expected["Voxels"] = ('REMESH', 'VOXEL')
expected["Tetrahedra"] = ('TETRAHEDRALIZE', None)
assert list(items) == list(expected), items

for label, props in items.items():
    assert bpy.ops.object.modifier_add(**vars(props)) == {'FINISHED'}
    assert len(obj.modifiers) == 2 and obj.modifiers[0] == first
    assert obj.data == mesh and len(mesh.polygons) == 6
    mod = obj.modifiers[-1]
    expected_type, mode = expected[label]
    assert mod.type == expected_type
    if mode:
        assert mod.mode == mode
    obj.modifiers.remove(mod)

bpy.ops.object.mode_set(mode='SCULPT')
assert bpy.ops.object.modifier_add(**vars(items["Uniform Triangles"])) == {'FINISHED'}
assert obj.mode == 'SCULPT' and obj.modifiers[-1].mode == 'UNIFORM_TRIANGLES'
print("Remesh choices verified")
