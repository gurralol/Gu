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
    shot("split")
    assert area_of(ctx.screen, 'IMAGE_EDITOR').spaces.active.image == ctx.object.active_material.paint_stack.active.coverage
    assert area_of(ctx.screen, 'PROPERTIES').spaces.active.context == 'MATERIAL'
    assert ctx.image_paint_object
    assert bpy.ops.material.paint_layout(view='IMAGE_EDITOR') == {'FINISHED'}
    later(uv)


def uv():
    assert bpy.context.screen.show_fullscreen and area_of(bpy.context.screen, 'IMAGE_EDITOR')
    with bpy.context.temp_override(area=area_of(bpy.context.screen, 'IMAGE_EDITOR')):
        assert bpy.ops.material.paint_layout(view='SPLIT') == {'FINISHED'}
    later(three)


def three():
    assert not bpy.context.screen.show_fullscreen
    bpy.context.preferences.view.ui_scale = 1.25
    assert bpy.ops.material.paint_layout(view='VIEW_3D') == {'FINISHED'}
    later(back)


def back():
    assert bpy.context.screen.show_fullscreen
    with bpy.context.temp_override(area=area_of(bpy.context.screen, 'VIEW_3D')):
        bpy.ops.material.paint_layout(view='SPLIT')
    later(finish)


def finish():
    shot('split-large')
    assert not bpy.context.screen.show_fullscreen
    assert bpy.ops.material.paint_workspace() == {'FINISHED'}
    assert len(bpy.data.workspaces) == len(original)+1
    print("PASS optional workspace and three layouts")
    bpy.ops.wm.quit_blender()


later(start, 1)
