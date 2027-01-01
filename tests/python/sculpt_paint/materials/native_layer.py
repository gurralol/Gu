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

# Operators preserve brush targeting. A rejected reference or removal cannot alter the stack.
base = edit('FILL', name='Anchor Source', color=(.9, .8, .7, 1))
destination = edit('PAINT', name='With filters')
owner = stack.entries[stack.entries[destination.parent_uid].parent_uid]
for operation in ('BLUR', 'SHARPEN', 'FILL', 'COLOR', 'LEVELS'):
    for channel in ('MASK', 'color', 'height'):
        assert edit('FILTER', owner.uid, channel=channel, effect=operation) == destination
        effect = stack.entries[-1]
        assert effect.role == channel + '.' + operation
        assert edit('REMOVE_EFFECT', effect.uid) == destination
for role in ('MASK', 'height', 'color'):
    assert edit('FILTER', owner.uid, channel=role, effect='CURVE') == destination
    curve = stack.entries[-3]
    assert curve.role == role + '.CURVE'
    rejected('REMOVE_POINT', stack.entries[-1].uid)
    assert edit('INSERT_POINT', curve.uid) == destination
    point = stack.entries[-1]
    assert point.value[:2] == (.5, .5)
    for handle in (1, 2, 0):
        assert edit('CHANGE_HANDLE', point.uid) == destination
        assert point.value[2] == handle
    assert edit('TOGGLE_EXTEND', curve.uid) == destination and curve.value[0] == 0
    owner.locked = True
    rejected('REMOVE_POINT', point.uid)
    owner.locked = False
    assert edit('REMOVE_POINT', point.uid) == destination
    assert edit('REMOVE_EFFECT', curve.uid) == destination
assert edit('ANCHOR', owner.uid, channel='coverage', source_uid=base.uid) == destination
effect = stack.entries[-1]
assert effect.role == 'anchor.coverage' and effect.source_uid == base.uid
assert edit('MASK_FOLDER', owner.uid, name='Detail') == destination
folder = stack.entries[-1]
assert folder.role == 'MASK.FOLDER'
rejected('MOVE_MASK', destination.uid, source_uid=folder.uid)
rejected('MASK_FOLDER', folder.uid)
folder.locked = True
rejected('MOVE_MASK', effect.uid, source_uid=folder.uid)
folder.locked = False
assert edit('MOVE_MASK', effect.uid, source_uid=folder.uid) == destination
assert effect.parent_uid == folder.uid
rejected('REMOVE_EFFECT', folder.uid)
assert edit('MOVE_MASK', effect.uid) == destination
assert effect.parent_uid == owner.uid
assert edit('REMOVE_EFFECT', folder.uid) == destination
rejected('ANCHOR', base.uid, channel='color', source_uid=owner.uid)
rejected('ANCHOR', owner.uid, channel='missing', source_uid=base.uid)
rejected('FILTER', owner.uid, channel='missing', effect='BLUR')
rejected('FILTER', owner.uid, effect='UNKNOWN')
rejected('REMOVE_EFFECT', destination.uid)
owner.locked = True
rejected('REMOVE_EFFECT', effect.uid)
owner.locked = False
assert edit('REMOVE_EFFECT', effect.uid) == destination
print("PASS native filter and anchor commands preserve active canvas and reject invalid edits")

rejected('GENERATOR', owner.uid, effect='UNKNOWN')
rejected('GENERATOR', destination.uid, effect='WOOD')
owner.locked = True
rejected('GENERATOR', owner.uid, effect='WOOD')
owner.locked = False
before = [e.uid for e in stack.entries]
for kind in ('NOISE', 'SCRATCH', 'SKIN', 'PORES', 'VEINS', 'RIDGES', 'WEAVE', 'WOOD'):
    assert edit('GENERATOR', owner.uid, effect=kind) == destination
    effect, settings = stack.entries[-2], stack.entries[-1]
    assert effect.role == 'MASK.' + kind and effect.parent_uid == owner.uid
    assert settings.role == 'UV_SETTINGS' and settings.parent_uid == effect.uid
    assert tuple(settings.value[:2]) == (8, 7)
    assert edit('BREAKUP', effect.uid) == destination
    assert edit('REMOVE_EFFECT', effect.uid) == destination
    assert [e.uid for e in stack.entries] == before
print("PASS native procedural masks preserve selection and remove all settings")

from bl_operators.material_channels import BUILTIN, RANGES
base = edit('FILL', name='Channels')
paint = edit('PAINT', name='Independent')
owner = stack.entries[stack.entries[paint.parent_uid].parent_uid]
for key, desc in BUILTIN.items():
    role = 'tangent_normal' if key == 'normal' else key
    assert edit('OUTPUT', base.uid, channel=role) == base
    canvas = edit('OUTPUT', owner.uid, channel=role, range_max=RANGES.get(key, 1))
    channel = stack.entries[canvas.parent_uid]
    assert channel.role == role and channel.value[3] == RANGES.get(key, 1)
    assert canvas.image.packed_file and not canvas.image.is_float
    assert canvas.image.colorspace_settings.is_data == (desc.encoding != 'SCENE_LINEAR')
    assert all(e.shader_output == (role != 'ao') for e in stack.entries if e.role == 'OUTPUT.' + role)
    rejected('OUTPUT', owner.uid, channel=role)
rejected('OUTPUT', owner.uid, channel='not_registered')
print("PASS all optional fill and canvas commands, formats, selection and duplicate rollback")
