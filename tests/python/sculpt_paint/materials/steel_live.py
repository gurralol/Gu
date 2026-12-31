# SPDX-License-Identifier: GPL-2.0-or-later
"""Foreground Layer panel and material preview with --enable-event-simulate -- DIR."""
import sys
import traceback
from pathlib import Path

import bpy
import numpy as np
from bl_operators.material_eval import effective_mask


def step(callback, delay=.5):
    def run():
        try:
            callback()
        except Exception:
            traceback.print_exc()
            bpy.ops.wm.quit_blender()
    bpy.app.timers.register(run, first_interval=delay)


def screenshot(name):
    bpy.ops.screen.screenshot(filepath=str(Path(sys.argv[-1]) / (name + ".png")))


def viewport():
    area = next(a for a in bpy.context.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    return bpy.context.temp_override(area=area, region=region)


def dismiss():
    for value in ('PRESS', 'RELEASE'):
        bpy.context.window.event_simulate(type='ESC', value=value)


def start():
    dismiss()
    step(setup)


def setup():
    with viewport():
        obj = bpy.context.object
        obj.data.uv_layers.remove(obj.data.uv_layers.active)
        assert not bpy.ops.material.apply_steel.poll()
        bpy.ops.object.delete()
        bpy.ops.mesh.primitive_cube_add()
        bpy.ops.view3d.view_axis(type='FRONT')
        bpy.ops.view3d.view_selected()
        obj = bpy.context.object
        obj.data.materials.append(bpy.data.materials.new('Panel'))
        obj.active_material.paint_stack.resolution = 128
        bpy.ops.paint.texture_paint_toggle()
    bpy.context.window.event_simulate(type='MOUSEMOVE', value='NOTHING', x=570, y=795)
    step(lambda: show("steel-setup", apply))


def show(name, callback):
    window = bpy.context.window
    scale = bpy.context.preferences.view.ui_scale
    x, y = round(715 * scale), window.height - round(65 * scale)
    for kind, value in (('MOUSEMOVE', 'NOTHING'), ('LEFTMOUSE', 'PRESS'), ('LEFTMOUSE', 'RELEASE')):
        window.event_simulate(type=kind, value=value, x=x, y=y)

    def capture():
        screenshot(name)
        dismiss()
        step(callback)
    step(capture)


def apply():
    with viewport():
        assert bpy.ops.material.apply_steel() == {'FINISHED'}
        mat = bpy.context.object.active_material
        assert mat.paint_stack.active.recipe_role == 'scratch'
        assert mat.node_tree.nodes.active.image == mat.paint_stack.active.coverage
        mat.paint_stack.groups[0].wear = .45
    step(lambda: show("steel-controls", stroke))


def stroke():
    with viewport():
        region = bpy.context.region
        x, y = region.x + region.width // 2, region.y + region.height // 2
        event = bpy.context.window.event_simulate
        event(type='MOUSEMOVE', value='NOTHING', x=x-70, y=y)
        event(type='LEFTMOUSE', value='PRESS', x=x-70, y=y)
        for i in range(-65, 75, 5):
            event(type='MOUSEMOVE', value='NOTHING', x=x+i, y=y+i//3)
        event(type='LEFTMOUSE', value='RELEASE', x=x+70, y=y+23)
    step(check_stroke, 1)


def check_stroke():
    # A real mouse stroke must propagate through the foreground handler without manual flushing.
    mat = bpy.context.object.active_material
    stack = mat.paint_stack
    assert max(stack.active.coverage.pixels[:][3::4]) > .1
    for layer in stack.layers:
        if not layer.effects:
            continue
        texture = next(n for n in mat.node_tree.nodes if n.get("paint_uid") == layer.uid and
                       n.get("paint_role") == "effect_texture")
        expected = effective_mask(stack, layer)
        if layer.recipe_role == 'rim':
            assert expected.max() > .1
        np.testing.assert_allclose(texture.image.pixels[:][3::4], expected.ravel(), atol=1e-5)
    print("PASS live scratch and mask updates")
    inspect()


def inspect():
    with viewport():
        assert bpy.ops.material.paint_proof(channel='roughness') == {'FINISHED'}
        assert not bpy.ops.material.paint_layer_add.poll()
    step(lambda: show("steel-preview", restore))


def restore():
    with viewport():
        assert bpy.ops.material.paint_proof(channel='CLOSE') == {'FINISHED'}
        mat = bpy.context.object.active_material
        assert mat.node_tree.nodes.active.image == mat.paint_stack.active.coverage
        assert bpy.ops.material.recipe_rebake() == {'FINISHED'}
    bpy.context.preferences.view.ui_scale = 1.25
    step(lambda: show("steel-large", finish))


def finish():
    print("PASS foreground Layers, UV guard, steel and export preview recovery")
    bpy.ops.wm.quit_blender()


step(start, 1)
