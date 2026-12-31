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


if __name__ == "__main__":
    identities()
