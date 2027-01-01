# SPDX-License-Identifier: GPL-2.0-or-later
"""Native layer editing must refuse broken anchors and circular groups before mutation."""
import bpy

stack = bpy.context.object.active_material.native_paint


def edit(action, uid="", **props):
    assert bpy.ops.paint.native_layer(action=action, uid=uid, **props) == {'FINISHED'}
    assert stack.is_valid
    return stack.entries.get(stack.active_uid)


def snapshot():
    return [(e.uid, e.parent_uid, e.name, e.image and e.image.users) for e in stack.entries]


def refuse(action, uid, **props):
    before = snapshot()
    try:
        edit(action, uid, **props)
    except RuntimeError:
        assert snapshot() == before and stack.is_valid
    else:
        raise AssertionError(action)


target = edit('START', resolution=64)
base = stack.entries[stack.entries[target.parent_uid].parent_uid]
group = edit('GROUP', name="Highlights")
copy = edit('DUPLICATE', base.uid)
layer = stack.entries[stack.entries[copy.parent_uid].parent_uid]
assert bpy.ops.material.native_name(uid=layer.uid, name="Scratches") == {'FINISHED'}
assert layer.name == 'Scratches' and copy.image != target.image
edit('REPARENT', layer.uid, source_uid=group.uid)
assert layer.parent_uid == group.uid
refuse('REPARENT', group.uid, source_uid=group.uid)
edit('DOWN', group.uid)
edit('UP', group.uid)
edit('ANCHOR', layer.uid, source_uid=base.uid, channel='coverage')
refuse('DELETE', base.uid)
refuse('DOWN', group.uid)
edit('LOCK', layer.uid)
refuse('DELETE', group.uid)
edit('LOCK', layer.uid)
image = copy.image
assert bpy.ops.material.native_delete(uid=group.uid) == {'FINISHED'}
assert stack.is_valid and image.users == 0 and target.image.users > 0
assert all(e.name != 'Scratches' for e in stack.entries)
print("PASS rename, duplicate, group, reorder, safe deletion and references")
