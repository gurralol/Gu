# SPDX-License-Identifier: GPL-2.0-or-later
"""Factory foreground Material Paint workspace test. Run with --enable-event-simulate -- DIR."""
from pathlib import Path
import sys
import traceback
import bpy
from bl_operators.material_workspace import area_of


def later(fn, delay=.55):
    def run():
        try:
            fn()
        except BaseException:
            traceback.print_exc()
            bpy.ops.wm.quit_blender()
    bpy.app.timers.register(run, first_interval=delay)


def shot(name):
    bpy.ops.screen.screenshot(filepath=str(Path(sys.argv[-1]) / (name + ".png")))


def start():
    for value in ('PRESS', 'RELEASE'):
        bpy.context.window.event_simulate(type='ESC', value=value)
    later(enter)


def enter():
    global original
    original = set(bpy.data.workspaces)
    bpy.context.object.active_material.paint_stack.resolution = 128
    assert bpy.ops.material.apply_steel() == {'FINISHED'}
    assert bpy.ops.material.paint_workspace() == {'FINISHED'}
    later(split, 1)


def split():
    ctx = bpy.context
    assert ctx.workspace.name == 'Material Paint' and original <= set(bpy.data.workspaces)

    event = ctx.window.event_simulate
    event(type='MOUSEMOVE', value='NOTHING', x=1012, y=259)
    event(type='LEFTMOUSE', value='PRESS', x=1012, y=259)
    later(moving)

def moving():
    assert any(o.bl_idname == "MATERIAL_OT_paint_organize" for o in bpy.context.window.modal_operators)
    event = bpy.context.window.event_simulate
    for dy in (2, 6, 12, 16, 20, 23):
        event(type='MOUSEMOVE', value='NOTHING', x=1012, y=259 + dy)
    later(release)

def release():
    bpy.context.window.event_simulate(type='LEFTMOUSE', value='RELEASE', x=1012, y=282)
    later(check)

def check():
    stack = bpy.context.object.active_material.paint_stack
    assert stack.layers[1].recipe_role == 'base'
    with bpy.context.temp_override(area=area_of(bpy.context.screen, 'VIEW_3D')):
        bpy.ops.ed.undo()
        assert bpy.context.object.active_material.paint_stack.layers[0].recipe_role == 'base'
    print('PASS layer grip drag and undo')
    bpy.ops.wm.quit_blender()

later(start, 1)
