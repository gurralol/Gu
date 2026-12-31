# SPDX-License-Identifier: GPL-2.0-or-later
"""Foreground resolution inspection, cancel and undo. Use --enable-event-simulate -- output_dir."""
from pathlib import Path
import sys
import bpy

sys.path.insert(0, str(Path(__file__).parent))
from workspace_live import later, shot
from history_live import stack


def start():
    escape()
    later(enter)


def escape():
    for value in ('PRESS', 'RELEASE'):
        bpy.context.window.event_simulate(type='ESC', value=value)


def enter():
    stack().resolution = 128
    bpy.ops.material.paint_stack_setup(editable=True)
    bpy.ops.material.paint_workspace()
    later(dialog, 1.15)


def dialog():
    assert stack().resolution == 128
    props = next(a for a in bpy.context.screen.areas if a.type == 'PROPERTIES')
    with bpy.context.temp_override(area=props, region=next(r for r in props.regions if r.type == 'WINDOW')):
        assert bpy.ops.material.paint_resolution('INVOKE_DEFAULT') == {'RUNNING_MODAL'}
    later(cancel)


def cancel():
    shot('resolution-'+str(bpy.context.preferences.view.ui_scale))
    escape()
    later(increase)


def increase():
    assert stack().resolution == 128
    if bpy.context.preferences.view.ui_scale < 1.2:
        bpy.context.preferences.view.ui_scale = 1.25
        later(dialog)
    else:
        assert bpy.ops.material.paint_resolution(size=128) == {'CANCELLED'}
        bpy.ops.ed.undo_push(message="Original")
        assert bpy.ops.material.paint_resolution('EXEC_DEFAULT', True, size=256) == {'FINISHED'}
        later(undo)


def undo():
    assert stack().resolution == 256 and stack().active.coverage.size[0] == 256
    bpy.ops.ed.undo()
    later(check)


def check():
    assert stack().resolution == 128 and stack().active.coverage.size[0] == 128
    print("PASS change-resolution cancellation, apply and undo")
    bpy.ops.wm.quit_blender()


later(start, .65)
