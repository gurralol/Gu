# SPDX-License-Identifier: GPL-2.0-or-later

"""Check that each Remesh choice adds one configured modifier without applying the stack."""

import bpy


bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_cube_add()
obj = bpy.context.object
mesh = obj.data
first = obj.modifiers.new("Existing", 'TRIANGULATE')


def add(method, expected_type, **settings):
    assert bpy.ops.object.remesh_modifier_add(method=method, **settings) == {'FINISHED'}
    assert len(obj.modifiers) == 2 and obj.modifiers[0] == first
    assert obj.data == mesh and len(mesh.polygons) == 6
    mod = obj.modifiers[-1]
    assert mod.type == expected_type
    return mod


mod = add('UNIFORM_TRIANGLES', 'REMESH', target_edge_length=0.25, min_edge_length=0.125,
          use_fill_holes=True, use_smooth_shade=True)
assert mod.mode == 'UNIFORM_TRIANGLES' and mod.target_edge_length == 0.25
assert mod.min_edge_length == 0.125 and mod.use_fill_holes and mod.use_smooth_shade
obj.modifiers.remove(mod)

if bpy.app.build_options.openvdb:
    mod = add('VOXEL', 'REMESH', voxel_size=0.25, voxel_adaptivity=0.75)
    assert mod.mode == 'VOXEL' and mod.voxel_size == 0.25 and mod.adaptivity == 0.75
    obj.modifiers.remove(mod)

if "quad_remesh_update" in dir(bpy.ops.object):
    mod = add('QUADS', 'QUAD_REMESH', target_faces=640, symmetry='X', strict=True, quad_adaptivity=0.25)
    assert mod.target_faces == 640 and mod.symmetry == 'X' and mod.strict and mod.adaptivity == 0.25
    obj.modifiers.remove(mod)

mod = add('TETRAHEDRA', 'TETRAHEDRALIZE', target_size=0.5, use_symmetry_axis=(False, True, False),
          use_repair=True, use_high_quality=False)
assert mod.target_size == 0.5 and tuple(mod.use_symmetry_axis) == (False, True, False)
assert mod.use_repair and not mod.use_high_quality
obj.modifiers.remove(mod)

bpy.ops.object.mode_set(mode='SCULPT')
add('UNIFORM_TRIANGLES', 'REMESH', target_edge_length=0.5)
assert obj.mode == 'SCULPT'
print("Remesh choices verified")
