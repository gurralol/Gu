# SPDX-License-Identifier: GPL-2.0-or-later
"""Foreground Quad Remesh test. Run with --factory-startup --enable-event-simulate."""

import importlib.util
from pathlib import Path
import time
import traceback

import bpy
import numpy as np


# Reuse the Quad Copy viewport events and wireframe sampling. The modifier and sculpt
# test directories both contain files named quad_remesh.py and quad_remesh_ui.py.
script = Path(__file__).resolve().parents[2] / "sculpt_paint" / "quad_remesh_ui.py"
spec = importlib.util.spec_from_file_location("sculpt_quad_copy_ui", script)
ui = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ui)

UPDATE = "OBJECT_OT_quad_remesh_update"
GUIDES = "OBJECT_OT_quad_remesh_guides"


def running(operator):
    return any(op.bl_idname == operator for op in bpy.context.window.modal_operators)


def launch(operator):
    # Invoke from the Properties editor with the pointer there, just like pressing
    # the modifier's button. The guide operator must find its own 3D Viewport.
    window = bpy.context.window
    area = next(a for a in window.screen.areas if a.type == 'PROPERTIES')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    area.spaces.active.context = 'MODIFIER'
    window.event_simulate(type='MOUSEMOVE', value='NOTHING',
                          x=region.x + region.width // 2, y=region.y + region.height // 2)
    yield .2
    with bpy.context.temp_override(window=window, area=area, region=region):
        assert bpy.context.mode == 'OBJECT'
        modifier = bpy.context.object.modifiers["Quad Remesh"]
        if operator == UPDATE:
            status = bpy.ops.object.quad_remesh_update('INVOKE_DEFAULT', True, modifier=modifier.name)
        else:
            status = bpy.ops.object.quad_remesh_guides('INVOKE_DEFAULT', True, modifier=modifier.name)
        assert status == {'RUNNING_MODAL'}, status
    assert running(operator)


def wait_finished(operator, key=None):
    deadline = time.monotonic() + 60
    while running(operator) and time.monotonic() < deadline:
        # While solving, Enter is ignored and Esc first requests cancellation.
        if key:
            yield from ui.keypress(key)
        yield .35
    assert not running(operator), f"{operator} did not finish"
    yield .25


def wait_preview():
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        yield .35
        assert running(GUIDES), "Guide editing closed before an explicit commit"
        if ui.wire_pixels() > 25:
            return
    raise AssertionError("Opening Edit Guides & Density did not start a wireframe preview")


def paint(key, dy):
    yield from ui.keypress(key)
    # Leave the cursor outside the sampled rectangle for both screenshots so the
    # circular brush outline cannot satisfy the paint assertion.
    ui.event('MOUSEMOVE', 'NOTHING', 190, 0)
    yield .25
    before = ui.center_pixels()
    yield from ui.draw(dy=dy)
    ui.event('MOUSEMOVE', 'NOTHING', 190, 0)
    yield .25
    delta = np.max(np.abs(ui.center_pixels() - before), axis=2)
    assert np.count_nonzero(delta > .05) > 10, f"No visible paint after {key}"


def saved_result():
    obj = bpy.data.objects["Ellipsoid"]
    assert bpy.context.view_layer.objects.active == obj and obj.mode == 'OBJECT'
    assert set(bpy.data.objects.keys()) == {obj.name}, "Modifier created another object"
    mod = obj.modifiers["Quad Remesh"]
    mesh = obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
    assert len(mesh.polygons) == mod.quad_count > 0
    return ui.check_quads(mesh)


def test():
    yield from ui.keypress('ESC')
    with bpy.context.temp_override(**ui.viewport()):
        bpy.ops.object.select_all(action='SELECT')
        bpy.ops.object.delete()
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=5, radius=2)
        obj = bpy.context.object
        obj.name = "Ellipsoid"
        for vertex in obj.data.vertices:
            vertex.co.x *= .84
            vertex.co.z *= 1.3
        obj.data.update()
        original = ui.positions(obj.data)
        mod = obj.modifiers.new("Quad Remesh", 'QUAD_REMESH')
        mod.target_faces = 500
        mod.symmetry = 'NONE'
        mod.guide_strength = .75
        bpy.ops.ed.undo_push(message="Ellipsoid with empty Quad Remesh")
        bpy.ops.view3d.view_selected()
        bpy.context.space_data.region_3d.view_distance = 8.0
    yield .7
    assert mod.quad_count == 0
    yield from launch(UPDATE)
    yield from wait_finished(UPDATE)
    automatic = saved_result()
    np.testing.assert_array_equal(original, ui.positions(obj.data))
    print("PASS automatic modifier update from Properties", flush=True)

    mod.target_faces = 5000
    yield from launch(UPDATE)
    yield from wait_finished(UPDATE, 'ESC')
    np.testing.assert_array_equal(automatic, saved_result())
    mod.target_faces = 500
    print("PASS cancelling an update keeps the previous quads", flush=True)

    yield from launch(GUIDES)
    yield from wait_finished(GUIDES, 'ESC')
    np.testing.assert_array_equal(automatic, saved_result())
    print("PASS cancel keeps the saved modifier result", flush=True)

    yield from launch(GUIDES)
    yield from wait_preview()
    hud = next(region for region in ui.viewport()["area"].regions if region.type == 'HUD')
    assert hud.height > 100 and hud.width > 100, "Missing native guide panel"
    session = next(op for op in bpy.context.window.modal_operators if op.bl_idname == GUIDES)
    assert session.properties.quality == mod.quality == 4
    session.properties.quality = 1
    yield .25
    yield from ui.keypress('RET')
    assert running(GUIDES) and mod.quality == 4, "A pending setting replaced the saved result"
    yield from paint('G', 10)
    yield from ui.keypress('RIGHT_BRACKET')
    yield from paint('D', -25)
    yield from ui.keypress('RET')
    assert running(GUIDES), "An outdated preview was accepted"
    # The modifier is temporarily bypassed to paint on the original input.
    np.testing.assert_array_equal(original, ui.positions(
        obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).data))
    yield from ui.keypress('R')
    yield from wait_finished(GUIDES, 'RET')
    edited = saved_result()
    assert not np.array_equal(automatic, edited), "Guide and density edits had no effect"
    assert abs(mod.guide_strength - .8) < 1e-5
    assert mod.quality == 1, "Accepting a fast preview must keep its quality"
    np.testing.assert_array_equal(original, ui.positions(obj.data))
    print("PASS guide and density strokes, stale preview, retry and modifier commit", flush=True)

    with bpy.context.temp_override(**ui.viewport()):
        assert bpy.ops.ed.undo() == {'FINISHED'}
    yield .5
    np.testing.assert_array_equal(automatic, saved_result())
    assert bpy.data.objects["Ellipsoid"].modifiers["Quad Remesh"].guide_strength == .75
    assert bpy.data.objects["Ellipsoid"].modifiers["Quad Remesh"].quality == 4
    with bpy.context.temp_override(**ui.viewport()):
        assert bpy.ops.ed.redo() == {'FINISHED'}
    yield .5
    np.testing.assert_array_equal(edited, saved_result())
    assert bpy.data.objects["Ellipsoid"].modifiers["Quad Remesh"].quality == 1
    # Undo/redo passes through DNA serialization. Rebuilding the same result
    # after redo requires both the painted weights and the saved guide stroke.
    yield from launch(UPDATE)
    yield from wait_finished(UPDATE)
    np.testing.assert_array_equal(edited, saved_result())
    np.testing.assert_array_equal(original, ui.positions(bpy.data.objects["Ellipsoid"].data))
    # An unchanged result is ready as soon as the guide editor opens. A single
    # Esc must leave immediately, without cancelling a redundant solve first.
    yield from launch(GUIDES)
    yield .45
    assert ui.wire_pixels() > 25
    yield from ui.keypress('ESC')
    yield from wait_finished(GUIDES)
    np.testing.assert_array_equal(edited, saved_result())
    print("PASS reusing saved preview with painted controls", flush=True)
    print("PASS Quad Remesh modifier viewport and undo/redo", flush=True)


def advance():
    try:
        return float(next(steps))
    except StopIteration:
        pass
    except Exception:
        traceback.print_exc()
    bpy.ops.wm.quit_blender()


if __name__ == "__main__":
    steps = test()
    bpy.context.preferences.view.show_splash = False
    bpy.app.timers.register(advance, first_interval=1)
