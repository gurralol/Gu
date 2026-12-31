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
    material_recipe.apply_steel(bpy.context, resolution=64)
    props = next(a for a in bpy.context.screen.areas if a.type == 'PROPERTIES')
    props.spaces.active.context = 'MATERIAL'
    bpy.ops.ed.undo_push(message="Before flatten")
    step(dialog)


def dialog():
    area = next(a for a in bpy.context.screen.areas if a.type == 'PROPERTIES')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    with bpy.context.temp_override(area=area, region=region):
        assert bpy.ops.material.paint_flatten_copy('INVOKE_DEFAULT', action='FLATTEN') == {'RUNNING_MODAL'}
    step(close)


def close():
    prefs = bpy.context.preferences.view
    path = Path(sys.argv[-1]) / f"flatten-copy-{prefs.ui_scale:.1f}.png"
    bpy.ops.screen.screenshot(filepath=str(path))
    if prefs.ui_scale < 1.2:
        key('ESC')
        prefs.ui_scale = 1.25
        step(dialog)
    else:
        key('RET')
        step(check)


def check():
    stack = bpy.context.object.active_material.paint_stack
    assert len(stack.layers) == 1 and len(stack.original.paint_stack.layers) == 6
    assert stack.active.raster
    assert bpy.ops.ed.undo() == {'FINISHED'}
    assert bpy.context.object.active_material.paint_stack.active.recipe_role == 'scratch'
    assert bpy.ops.ed.redo() == {'FINISHED'}
    assert bpy.context.object.active_material.paint_stack.active.raster
    print("PASS flatten dialog, references, cancel, confirm, undo, redo")
    bpy.ops.wm.quit_blender()


step(start)
