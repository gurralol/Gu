# SPDX-License-Identifier: GPL-2.0-or-later
"""Run with --factory-startup --python-exit-code 1 in an isolated Blender."""
import tempfile
from pathlib import Path

import bpy
from bl_operators import material_stack_v2 as v2


def identities():
    mat = bpy.context.object.active_material
    stack = mat.paint_stack
    stack.resolution = 64
    assert bpy.ops.material.paint_stack_setup(editable=True) == {'FINISHED'}
    assert stack.version == 2 and stack.uid
    stack.active.group = 'Paint'
    group = stack.groups[0]
    group.name = 'Coat'
    assert stack.active.group == 'Coat' and stack.active.group_uid == group.uid
    origin = stack.active.uid
    assert bpy.ops.material.paint_layer_add() == {'FINISHED'}
    v2.add_effect(stack.active, "Mask", anchor_uid=origin)
    assert bpy.ops.material.paint_layer_edit(action='COPY') == {'FINISHED'}
    original = stack.active.uid
    stack.active.name = 'Duplicate'
    assert bpy.ops.material.paint_layer_edit(action='DOWN') == {'FINISHED'}
    assert stack.active.uid == original and stack.active_index == 1
    duplicate = mat.copy()
    remap = v2.remap_copy(duplicate)
    assert len(remap) == 1 + 3*5 + 2 and not remap.keys() & set(remap.values())
    assert duplicate.paint_stack.layers[1].effects[0].anchor_uid == remap[origin]
    assert stack.active.effects[0].anchor_uid == origin
    assert duplicate.paint_stack.layers[0].group_uid == remap[stack.groups[0].uid]
    assert all(n['paint_uid'] in remap.values() for n in duplicate.node_tree.nodes if n.get('paint_uid'))
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / "ids.blend")
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
        stack = bpy.context.object.active_material.paint_stack
        assert stack.active.uid == original and stack.active.effects[0].anchor_uid == origin
    print("PASS stable identities")


def bindings():
    bpy.ops.wm.read_factory_settings()
    obj = bpy.context.object
    mat = obj.active_material
    stack = mat.paint_stack
    stack.resolution = 64
    stack.tile_count = 2
    assert bpy.ops.material.paint_stack_setup(editable=True) == {'FINISHED'}
    assert stack.source_object == obj and stack.uv_map == obj.data.uv_layers.active.name
    assert [(t.number, t.size) for t in stack.tiles] == [(1001, 64), (1002, 64)]
    copy = obj.copy()
    bpy.context.collection.objects.link(copy)
    bpy.context.view_layer.objects.active = copy
    assert v2.binding_error(stack, copy) and not bpy.ops.material.paint_layer_add.poll()
    assert bpy.ops.material.paint_local_copy() == {'FINISHED'}
    assert copy.active_material != mat and obj.active_material == mat
    assert not v2.binding_error(copy.active_material.paint_stack, copy)
    obj.data.uv_layers.active.name = 'Second'
    assert stack.uv_map in v2.binding_error(stack, obj)
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / "library.blend")
        bpy.data.libraries.write(path, {obj}, fake_user=True)
        bpy.ops.wm.read_factory_settings()
        with bpy.data.libraries.load(path, link=True) as (source, dest):
            dest.objects = source.objects
        linked = dest.objects[0]
        bpy.context.collection.objects.link(linked)
        bpy.context.view_layer.update()
        bpy.context.view_layer.objects.active = linked
        assert not linked.is_editable and not bpy.ops.material.paint_local_copy.poll()
        override = linked.override_create(remap_local_usages=True)
        bpy.context.view_layer.update()
        bpy.context.view_layer.objects.active = override
        assert override.override_library and override.is_editable and not override.data.is_editable
        assert bpy.ops.material.paint_local_copy() == {'FINISHED'}
        assert override.active_material.is_editable and override.active_material != linked.active_material
    print("PASS object, UV, tile, shared, linked and override bindings")


def channels():
    import numpy as np
    from bl_operators.paint_stack import composite
    stack = bpy.context.object.active_material.paint_stack
    for role, desc in v2.CHANNELS.items():
        modes = getattr(stack.active, role + "_settings").bl_rna.properties["blend"].enum_items
        assert tuple(modes.keys()) == desc.blends
        base = np.full((64, 64, desc.components), -.3 if role == 'height' else .23, np.float32)
        value, alpha = composite(stack, role, base=base)
        assert value.dtype == desc.precision and np.all(alpha == 1)
        np.testing.assert_array_equal(value, base)
    print("PASS channel descriptors and empty contributions")


if __name__ == "__main__":
    identities()
    bindings()
    channels()


def sparse_selection():
    from bl_operators.material_workspace import current_target
    bpy.ops.wm.read_factory_settings()
    context = bpy.context
    obj = context.object
    mat = obj.active_material
    mat.paint_stack.resolution = 32
    mat.paint_stack.tile_list = '1001,1001'
    assert bpy.ops.material.paint_stack_setup(editable=True) == {'CANCELLED'}
    assert not mat.paint_stack.layers
    mat.paint_stack.tile_list = "1001, 1002, 1011"
    assert bpy.ops.material.paint_stack_setup(editable=True) == {'FINISHED'}
    assert bpy.ops.material.paint_udim(tile="1011") == {'FINISHED'}
    assert '1011' in current_target(context)[2]
    assert [t.number for t in mat.paint_stack.active.coverage.tiles] == [1001, 1002, 1011]
    obj.data.uv_layers.remove(obj.data.uv_layers.active)
    assert 'Unwrap' in current_target(context)[2]
    context.view_layer.objects.active = None
    assert 'Select' in current_target(context)[2]
    print('PASS sparse selection, missing UV and missing object')


if __name__ == '__main__':
    sparse_selection()
