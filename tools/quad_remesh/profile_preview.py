# SPDX-License-Identifier: GPL-2.0-or-later
"""Run in a fresh Linux UI with --factory-startup --enable-event-simulate.

Pass -- followed by a frozen OBJ from fixtures.py and a new screenshot path.
The script replaces the startup scene and quits this test instance.
"""
from pathlib import Path
import sys
import time
import traceback

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests/python/sculpt_paint"))
from quad_remesh_ui import event, keypress, running, viewport, wire_pixels


def report(label, start):
    memory = {line.split()[0].rstrip(":"): int(line.split()[1]) for line in
              Path("/proc/self/status").read_text().splitlines() if line.startswith(("VmRSS:", "VmHWM:"))}
    print(label, round(time.monotonic() - start, 3), "s", memory, "KiB", flush=True)


def profile():
    path, shot = map(Path, sys.argv[sys.argv.index("--") + 1:])
    assert not shot.exists()
    yield from keypress('ESC')
    with bpy.context.temp_override(**viewport()):
        bpy.ops.object.select_all(action='SELECT')
        bpy.ops.object.delete()
        bpy.ops.wm.obj_import(filepath=str(path), forward_axis='Y', up_axis='Z')
        bpy.ops.object.mode_set(mode='SCULPT')
        bpy.ops.view3d.view_axis(type='FRONT')
        view = bpy.context.space_data
        view.overlay.show_floor = False
        view.overlay.show_axis_x = view.overlay.show_axis_y = False
        view.region_3d.view_distance = 3.75
        view.region_3d.view_location = (0, 0, 0)
    yield 1
    event('MOUSEMOVE', 'NOTHING', dx=250)
    yield .2
    assert wire_pixels() < 25
    report("Before", time.monotonic())
    for i in range(3):
        start = time.monotonic()
        with bpy.context.temp_override(**viewport()):
            assert bpy.ops.object.quad_copy('INVOKE_DEFAULT', True, target_faces=5000,
                                            symmetry='NONE') == {'RUNNING_MODAL'}
        report("Capture", start)
        while time.monotonic() - start < 120:
            yield .3
            if wire_pixels() > 25:
                break
        else:
            raise TimeoutError("Missing wire preview")
        report("First visible", start)
        if i == 0:
            with bpy.context.temp_override(**viewport()):
                bpy.ops.screen.screenshot(filepath=str(shot))
            start = time.monotonic()
            yield from keypress('R')
            while running() and time.monotonic() - start < 120:
                yield from keypress('RET')
            assert not running()
            report("Retry through acceptance", start)
            copy = bpy.data.objects["Quad Copy"]
            print("Actual", len(copy.data.polygons), flush=True)
            copy.hide_set(True)
        else:
            yield from keypress('ESC')
            assert not running()
        yield .4
        report("After", start)
    print("PASS preview profile", flush=True)


def advance():
    try:
        return next(steps)
    except StopIteration:
        pass
    except Exception:
        traceback.print_exc()
    bpy.ops.wm.quit_blender()


if __name__ == "__main__":
    steps = profile()
    bpy.context.preferences.view.show_splash = False
    bpy.app.timers.register(advance, first_interval=1)
