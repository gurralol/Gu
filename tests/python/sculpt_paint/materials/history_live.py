# SPDX-License-Identifier: GPL-2.0-or-later
"""Foreground recording in the optional workspace. Pass --enable-event-simulate -- output_dir."""
from pathlib import Path
import sys
import bpy
from bl_operators import material_history as h

sys.path.insert(0, str(Path(__file__).parent))
from workspace_live import later, shot


def stack():
    return bpy.context.object.active_material.paint_stack


def start():
    for value in ('PRESS', 'RELEASE'):
        bpy.context.window.event_simulate(type='ESC', value=value)
    later(enter)


def enter():
    stack().resolution = 128
    bpy.ops.material.paint_stack_setup(editable=True)
    bpy.ops.material.paint_workspace()
    later(toggle, 1.15)


def toggle():
    stack().active.locked = True
    assert bpy.ops.material.paint_record() == {'CANCELLED'}
    stack().active.locked = False
    bpy.ops.ed.undo_push(message="Paint")
    assert bpy.ops.material.paint_record() == {'FINISHED'}
    assert h.source(stack().active) == 'Recorded'
    later(undo)


def undo():
    shot('record')
    assert bpy.ops.ed.undo() == {'FINISHED'}
    later(large)


def large():
    assert h.source(stack().active) == 'Raster only'
    bpy.context.preferences.view.ui_scale = 1.25
    assert bpy.ops.material.paint_record() == {'FINISHED'}
    later(finish, .95)


def finish():
    shot("record-large")
    assert h.source(stack().active) == 'Recorded'
    print("PASS canvas history workspace, lock and undo")
    bpy.ops.wm.quit_blender()


later(start, .65)
