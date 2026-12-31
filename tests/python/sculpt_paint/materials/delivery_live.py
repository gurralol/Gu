# SPDX-License-Identifier: GPL-2.0-or-later
"""Run from Layout with --enable-event-simulate -- STEP SCREENSHOT_DIR."""
from pathlib import Path
import sys
import traceback

import bpy
from bl_operators.material_workspace import area_of

sys.path.insert(0, str(Path(__file__).parent))
case, folder = sys.argv[-2:]
ctx = bpy.context


def window(kind):
    area = area_of(ctx.screen, kind)
    return ctx.temp_override(area=area, region=next(r for r in area.regions if r.type == 'WINDOW'))


def shot(name):
    bpy.ops.screen.screenshot(filepath=str(Path(folder)/(case+'-'+name+'.png')))


def key(name):
    for value in ('PRESS', 'RELEASE'):
        ctx.window.event_simulate(type=name, value=value)


def run():
    key('ESC')
    yield .45
    from importlib import import_module
    task = import_module("delivery_" + case)
    yield from task.live(ctx, window, shot, key, Path(folder))
    print("PASS foreground", case, flush=True)


def step():
    try:
        return next(test)
    except StopIteration:
        pass
    except BaseException:
        traceback.print_exc()
    bpy.ops.wm.quit_blender()


test = run()
bpy.app.timers.register(step, first_interval=.55)
