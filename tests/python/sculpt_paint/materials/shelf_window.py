# SPDX-License-Identifier: GPL-2.0-or-later
"""Run in a disposable factory window with --enable-event-simulate -p 0 0 1280 940."""
from pathlib import Path
import sys
import tempfile
import traceback

import bpy
from bl_operators.material_shelf import register_library

sys.path.insert(0, str(Path(__file__).parent))
from shelf import make_pack

folder = tempfile.TemporaryDirectory()


def step(callback, interval=.75):
    def go():
        try:
            callback()
        except BaseException:
            traceback.print_exc()
            folder.cleanup()
            bpy.ops.wm.quit_blender()
    bpy.app.timers.register(go, first_interval=interval)


def viewport():
    area = next(a for a in bpy.context.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    return bpy.context.temp_override(area=area, region=region)


def event(kind, value='NOTHING', **kwargs):
    bpy.context.window.event_simulate(type=kind, value=value, **kwargs)


def start():
    event('ESC', 'PRESS')
    event('ESC', 'RELEASE')
    step(setup)


def setup():
    with viewport():
        obj = bpy.context.object
        obj.active_material.paint_stack.resolution = 128
        bpy.ops.material.paint_stack_setup()
        bpy.ops.paint.texture_paint_toggle()
        bpy.ops.material.paint_stack_select()
        root = Path(folder.name)
        make_pack(root)
        register_library(bpy.context, root)
    event('MOUSEMOVE', x=580, y=715)
    step(show)


def show():
    with viewport():
        assert bpy.ops.wm.call_asset_shelf_popover('INVOKE_DEFAULT', name='VIEW3D_AST_material_paint') == {'INTERFACE'}
    step(click)


def click():
    event('MOUSEMOVE', x=293, y=705)
    event('LEFTMOUSE', 'PRESS', x=293, y=705)
    event('LEFTMOUSE', 'RELEASE', x=293, y=705)
    step(verify)


def verify():
    assert bpy.context.tool_settings.image_paint.brush.name == "Steel Draw"
    print("PASS material shelf brush click", flush=True)
    folder.cleanup()
    bpy.ops.wm.quit_blender()


if __name__ == '__main__':
    step(start)
