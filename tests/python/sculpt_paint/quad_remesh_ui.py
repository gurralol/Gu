# SPDX-License-Identifier: GPL-2.0-or-later
"""Foreground Quad Copy regression. Run with --factory-startup --enable-event-simulate."""

from pathlib import Path
import sys
import tempfile
import time
import traceback

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from quad_remesh import check_quads, positions, rejected, set_view3d_context_override


def viewport():
    ctx = bpy.context.copy()
    set_view3d_context_override(ctx)
    return {key: ctx[key] for key in ("window", "area", "region")}


def running():
    return any(op.bl_idname == "OBJECT_OT_quad_copy" for op in bpy.context.window.modal_operators)


def event(key, value='PRESS', dx=0, dy=0, **modifiers):
    ctx = viewport()
    region = ctx["region"]
    ctx["window"].event_simulate(type=key, value=value,
                                 x=region.x + region.width//2 + dx,
                                 y=region.y + region.height//2 + dy, **modifiers)


def keypress(key, **modifiers):
    event(key, **modifiers)
    event(key, 'RELEASE', **modifiers)
    yield .18


def draw(*, dy=0, **modifiers):
    event('MOUSEMOVE', 'NOTHING', 10, dy, **modifiers)
    yield .1
    event('LEFTMOUSE', 'PRESS', 10, dy, **modifiers)
    yield .1
    for x in range(15, 85, 5):
        event('MOUSEMOVE', 'NOTHING', x, dy, **modifiers)
        yield .025
    event('LEFTMOUSE', 'RELEASE', 85, dy, **modifiers)
    yield .25


def center_pixels():
    # Keep the status panel out of the comparison. Sample the model itself.
    ctx = viewport()
    region = ctx["region"]
    x, y = region.x + region.width//2, region.y + region.height//2
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / "wire.png")
        with bpy.context.temp_override(**ctx):
            bpy.ops.screen.screenshot(filepath=path)
        image = bpy.data.images.load(path)
        try:
            values = np.empty(len(image.pixels), np.float32)
            image.pixels.foreach_get(values)
            pixels = values.reshape(image.size[1], image.size[0], 4)
            return pixels[y-90:y+90, x:x+140, :3].copy()
        finally:
            bpy.data.images.remove(image)


def wire_pixels():
    # The temporary mesh uses a turquoise wire on the unpainted gray sculpt.
    r, g, b = center_pixels().transpose(2, 0, 1)
    # Exclude the blue sculpt brush cursor as well as the neutral surface.
    return np.count_nonzero((g > r+.20) & (b > r+.20) & (abs(g - b) < .12))


def launch():
    assert not running()
    with bpy.context.temp_override(**viewport()):
        result = bpy.ops.object.quad_copy('INVOKE_DEFAULT', True, target_faces=500, symmetry='NONE')
        assert result == {'RUNNING_MODAL'}, result


def wait_wire():
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        yield .35
        assert running(), "Lost preview before Keep Copy"
        if wire_pixels() > 25:
            yield .3
            return
    raise AssertionError("Timed out waiting for the temporary wireframe")


def accept():
    deadline = time.monotonic() + 60
    while running() and time.monotonic() < deadline:
        yield from keypress('RET')
        yield .4
    assert not running(), "Preview did not accept a current result"
    copies = [obj for obj in bpy.context.scene.objects if obj.name.startswith("Quad Copy")]
    assert len(copies) == 1, len(copies)
    return check_quads(copies[0].data)


def discard():
    # Escape cancels a busy job first. Wait for it to acknowledge cancellation.
    deadline = time.monotonic() + 30
    while running() and time.monotonic() < deadline:
        yield from keypress('ESC')
        yield .4
    assert not running(), "Preview did not discard"
    assert "Quad Copy" not in bpy.data.objects


