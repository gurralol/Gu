# SPDX-License-Identifier: GPL-2.0-or-later
"""Foreground transfer preview and repair. Pass --enable-event-simulate -- output_dir."""
from pathlib import Path
import sys
import bpy

sys.path.insert(0, str(Path(__file__).parent))
from workspace_live import later, shot
from transfer_test import fixture, ctx


def escape():
    for value in ('PRESS', 'RELEASE'):
        ctx.window.event_simulate(type='ESC', value=value)


def start():
    escape()
    later(enter)


def enter():
    global source, dest
    source, dest = fixture()
    props = next(a for a in ctx.screen.areas if a.type == 'PROPERTIES')
    props.spaces.active.context = 'MATERIAL'
    later(dialog)


def dialog():
    area = next(a for a in ctx.screen.areas if a.type == 'VIEW_3D')
    with ctx.temp_override(area=area, region=next(r for r in area.regions if r.type == 'WINDOW')):
        bpy.ops.material.paint_transfer('INVOKE_DEFAULT')
    later(cancel)


def cancel():
    shot('transfer-'+str(ctx.preferences.view.ui_scale))
    escape()
    later(preview)


def preview():
    assert ctx.object == source and dest.active_material.name == "Previous"
    if ctx.preferences.view.ui_scale < 1.2:
        ctx.preferences.view.ui_scale = 1.25
        later(dialog)
        return
    assert bpy.ops.material.paint_transfer() == {'FINISHED'}
    bpy.ops.material.paint_workspace()
    later(review, 1.3)


def review():
    assert ctx.object == dest
    assert bpy.ops.material.transfer_review(action='SHOW') == {'FINISHED'}
    later(done)


def done():
    assert next(a for a in ctx.screen.areas if a.type == 'IMAGE_EDITOR').spaces.active.image.get('_gu_paint_lock')
    shot("transfer-review")
    assert bpy.ops.material.transfer_review(action='ACCEPT') == {'FINISHED'}
    assert bpy.ops.material.transfer_review(action='ACCEPT') == {'CANCELLED'}
    print("PASS live dialog, cancel, UV transfer guide and accept")
    bpy.ops.wm.quit_blender()


later(start, .65)
