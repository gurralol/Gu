# SPDX-License-Identifier: GPL-2.0-or-later
"""Foreground regression with --factory-startup --enable-event-simulate."""
from pathlib import Path
import sys
import tempfile
import traceback

import bpy
import numpy as np


sys.path.insert(0, str(Path(__file__).parent))
from native_sculpt import activate, positions, set_view3d_context_override


def influence_drag(ctx, name, *, grids=False):
    """Drive the percentage in the actual Ctrl Shift L popup while a stroke is pending."""
    window, region = ctx['window'], ctx['region']
    x, y = region.x + region.width // 2, region.y + region.height // 2
    unit = round(20 * bpy.context.preferences.system.ui_scale)
    # Leave the stroke visible beside the popup.
    center = x
    x += 12 * unit

    def send(key, value='PRESS', dx=0, **kwargs):
        window.event_simulate(type=key, value=value, x=x + dx, y=y, **kwargs)

    def read():
        obj = bpy.data.objects[name]
        if not grids:
            return positions(obj.data)
        # In Sculpt Mode to_mesh() returns only the coarse cage. Sample the displayed
        # grid surface in a small area around the stroke, away from the popup and cursor.
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder) / "preview.png")
            bpy.ops.screen.screenshot(filepath=path)
            image = bpy.data.images.load(path)
            try:
                pixels = np.empty(len(image.pixels), dtype=np.float32)
                image.pixels.foreach_get(pixels)
                return pixels.reshape(image.size[1], image.size[0], 4)[
                    y - 40:y + 40, center - 40:center + 40, :3].copy()
            finally:
                bpy.data.images.remove(image)

    def layer():
        return bpy.data.objects[name].data["_bp_sculpt_layers"]["layer_1"]

    def history(operation):
        with bpy.context.temp_override(window=window, area=ctx['area'], region=region):
            assert operation() == {'FINISHED'}
        yield .3

    def check_surface(expected):
        if grids:
            # Allow antialiasing differences between interactive and settled frames.
            assert np.mean(np.abs(read() - expected)) < .006
        else:
            np.testing.assert_array_equal(read(), expected)

    channels = tuple(layer().get("offsets", ()))
    send('MOUSEMOVE', 'NOTHING')
    yield .1
    send('L', ctrl=True, shift=True)
    yield .3
    before = read()
    x += 4 * unit
    for cancel in (True, False):
        send('MOUSEMOVE', 'NOTHING')
        yield .1
        send('LEFTMOUSE')
        yield .1
        for dx in (-12, -55, 25, -55):
            send('MOUSEMOVE', 'NOTHING', dx)
            yield .12
            gain = layer()["influence"]
            if dx == -12:
                continue
            assert (gain < 1 if dx < 0 else gain > 1), gain
            preview = read()
            if grids:
                assert np.mean(np.abs(preview - before)) > .01
            else:
                assert np.any(preview != before)
                basis = np.array(bpy.data.objects[name].data["_bp_sculpt_layers"]["basis"]).reshape(-1, 3)
                np.testing.assert_allclose(preview, basis + gain * (before - basis), atol=1e-6)
        if cancel:
            send('ESC', dx=-55)
            yield .1
        send('LEFTMOUSE', 'RELEASE', -55)
        yield .2
        if cancel:
            assert layer()["influence"] == 1
            assert tuple(layer().get("offsets", ())) == channels
            check_surface(before)
    if not grids:
        for value in (0, -50, 125):
            send('MOUSEMOVE', 'NOTHING')
            yield .1
            send('LEFTMOUSE')
            send('LEFTMOUSE', 'RELEASE')
            yield .1
            for char in str(value):
                key = {'-': 'MINUS', '0': 'ZERO', '1': 'ONE', '2': 'TWO', '5': 'FIVE'}[char]
                send(key, unicode=char)
            send('RET')
            yield .2
            assert layer()["influence"] == value / 100, layer()["influence"]
            np.testing.assert_allclose(read(), basis + (value / 100) * (before - basis), atol=1e-6)
    send('ESC')
    yield .2
    if not grids:
        for _ in range(3):
            yield from history(bpy.ops.ed.undo)
    assert layer()["influence"] == gain
    check_surface(preview)
    yield from history(bpy.ops.ed.undo)
    assert layer()["influence"] == 1
    check_surface(before)
    yield from history(bpy.ops.ed.redo)
    assert layer()["influence"] == gain
    check_surface(preview)
    yield from history(bpy.ops.ed.undo)
    print("PASS live influence, cancel and undo/redo", "Multires" if grids else "mesh", flush=True)


