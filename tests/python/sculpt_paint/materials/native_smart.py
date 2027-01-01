# SPDX-License-Identifier: GPL-2.0-or-later
"""Add every smart mask and smart material from its operator, with maps made from the mesh."""
from pathlib import Path
import sys

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from native_eval import evaluate
from bl_operators.material_native import SMART_MASKS, SMART_MATERIALS


def scene():
    bpy.ops.wm.read_factory_settings()
    obj = bpy.context.object
    bevel = obj.modifiers.new("Bevel", 'BEVEL')
    bevel.width, bevel.segments = .15, 3
    assert bpy.ops.material.native_start(resolution=128) == {'FINISHED'}
    return obj.active_material.native_paint


def maps():
    return [image for image in bpy.data.images if "gu_map_signature" in image]


def masks():
    for title, entries in SMART_MASKS:
        for key, name, required in entries:
            stack = scene()
            assert bpy.ops.paint.native_layer(action='FILL', name="Paint") == {'FINISHED'}
            count = len(stack.entries)
            plain = evaluate('color')
            bpy.ops.ed.undo_push(message="Before")
            assert bpy.ops.material.smart_mask(kind=key) == {'FINISHED'}
            assert {image.name.split('.')[0] for image in maps()} == set(required), key
            masked = evaluate('color')
            assert not np.allclose(plain, masked, atol=.01), f"{key} changes nothing"
            bpy.ops.ed.undo_push(message="Mask")
            bpy.ops.ed.undo()
            assert len(bpy.context.object.active_material.native_paint.entries) == count
    print("PASS 18 smart masks from the menu operator", flush=True)


def reuse():
    stack = scene()
    bpy.ops.paint.native_layer(action='FILL', name="Paint")
    for key in ('WEAR', 'CHIPS', 'EDGE'):
        assert bpy.ops.material.smart_mask(kind=key) == {'FINISHED'}
    assert len(maps()) == 1
    bpy.context.object.data.vertices[0].co.x -= .5
    bpy.context.object.data.update()
    assert bpy.ops.material.smart_mask(kind='WEAR') == {'FINISHED'}
    assert len(maps()) == 2
    print("PASS maps are shared until the mesh changes", flush=True)


def materials():
    for key, name, _ in SMART_MATERIALS:
        stack = scene()
        before = evaluate('color')
        assert bpy.ops.material.smart_material(kind=key) == {'FINISHED'}
        folder = next(e for e in stack.entries if e.kind == 'GROUP' and e.role == key)
        assert folder.name == name
        layers = [e for e in stack.entries if e.parent_uid == folder.uid and e.kind == 'LAYER']
        assert len(layers) == 4
        result = evaluate('color')
        assert not np.allclose(before, result, atol=.01), key
        assert np.ptp(result[result[..., 3] > .99][:, :3], axis=0).max() > .02, f"{key} is one flat color"
    for key in ('offline-smart-002', 'offline-smart-003'):
        assert bpy.ops.material.smart_material(kind=key) == {'FINISHED'}
    assert all(not e.parent_uid for e in stack.entries if e.kind == 'GROUP')
    print("PASS five smart materials from the menu operator", flush=True)


def refusals():
    stack = scene()
    obj = bpy.context.object
    count = len(stack.entries)
    while obj.data.uv_layers:
        obj.data.uv_layers.remove(obj.data.uv_layers[0])
    try:
        result = bpy.ops.material.smart_mask(kind='WEAR')
    except RuntimeError as error:
        assert "Unwrap" in str(error)
        result = {'CANCELLED'}
    assert result == {'CANCELLED'} and len(stack.entries) == count and not maps()
    print("PASS a mesh without UVs is left alone", flush=True)


if __name__ == '__main__':
    masks()
    reuse()
    materials()
    refusals()
