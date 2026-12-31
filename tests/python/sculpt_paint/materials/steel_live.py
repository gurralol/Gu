# SPDX-License-Identifier: GPL-2.0-or-later
"""Foreground Layer panel and material preview with --enable-event-simulate -- DIR."""
import sys
import traceback
from pathlib import Path

import bpy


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
        bpy.ops.mesh.primitive_cube_add()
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
    step(lambda: show("steel-controls", inspect))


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