def sculptgl_motion(ctx):
    """A mouse drag of 32 px at nominal radius 50 must place four dabs, with no press stamp."""
    window, region = ctx['window'], ctx['region']
    override = dict(window=window, area=ctx['area'], region=region)

    def send(key, value, dx, ctrl=False, dy=0):
        window.event_simulate(type=key, value=value, ctrl=ctrl, x=region.x + region.width//2 + dx,
                              y=region.y + region.height//2 + dy)

    with bpy.context.temp_override(**override):
        bpy.ops.object.delete()
        bpy.ops.mesh.primitive_grid_add(x_subdivisions=160, y_subdivisions=160, size=4)
        obj = bpy.context.object
        obj.rotation_mode = 'QUATERNION'
        obj.rotation_quaternion = bpy.context.region_data.view_rotation
        obj.use_mesh_mirror_x = False
        bpy.ops.object.mode_set(mode='SCULPT')
        activate("SculptGL Clay")
        bpy.ops.view3d.view_selected()
        bpy.ops.ed.undo_push(message="Before SculptGL Clay")
    yield .6
    send('ESC', 'PRESS', 0)
    yield .3
    original = positions(bpy.context.object.data)
    for path in ((7, 8, 16, 24, 32), (32,)):
        send('MOUSEMOVE', 'NOTHING', 0)
        yield .2
        send('LEFTMOUSE', 'PRESS', 0)
        yield .2
        np.testing.assert_array_equal(positions(bpy.context.object.data), original)
        for dx in path:
            send('MOUSEMOVE', 'NOTHING', dx)
            yield .15
            changed = np.any(positions(bpy.context.object.data) != original)
            assert changed == (dx > 7), dx
            if dx == 8:
                # One mouse dab should raise the center by .5 * .1 * the nominal radius.
                radius = bpy.context.tool_settings.sculpt.brush.unprojected_size * .5
                peak = positions(bpy.context.object.data)[:, 2].max()
                np.testing.assert_allclose(peak, .05 * radius, rtol=.03)
                first_dab = positions(bpy.context.object.data) - original
        send('LEFTMOUSE', 'RELEASE', 32)
        yield .2
        result = positions(bpy.context.object.data)
        if len(path) > 1:
            reference = result
        else:
            np.testing.assert_allclose(result, reference, atol=2e-6)
        with bpy.context.temp_override(**override):
            assert bpy.ops.ed.undo() == {'FINISHED'}
        yield .2
        np.testing.assert_array_equal(positions(bpy.context.object.data), original)
    send('MOUSEMOVE', 'NOTHING', 0)
    yield .2
    send('LEFTMOUSE', 'PRESS', 0, ctrl=True)
    yield .2
    send('MOUSEMOVE', 'NOTHING', 8, ctrl=True)
    yield .2
    np.testing.assert_allclose(positions(bpy.context.object.data) - original, -first_dab, atol=2e-6)
    send('LEFTMOUSE', 'RELEASE', 8, ctrl=True)
    yield .2
    with bpy.context.temp_override(**override):
        assert bpy.ops.ed.undo() == {'FINISHED'}
    yield .2
    print("PASS SculptGL Clay Ctrl inversion", flush=True)
    send('MOUSEMOVE', 'NOTHING', 0)
    yield .2
    send('LEFTMOUSE', 'PRESS', 0)
    yield .2
    send('MOUSEMOVE', 'NOTHING', 32)
    yield .2
    assert np.any(positions(bpy.context.object.data) != original)
    send('ESC', 'PRESS', 32)
    yield .2
    send('LEFTMOUSE', 'RELEASE', 32)
    yield .2
    np.testing.assert_array_equal(positions(bpy.context.object.data), original)
    # Neutral mouse radius must not be interpreted as a half-pressure pen.
    for enabled in (True, False):
        brush = bpy.context.tool_settings.sculpt.brush
        brush.sculpt_settings.use_sculptgl_stabilization = enabled
        send('MOUSEMOVE', 'NOTHING', 0)
        yield .2
        send('LEFTMOUSE', 'PRESS', 0)
        yield .2
        send('MOUSEMOVE', 'NOTHING', 8)
        yield .2
        send('LEFTMOUSE', 'RELEASE', 8)
        yield .2
        np.testing.assert_allclose(positions(bpy.context.object.data) - original, first_dab, atol=2e-6)
        with bpy.context.temp_override(**override):
            assert bpy.ops.ed.undo() == {'FINISHED'}
        yield .2
    print("PASS SculptGL Clay stabilization mouse strength and radius", flush=True)
    # The first live stamp already has a direction from pen-down to the first sample.
    # A diagonal square spans about sqrt(2) times the screen width of an axis-aligned one.
    widths = []
    for dx, dy in ((8, 0), (6, 6)):
        brush = bpy.context.tool_settings.sculpt.brush
        brush.tip_roundness = 0
        brush.hardness = .98
        send('MOUSEMOVE', 'NOTHING', 0)
        yield .2
        send('LEFTMOUSE', 'PRESS', 0)
        yield .2
        send('MOUSEMOVE', 'NOTHING', dx, dy=dy)
        yield .2
        send('LEFTMOUSE', 'RELEASE', dx, dy=dy)
        yield .2
        moved = positions(bpy.context.object.data)[:, 2] > 0
        widths.append(np.ptp(original[moved, 0]))
        with bpy.context.temp_override(**override):
            assert bpy.ops.ed.undo() == {'FINISHED'}
        yield .2
    assert 1.25 < widths[1] / widths[0] < 1.55, widths
    print("PASS SculptGL Clay initial stroke heading", widths, flush=True)
    with bpy.context.temp_override(**override):
        activate("Clay")
        bpy.ops.object.mode_set(mode='OBJECT')
    print("PASS SculptGL Clay mouse threshold, subdivision, undo and cancellation", flush=True)


def test():
    ctx = bpy.context.copy()
    set_view3d_context_override(ctx)
    window = ctx['window']
    region = ctx['region']
    yield from sculptgl_motion(ctx)
    keymap=bpy.context.window_manager.keyconfigs.default.keymaps["Sculpt"]
    assert any(k.idname=="sculpt.replay_form" and k.type=="R" and k.alt and k.shift for k in keymap.keymap_items)
    assert any(k.idname=="wm.call_panel" and k.type=="L" and k.ctrl and k.shift and
               k.properties.name=="VIEW3D_PT_sculpt_layers" for k in keymap.keymap_items)
    print("Sculpt shortcuts installed",bpy.context.preferences.view.ui_scale,flush=True)
    with bpy.context.temp_override(window=window, area=ctx["area"], region=region):
        bpy.ops.object.delete()
        bpy.ops.mesh.primitive_uv_sphere_add(segments=128, ring_count=64, radius=2)
        obj = bpy.context.object
        obj.use_mesh_mirror_x = False
        bpy.ops.object.mode_set(mode='SCULPT')
        assert bpy.context.tool_settings.sculpt.brush.name == "Clay"
        activate("Hair Clump").sculpt_settings.guide = 1.
        bpy.ops.sculpt.layer_edit(action='ADD', name="Strand")
        material = bpy.data.materials.new("Combined")
        obj.data.materials.append(material)
        material.paint_stack.resolution = 128
        assert bpy.ops.material.paint_stack_setup() == {'FINISHED'}
        material.paint_stack.active.sculpt_flow = .85

        def coverage():
            image = bpy.data.materials["Combined"].paint_stack.active.coverage
            pixels = np.empty(128*128*4,np.float32)
            image.pixels.foreach_get(pixels)
            return pixels[3::4].copy()

        blank = coverage()
        bpy.ops.ed.undo_push(message="Before stroke")
        bpy.ops.view3d.view_selected()
    yield .6

    def send(key, value='PRESS', dx=0):
        window.event_simulate(type=key, value=value, x=region.x+region.width//2+dx,
                              y=region.y+region.height//2)

    send('ESC')
    yield .3
    with bpy.context.temp_override(window=window, area=ctx['area'], region=region):
        print("Active", bpy.context.workspace.tools.from_space_view3d_mode('SCULPT').idname,
              bpy.context.tool_settings.sculpt.brush.name, region.width, region.height, flush=True)
    from bl_ui import sculpt_families as shelf
    assert not hasattr(bpy.types, "VIEW3D_MT_sculpt_primary")
    send('M')
    yield .3
    send('M', 'RELEASE')
    assert shelf.active(bpy.context) == "Soft Mask"
    send('M')
    yield .3
    send('M', 'RELEASE')
    assert shelf.active(bpy.context) == "Hair Clump"
    print("PASS M toggles Soft Mask and restores Hair Clump", flush=True)
    original = positions(obj.data)
    send('MOUSEMOVE', 'NOTHING', -45)
    yield .2
    send('LEFTMOUSE', 'PRESS', -45)
    yield .2
    send('MOUSEMOVE', 'NOTHING', 30)
    yield .3
    assert np.any(original != positions(obj.data))
    with bpy.context.temp_override(window=window, area=ctx['area'], region=region):
        assert shelf.stroke_running(window)
        bpy.ops.sculpt.choose_variant(variant="Ribbon")
    yield .15
    assert shelf.active(bpy.context) == "Hair Clump"
    send('ESC')
    yield .2
    send('LEFTMOUSE', 'RELEASE', 30)
    yield .2
    np.testing.assert_array_equal(original, positions(obj.data))
    np.testing.assert_array_equal(blank,coverage())
    assert shelf.active(bpy.context) == "Ribbon"
    with bpy.context.temp_override(window=window, area=ctx['area'], region=region):
        bpy.ops.sculpt.choose_variant(variant="Hair Clump")
    print("PASS stroke cancellation and deferred variant change", flush=True)
    send('MOUSEMOVE', 'NOTHING', -45)
    yield .2
    send('LEFTMOUSE', 'PRESS', -45)
    yield .2
    for i in range(-40, 50, 5):
        send('MOUSEMOVE', 'NOTHING', i)
        yield .025
    send('LEFTMOUSE', 'RELEASE', 45)
    yield .4
    painted = coverage()
    assert np.any(painted != blank), "Missing sculpt coverage"
    saved = positions(obj.data)
    assert np.any(original != saved)
    with bpy.context.temp_override(window=window, area=ctx['area'], region=region):
        assert bpy.ops.sculpt.replay_form('EXEC_DEFAULT', True, width=.6, strength=.4) == {'FINISHED'}
    yield .3
    assert np.any(saved != positions(obj.data))
    with bpy.context.temp_override(window=window, area=ctx['area'], region=region):
        assert bpy.ops.ed.undo() == {'FINISHED'}
    yield .3
    np.testing.assert_array_equal(saved, positions(obj.data))
    np.testing.assert_array_equal(painted,coverage())
    print("Replay undo passed",flush=True)
    yield from influence_drag(ctx, obj.name)
    name = obj.name
    with bpy.context.temp_override(window=window, area=ctx['area'], region=region):
        assert bpy.ops.ed.undo() == {'FINISHED'}
    yield .4
    np.testing.assert_array_equal(blank,coverage())
    obj = bpy.data.objects[name]
    np.testing.assert_array_equal(original, positions(obj.data))
    with bpy.context.temp_override(window=window, area=ctx['area'], region=region):
        assert bpy.ops.ed.redo() == {'FINISHED'}
    yield .4
    np.testing.assert_array_equal(painted,coverage())
    print("PASS coordinated coverage and geometry undo/redo",flush=True)
    np.testing.assert_array_equal(saved, positions(bpy.data.objects[name].data))
    with bpy.context.temp_override(window=window, area=ctx['area'], region=region):
        bpy.ops.sculpt.layer_edit('EXEC_DEFAULT', True, action='VISIBILITY')
    yield .3
    np.testing.assert_array_equal(original, positions(bpy.data.objects[name].data))
    with bpy.context.temp_override(window=window, area=ctx['area'], region=region):
        assert bpy.ops.ed.undo() == {'FINISHED'}
    yield .4
    np.testing.assert_array_equal(saved, positions(bpy.data.objects[name].data))
    assert not bpy.data.objects[name].data["_bp_sculpt_layers"]["layer_1"].get("hidden")
    with bpy.context.temp_override(window=window, area=ctx['area'], region=region):
        assert bpy.ops.ed.redo() == {'FINISHED'}
    yield .4
    np.testing.assert_array_equal(original, positions(bpy.data.objects[name].data))
    assert bpy.data.objects[name].data["_bp_sculpt_layers"]["layer_1"].get("hidden")
    with bpy.context.temp_override(window=window, area=ctx['area'], region=region):
        bpy.ops.sculpt.surface_mask('EXEC_DEFAULT', True, source='UP')
        bpy.ops.sculpt.surface_mask('EXEC_DEFAULT', True, source='STORE', name="Crown")
    yield .3
    assert "Sculpt Mask Crown" in bpy.data.objects[name].data.attributes
    with bpy.context.temp_override(window=window, area=ctx['area'], region=region):
        assert bpy.ops.ed.undo() == {'FINISHED'}
    yield .3
    assert "Sculpt Mask Crown" not in bpy.data.objects[name].data.attributes
    with bpy.context.temp_override(window=window, area=ctx['area'], region=region):
        assert bpy.ops.ed.redo() == {'FINISHED'}
    yield .3
    assert "Sculpt Mask Crown" in bpy.data.objects[name].data.attributes
    print("PASS native stroke, visibility and mask undo/redo", flush=True)
    with bpy.context.temp_override(window=window, area=ctx['area'], region=region):
        bpy.ops.object.mode_set(mode='OBJECT')
        bpy.ops.mesh.primitive_uv_sphere_add(segments=24,ring_count=12,radius=2.2)
        grid = bpy.context.object
        grid_name = grid.name
        grid.modifiers.new("Multires","MULTIRES")
        for _ in range(2):
            bpy.ops.object.multires_subdivide(modifier="Multires")
        bpy.ops.object.mode_set(mode='SCULPT')
        activate("Hair Clump").sculpt_settings.guide = 1.
        bpy.ops.sculpt.layer_edit(action='ADD', name="Grid")
        bpy.ops.ed.undo_push(message="Grid test")
        bpy.ops.view3d.view_selected()
    yield .6
    send('MOUSEMOVE','NOTHING',-40)
    yield .1
    send('LEFTMOUSE','PRESS',-40)
    yield .2
    for x in range(-30,41,10):
        send('MOUSEMOVE','NOTHING',x)
        yield .04
    send('LEFTMOUSE','RELEASE',40)
    yield .4

    yield from influence_drag(ctx, grid_name, grids=True)

    def state():
        item = bpy.data.objects[grid_name].data["_bp_sculpt_layers"]["layer_1"]
        return item.get("hidden",0), np.array(item["offsets"])

    with bpy.context.temp_override(window=window, area=ctx['area'], region=region):
        bpy.ops.sculpt.layer_edit('EXEC_DEFAULT',True,action='VISIBILITY')
    yield .3
    hidden, data = state()
    assert hidden and np.any(data)
    for operation, expected in [(bpy.ops.ed.undo,False),(bpy.ops.ed.redo,True),(bpy.ops.ed.undo,False)]:
        with bpy.context.temp_override(window=window, area=ctx['area'], region=region):
            assert operation() == {'FINISHED'}
        yield .3
        assert state()[0] == expected
        np.testing.assert_array_equal(state()[1], data)
    print("PASS Multires channel undo/redo",flush=True)


steps = test()


def advance():
    try:
        return float(next(steps))
    except StopIteration:
        pass
    except Exception:
        traceback.print_exc()
    bpy.ops.wm.quit_blender()


bpy.app.timers.register(advance, first_interval=1)
