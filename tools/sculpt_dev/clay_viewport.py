# SPDX-License-Identifier: GPL-2.0-or-later
"""Foreground clay checks on a copy of a gallery mesh. Run from a fresh factory session."""
import argparse
import json
import math
from pathlib import Path
import sys
import time
import traceback

import blf
import bpy
import numpy as np
from bpy_extras.view3d_utils import location_3d_to_region_2d
from mathutils import Quaternion, Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests/python/sculpt_paint"))
from native_sculpt import positions, set_view3d_context_override
from bl_ui.sculpt_families import stroke_running

clock = time.perf_counter
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("study", type=Path)
parser.add_argument("--pen", action="store_true")
args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
if (bpy.app.background or "--factory-startup" not in sys.argv or bpy.data.filepath or
        not args.study.is_file()):
    raise RuntimeError("Start a separate factory session and supply a gallery .blend file")
if args.pen == ("--enable-event-simulate" in sys.argv):
    raise RuntimeError("Use --enable-event-simulate for automated trials only")

# The splash is created after command-line scripts, before the first timer.
bpy.context.preferences.view.show_splash = False
bpy.context.preferences.filepaths.use_auto_save_temporary_files = False

# Coordinates on the pad and cheeks of the three editable study meshes.
centers = {"Palm": (-.15, -.22, -.43), "Sunstone": (.36, -.75, -.15), "Sienna": (.39, -.75, -.04)}
brushes = ("Clay", "Clay Buildup")
ctx = bpy.context.copy()
set_view3d_context_override(ctx)
window, area, region = (ctx[k] for k in ("window", "area", "region"))
override = dict(window=window, area=area, region=region)
handler = None
message = ""
armed = False
down = False
released = False
first_draw = None
samples = []
press = None
tilt = False


class SCULPT_OT_clay_contact_probe(bpy.types.Operator):
    """Observe only a press and its tablet samples in this test viewport"""
    bl_idname = "sculpt.clay_contact_probe"
    bl_label = "Clay Contact Check"
    bl_options = {'INTERNAL', 'MODAL_PRIORITY'}

    def invoke(self, context, event):
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def modal(self, context, event):
        global down, released, press, tilt
        if not armed or context.window != window:
            return {'PASS_THROUGH'}
        if event.type == 'LEFTMOUSE':
            if event.value == 'PRESS' and not down and not released:
                if (region.x <= event.mouse_x < region.x + region.width and
                        region.y <= event.mouse_y < region.y + region.height):
                    down = True
                    press = clock()
            elif event.value == 'RELEASE' and down:
                down = False
                released = True
        if down and event.is_tablet and event.type in {'LEFTMOUSE', 'MOUSEMOVE', 'INBETWEEN_MOUSEMOVE'}:
            samples.append(event.pressure)
            tilt |= any(event.tilt)
        return {'PASS_THROUGH'}


def draw():
    global first_draw
    if bpy.context.region != region:
        return
    if armed and press is not None and first_draw is None:
        first_draw = clock()
    if args.pen and message:
        blf.size(0, 19)
        blf.color(0, 1, .84, .48, 1)
        blf.enable(0, blf.SHADOW)
        blf.shadow(0, 5, 0, 0, 0, 1)
        blf.position(0, (region.width - blf.dimensions(0, message)[0]) / 2, region.height - 65, 0)
        blf.draw(0, message)
        blf.disable(0, blf.SHADOW)


def load_mesh():
    # Append only into this throwaway session. The source path is never a save target.
    with bpy.data.libraries.load(str(args.study), link=False) as (source, target):
        target.scenes = [source.scenes[0]]
    obj = target.scenes[0].view_layers[0].objects.active
    assert obj and obj.type == 'MESH' and '_bp_sculpt_layers' in obj.data
    for existing in bpy.context.scene.objects:
        existing.select_set(False)
        existing.hide_set(True)
    bpy.context.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    obj.use_mesh_mirror_x = False
    bpy.context.view_layer.update()
    view = area.spaces.active.region_3d
    view.view_rotation = Quaternion((1, 0, 0), math.pi / 2)
    view.view_perspective = 'ORTHO'
    view.view_location = Vector(centers[args.study.stem])
    view.view_distance = 3.6 if args.study.stem == 'Palm' else 2.4
    area.spaces.active.overlay.show_overlays = False
    bpy.ops.object.mode_set(mode='SCULPT')
    assert bpy.ops.sculpt.layer_edit(action='ADD', name='Contact check') == {'FINISHED'}
    bpy.ops.ed.undo_push(message="Contact check")


