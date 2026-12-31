# SPDX-License-Identifier: GPL-2.0-or-later
"""Run the v1 source corpus through conversion without mutating its shader or images."""
from pathlib import Path
import tempfile
import sys
import bpy
import numpy as np
sys.path.insert(0, str(Path(__file__).parent))
from version_one import generate, pixels
from bl_operators.paint_stack import composite, tile_buffer


def links(mat):
    return {(l.from_node.name, l.from_socket.identifier, l.to_node.name, l.to_socket.identifier)
            for l in mat.node_tree.links}


def check(obj):
    bpy.context.view_layer.objects.active = obj
    mat = obj.active_material
    name = mat.name
    graph = links(mat)
    bpy.ops.ed.undo_push(message="Original")
    assert bpy.ops.material.paint_convert_copy('EXEC_DEFAULT', True) == {'FINISHED'}
    new = obj.active_material
    assert new != mat and new.paint_stack.original == mat
    assert new.paint_stack.version == 2 and mat.paint_stack.version == 1
    assert links(mat) == links(new) == graph
    for a, b in zip(mat.paint_stack.layers, new.paint_stack.layers):
        assert a.uid != b.uid
        assert (a.name, a.group, a.clip, a.is_filter) == (b.name, b.group, b.clip, b.is_filter)
        if a.group:
            assert b.group_uid == new.paint_stack.groups[b.group].uid
        for key in ('mask', 'coverage', 'pigment'):
            old, copy = getattr(a, key), getattr(b, key)
            if old:
                assert old != copy and copy.packed_file
                for n in range(1001, 1001 + mat.paint_stack.tile_count):
                    np.testing.assert_array_equal(pixels(tile_buffer(old, n)), pixels(tile_buffer(copy, n)))
    for role in ('color', 'roughness', 'height', 'metallic'):
        for old, copied in zip(composite(mat.paint_stack, role), composite(new.paint_stack, role)):
            np.testing.assert_allclose(old, copied, atol=1e-6)
    assert bpy.ops.ed.undo() == {'FINISHED'}
    assert bpy.context.object.active_material.name == name
    assert bpy.ops.ed.redo() == {'FINISHED'}
    assert bpy.context.object.active_material.paint_stack.version == 2


with tempfile.TemporaryDirectory() as output:
    generate(Path(output) / "old")
    bpy.ops.wm.open_mainfile(filepath=str(Path(output) / 'old/v1.blend'))
    for name in ('V1 Paint', 'V1 Relief'):
        check(next(o for o in bpy.context.scene.objects if o.active_material and o.active_material.name == name))
    path = str(Path(output) / 'new.blend')
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    for name in ('V1 Paint', 'V1 Relief'):
        mat = bpy.data.materials[name]
        assert mat.paint_stack.version == 1 and mat.users > 0
    bpy.ops.wm.read_factory_settings()
    mat = bpy.context.object.active_material
    mat.paint_stack.resolution = 64
    bpy.ops.material.paint_stack_setup()
    bpy.context.scene.surface_pattern.kind = 'PORES'
    assert bpy.ops.material.pattern_layer() == {'FINISHED'}
    mesh = bpy.context.object.data
    mask = mesh.attributes.new('gu_mask_' + mat.paint_stack.active.uid, 'FLOAT', 'POINT')
    mask.data[1].value = .75
    assert bpy.ops.material.paint_convert_copy('EXEC_DEFAULT', True) == {'FINISHED'}
    layer = bpy.context.object.active_material.paint_stack.active
    assert layer.pattern.kind == 'PORES'
    assert mesh.attributes['gu_mask_' + layer.uid].data[1].value == .75
    bpy.context.object.active_material = mat
    mat.paint_stack.layers[0].coverage = None
    assert bpy.ops.material.paint_convert_copy('EXEC_DEFAULT', True) == {'CANCELLED'}
    assert bpy.context.object.active_material == mat
    print("PASS independent copies, undo, redo, reopen, live pattern and rejected missing source")
