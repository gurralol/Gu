# SPDX-License-Identifier: GPL-2.0-or-later
"""Run in a disposable foreground factory session with --enable-event-simulate -- DIR."""
import sys
import traceback
from pathlib import Path

import bpy


def step(callback):
    def run():
        try:
            callback()
        except Exception:
            traceback.print_exc()
            bpy.ops.wm.quit_blender()
    bpy.app.timers.register(run, first_interval=.55)


def escape():
    for value in ('PRESS', 'RELEASE'):
        bpy.context.window.event_simulate(type='ESC', value=value)


def start():
    escape()
    step(setup)


def setup():
    stack = bpy.context.object.active_material.paint_stack
    stack.resolution = 64
    bpy.ops.material.paint_stack_setup(editable=True)
    stack.active.name = "Coat"
    bpy.ops.material.paint_layer_add()
    stack.active.name = "Scratches"
    uid = stack.active.uid
    bpy.ops.material.paint_layer_add()
    stack.active.name = "Bare metal"
    assert bpy.ops.material.paint_reference(source=uid, name="Exposed areas") == {'FINISHED'}
    stack.active_index = 1
    assert bpy.ops.material.paint_layer_edit(action='UP') == {'CANCELLED'}
    step(dialog)


def dialog():
    area = next(a for a in bpy.context.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    with bpy.context.temp_override(area=area, region=region):
        assert bpy.ops.material.paint_layer_edit('INVOKE_DEFAULT', action='REMOVE') == {'RUNNING_MODAL'}
    step(cancel)


def cancel():
    scale = bpy.context.preferences.view.ui_scale
    bpy.ops.screen.screenshot(filepath=str(Path(sys.argv[-1]) / f"references-{scale:.1f}.png"))
    escape()
    if scale < 1.2:
        bpy.context.preferences.view.ui_scale = 1.25
        step(dialog)
    else:
        step(check)


def check():
    stack = bpy.context.object.active_material.paint_stack
    assert len(stack.layers) == 3 and stack.active.name == 'Scratches'
    assert bpy.ops.material.paint_layer_edit(action='REMOVE', resolve='FREEZE') == {'FINISHED'}
    assert stack.layers[1].effects[0].frozen.packed_file
    print("PASS reference cancel and freeze")
    bpy.ops.wm.quit_blender()


step(start)
