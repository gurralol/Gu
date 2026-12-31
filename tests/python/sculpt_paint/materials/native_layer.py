# SPDX-License-Identifier: GPL-2.0-or-later
"""Native commands create complete layers or leave the current stack intact."""
import bpy

mat = bpy.context.object.active_material
mat.node_tree.nodes.clear()
stack = mat.native_paint
stack.initialize(resolution=32)


def edit(action, uid="", **options):
    assert bpy.ops.paint.native_layer(action=action, uid=uid, **options) == {'FINISHED'}
    assert stack.is_valid
    return stack.entries[stack.active_uid]


def rejected(action, uid, **options):
    before = len(bpy.data.images), stack.active_uid, [x.uid for x in stack.entries]
    try:
        edit(action, uid, **options)
    except RuntimeError:
        pass
    else:
        raise AssertionError(action)
    assert before == (len(bpy.data.images), stack.active_uid, [x.uid for x in stack.entries])


def order():
    return [e.name for e in stack.entries if e.kind == 'LAYER']


group = edit('GROUP', name='Face')
fill = edit('FILL', group.uid, name='Base', color=(.5, 0, .1, 1))
assert fill.fill and fill.parent_uid == group.uid
target = edit('PAINT', group.uid, name='Detail')
layer = stack.entries[stack.entries[target.parent_uid].parent_uid]
assert layer.paint_rgb and target.image.packed_file
assert order() == ['Base', 'Detail']
edit('DOWN', layer.uid)
assert order() == ['Detail', 'Base']
rejected('DOWN', layer.uid)
edit('UP', layer.uid)
assert order() == ['Base', 'Detail']
mask = edit('MASK', layer.uid, name='Mask')
assert mask.image.pixels[3] == 1
rejected('MASK', layer.uid)
edit('LOCK', layer.uid)
rejected('CANVAS', layer.uid, channel='height')
edit('LOCK', layer.uid)
height = edit('CANVAS', layer.uid, channel='height', name='Relief')
assert height.image.is_float and height.image.packed_file
assert not stack.entries[height.parent_uid].locked
assert edit('CANVAS', layer.uid, channel='wear').image != target.image
rejected('CANVAS', layer.uid, channel='color')
edit('CLIP', layer.uid)
edit('HIDE', fill.uid)
assert layer.clip and fill.hidden
assert edit('SELECT', target.uid) == target
assert not mat.node_tree.nodes
print("PASS native group, paint, fill, reorder, selection, clipping, mask and canvases")
