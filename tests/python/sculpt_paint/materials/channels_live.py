# SPDX-License-Identifier: GPL-2.0-or-later
"""Foreground factory startup with --enable-event-simulate -- DIR."""
import sys
import traceback
from pathlib import Path

import bpy
from bl_operators import material_recipe


def step(callback):
    def run():
        try:
            callback()
        except Exception:
            traceback.print_exc()
            bpy.ops.wm.quit_blender()
    bpy.app.timers.register(run, first_interval=.45)


def key(name):
    for value in ('PRESS', 'RELEASE'):
        bpy.context.window.event_simulate(type=name, value=value)


def start():
    key('ESC')
    material_recipe.apply_base(bpy.context, resolution=64)
    props = next(a for a in bpy.context.screen.areas if a.type == 'PROPERTIES')
    props.spaces.active.context = 'MATERIAL'
    step(dialog)


def dialog():
    area = next(a for a in bpy.context.screen.areas if a.type == 'PROPERTIES')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    with bpy.context.temp_override(area=area, region=region):
        assert bpy.ops.material.paint_output_add('INVOKE_DEFAULT', role='opacity') == {'RUNNING_MODAL'}
    step(close)


def close():
    prefs = bpy.context.preferences.view
    path = Path(sys.argv[-1]) / f"output-channel-{prefs.ui_scale:.1f}.png"
    bpy.ops.screen.screenshot(filepath=str(path))
    if prefs.ui_scale < 1.2:
        key('ESC')
        prefs.ui_scale = 1.25
        step(dialog)
    else:
        key('RET')
        step(check)


def check():
    mat = bpy.context.object.active_material
    item, = mat.paint_stack.active.material_outputs
    assert item.name == 'opacity'
    item.scalar = .3
    target = mat.node_tree.nodes.active
    assert bpy.ops.material.paint_output_inspect(role='opacity') == {'FINISHED'}
    assert bpy.ops.material.paint_proof(channel='CLOSE') == {'FINISHED'}
    assert mat.node_tree.nodes.active == target
    bpy.ops.ed.undo_push(message="Before output removal")
    assert bpy.ops.material.paint_output_remove('EXEC_DEFAULT', True, role='opacity') == {'FINISHED'}
    assert bpy.ops.ed.undo() == {'FINISHED'}
    assert 'opacity' in bpy.context.object.active_material.paint_stack.active.material_outputs
    print("PASS output channel add, cancel, inspect, return and undo")
    bpy.ops.wm.quit_blender()


step(start)