def test():
    # Close any startup popup before sending events to the viewport.
    yield from keypress('ESC')
    with bpy.context.temp_override(**viewport()):
        bpy.ops.object.select_all(action='SELECT')
        bpy.ops.object.delete()
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=5, radius=2)
        source = bpy.context.object
        source.name = "Preview source"
        # Give the direction field a preferred axis and keep strokes on the front.
        for vertex in source.data.vertices:
            vertex.co.z *= 1.3
            vertex.co.x *= .84
        source.data.update()
        source.use_mesh_mirror_x = False
        bpy.ops.object.mode_set(mode='SCULPT')
        bpy.ops.sculpt.dynamic_topology_toggle()
        rejected("Dyntopo", target_faces=500)
        assert source.use_dynamic_topology_sculpting
        bpy.ops.sculpt.dynamic_topology_toggle()
        bpy.ops.sculpt.layer_edit(action='ADD', name="Preview layer")
        bpy.ops.paint.mask_flood_fill(mode='VALUE', value=.25)
        bpy.ops.ed.undo_push(message="Preview source")
        bpy.ops.view3d.view_selected()
        bpy.context.space_data.region_3d.view_distance = 8.0
    yield .7
    event('MOUSEMOVE', 'NOTHING')
    yield .1
    original = positions(source.data)
    names = set(bpy.data.objects.keys())
    layers = source.data["_bp_sculpt_layers"].to_dict()
    launch()
    yield .02
    yield from discard()
    assert set(bpy.data.objects.keys()) == names
    print("PASS Dyntopo warning and active job cancellation", flush=True)

    launch()
    yield from wait_wire()
    assert set(bpy.data.objects.keys()) == names
    wired = wire_pixels()
    yield from keypress('TAB')
    yield .35
    assert wire_pixels() < wired * .5, "Wire toggle did not reveal the original"
    yield from keypress('TAB')
    yield from wait_wire()
    yield from discard()
    print("PASS temporary wireframe, toggle and discard", flush=True)

    launch()
    yield from wait_wire()
    yield from keypress('G')
    blank = center_pixels()
    yield from draw()
    assert np.max(np.abs(center_pixels() - blank)) > .05, "Guide was not drawn"
    yield from draw(ctrl=True)
    yield from draw(dy=10)
    yield from keypress('RET')
    assert running() and set(bpy.data.objects.keys()) == names, "Accepted an outdated cage"
    yield from keypress('RIGHT_BRACKET')
    yield from keypress('D')
    yield from draw(dy=-20)
    yield from draw(dy=25, ctrl=True)
    yield from draw(dy=25, shift=True)
    yield from keypress('F')
    yield from keypress('R')
    assert set(bpy.data.objects.keys()) == names
    saved = yield from accept()
    source = bpy.data.objects["Preview source"]
    assert bpy.context.view_layer.objects.active == source
    np.testing.assert_array_equal(original, positions(source.data))
    assert layers == source.data["_bp_sculpt_layers"].to_dict()
    mask = np.empty(len(original), np.float32)
    source.data.attributes[".sculpt_mask"].data.foreach_get("value", mask)
    np.testing.assert_allclose(mask, .25)
    with bpy.context.temp_override(**viewport()):
        assert bpy.ops.ed.undo() == {'FINISHED'}
    yield .5
    assert set(bpy.data.objects.keys()) == names
    restored = bpy.data.objects["Preview source"].data
    np.testing.assert_array_equal(original, positions(restored))
    assert layers == restored["_bp_sculpt_layers"].to_dict()
    with bpy.context.temp_override(**viewport()):
        assert bpy.ops.ed.redo() == {'FINISHED'}
    yield .5
    np.testing.assert_array_equal(saved, positions(bpy.data.objects["Quad Copy"].data))
    print("PASS guides, density, retry, Keep Copy and one undo/redo", flush=True)

    with bpy.context.temp_override(**viewport()):
        bpy.ops.object.mode_set(mode='OBJECT')
        bpy.ops.object.select_all(action='SELECT')
        bpy.ops.object.delete()
        bpy.ops.mesh.primitive_cube_add(size=3)
        source = bpy.context.object
        modifier = source.modifiers.new("Multires", 'MULTIRES')
        for _ in range(4):
            bpy.ops.object.multires_subdivide(modifier=modifier.name)
        modifier.levels = 1
        modifier.sculpt_levels = 3
        modifier.render_levels = 4
        bpy.ops.object.mode_set(mode='SCULPT')
        bpy.ops.sculpt.layer_edit(action='ADD', name="Grid layer")
        bpy.ops.ed.undo_push(message="Grid layer")
        bpy.ops.view3d.view_selected()
        bpy.context.space_data.region_3d.view_distance = 6.0
    yield .7
    yield from draw()
    yield .35
    ridge = center_pixels()
    launch()
    yield from wait_wire()
    saved = yield from accept()
    with bpy.context.temp_override(**viewport()):
        bpy.data.objects["Quad Copy"].hide_set(True)
        bpy.ops.sculpt.layer_edit(action='VISIBILITY')
    yield .5
    assert np.max(np.abs(center_pixels() - ridge)) > .01, "Missing Multires stroke"
    np.testing.assert_array_equal(saved, positions(bpy.data.objects["Quad Copy"].data))
    assert (modifier.levels, modifier.sculpt_levels, modifier.render_levels) == (1, 3, 4)
    print("PASS Multires Sculpt Layer preview and independent copy", flush=True)
    launch()
    yield from wait_wire()
    with bpy.context.temp_override(**viewport()):
        bpy.ops.sculpt.layer_edit(action='VISIBILITY')
    yield .3
    yield from keypress('RET')
    yield .3
    assert not running() and "Quad Copy.001" not in bpy.data.objects
    print("PASS rejected an outdated sculpt snapshot", flush=True)
    print("PASS Quad Copy viewport", flush=True)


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