def run():
    global handler, message, armed, press, first_draw, released, tilt
    with bpy.context.temp_override(**override):
        load_mesh()
        bpy.utils.register_class(SCULPT_OT_clay_contact_probe)
        assert bpy.ops.sculpt.clay_contact_probe('INVOKE_DEFAULT') == {'RUNNING_MODAL'}
        handler = bpy.types.SpaceView3D.draw_handler_add(draw, (), 'WINDOW', 'POST_PIXEL')
    yield 1.
    point = location_3d_to_region_2d(region, area.spaces.active.region_3d, Vector(centers[args.study.stem]))

    def send(key, value='PRESS', dx=0):
        window.event_simulate(type=key, value=value,
                              x=region.x + round(point.x) + dx, y=region.y + round(point.y))

    if not args.pen:
        send('ESC')
        yield .2

    def mesh():
        return bpy.context.object.data

    for index, name in enumerate(brushes):
        with bpy.context.temp_override(**override):
            variant = 'Soft Clay' if name == 'Clay' else name
            assert bpy.ops.sculpt.choose_variant(variant=variant) == {'FINISHED'}
            brush = bpy.context.tool_settings.sculpt.brush
            assert brush.name == name and brush.sculpt_settings.clay_stroke_limit == 0
            brush.use_unified_size = False
            brush.size = 82 if args.pen else 48
            bpy.ops.ed.undo_push(message="Before " + name)
        yield .3
        before = positions(mesh())
        deadline = clock() + 300
        done = False
        while not done:
            press = first_draw = None
            released = tilt = False
            samples.clear()
            message = f"{index + 1} / 2    {name}    ·    Draw on the surface, light to firm, then lift"
            if not args.pen:
                send('MOUSEMOVE', 'NOTHING', -38)
                yield .2
            armed = True
            area.tag_redraw()
            print("READY", name, flush=True)
            if args.pen:
                while not released or stroke_running(window):
                    if clock() > deadline and not down:
                        raise TimeoutError("Pen check timed out")
                    yield .03
            else:
                send('LEFTMOUSE', dx=-38)
                yield .25
                assert press and first_draw and np.any(positions(mesh()) != before), name
                for x in range(-34, 39, 4):
                    send('MOUSEMOVE', 'NOTHING', x)
                    yield .02
                send('LEFTMOUSE', 'RELEASE', 38)
            yield .3
            while args.pen and stroke_running(window):
                yield .05
            armed = False
            if not args.pen:
                assert released and first_draw and not stroke_running(window)
            after = positions(mesh())
            assert np.isfinite(after).all()
            moved = int(np.count_nonzero(np.any(before != after, axis=1)))
            measured = [p for p in samples if p > 0]
            active = bpy.context.tool_settings.sculpt.brush.name
            done = active == name and moved > 0 and first_draw is not None and (
                not args.pen or (len(measured) >= 2 and max(measured) > min(measured)))
            result = dict(study=args.study.stem, brush=active, points=len(before), moved=moved,
                          press_ms=round((first_draw - press) * 1000, 2) if first_draw else None,
                          input='simulated' if not args.pen else 'tablet' if measured else 'no tablet',
                          samples=len(measured), low=min(measured, default=None), high=max(measured, default=None),
                          tilt=tilt, accepted=done)
            print("CONTACT", json.dumps(result), flush=True)
            if not args.pen:
                assert done
            if not done:
                message = f"Try again with {name}. Vary pressure on the mesh."
                area.tag_redraw()
                yield 1.5
                before = after
            else:
                message = "Stroke received. Please wait…"
                area.tag_redraw()
        if not args.pen:
            for op, expected in ((bpy.ops.ed.undo, before), (bpy.ops.ed.redo, after), (bpy.ops.ed.undo, before)):
                with bpy.context.temp_override(**override):
                    assert op() == {'FINISHED'}
                yield .25
                np.testing.assert_allclose(positions(mesh()), expected, atol=1e-6)
    message = "Both strokes received. Closing the test window."
    area.tag_redraw()
    print("PASS clay contact", args.study.stem, flush=True)
    yield 1. if args.pen else .1


steps = run()


def advance():
    try:
        return next(steps)
    except StopIteration:
        pass
    except Exception:
        traceback.print_exc()
    if handler:
        bpy.types.SpaceView3D.draw_handler_remove(handler, 'WINDOW')
    bpy.ops.wm.quit_blender()


bpy.app.timers.register(advance, first_interval=.8)
