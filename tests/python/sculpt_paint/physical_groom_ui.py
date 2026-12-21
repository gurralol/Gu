# SPDX-License-Identifier: GPL-2.0-or-later
"""Foreground grooming regression. Run with --factory-startup --enable-event-simulate."""
import sys
import traceback

import bpy
from bpy_extras.view3d_utils import location_3d_to_region_2d
from mathutils import Quaternion, Vector


def test():
    ctx = bpy.context
    scene = ctx.scene
    # Close the startup splash before sending viewport events.
    for value in ('PRESS', 'RELEASE'):
        ctx.window.event_simulate(type='ESC', value=value, x=350, y=300)
    yield 0.4
    scene.physics_device = 'CPU'
    scene.use_gravity = False
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.object.delete()
    curves = bpy.data.hair_curves.new("Live")
    curves.add_curves([16] * 6)
    for i, point in enumerate(curves.points):
        point.position = (i % 16 * 0.012, i // 16 * 0.02, 0.05)
    obj = bpy.data.objects.new("Live", curves)
    scene.collection.objects.link(obj)
    ctx.view_layer.objects.active = obj
    obj.select_set(True)
    strand = obj.modifiers.new("Strand", 'STRAND')
    strand.use_rods = True
    strand.damping = 6
    strand.bending_compliance = 100000
    area = next(a for a in ctx.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    with ctx.temp_override(area=area, region=region):
        bpy.ops.object.mode_set(mode='SCULPT_CURVES')
    view = area.spaces.active.region_3d
    view.view_rotation = Quaternion((1, 0, 0, 0))
    view.view_perspective = 'PERSP'
    view.view_location = (0.09, 0.05, 0.05)
    view.view_distance = 0.55
    yield 1.0

    ops = bpy.ops.sculpt_curves

    def state(expected):
        actual = ctx.tool_settings.curves_sculpt.groom_state
        assert actual == expected, (actual, expected)

    def enter():
        assert ops.physical_groom_toggle() == {'FINISHED'}
        state('LIVE')

    enter()
    settings = ctx.tool_settings.curves_sculpt
    start = settings.groom_point(15)[:]
    xy = location_3d_to_region_2d(region, view, Vector(start))
    x, y = int(region.x + xy.x), int(region.y + xy.y)

    def event(key, value, dy=0):
        ctx.window.event_simulate(type=key, value=value, x=x, y=y + dy)

    def escape():
        event('ESC', 'PRESS')
        event('ESC', 'RELEASE')

    event('MOUSEMOVE', 'NOTHING')
    yield 0.1
    event('LEFTMOUSE', 'PRESS')
    yield 0.1
    for i in range(1, 11):
        event('MOUSEMOVE', 'NOTHING', -4 * i)
        yield 0.08
    event('LEFTMOUSE', 'RELEASE', -40)
    yield 0.1
    assert settings.groom_point(15)[1] < -0.001
    for redo in (False, True):
        for value in ('PRESS', 'RELEASE'):
            ctx.window.event_simulate(type='Z', value=value, ctrl=True, shift=redo, x=x, y=y)
        yield 0.2
        state('HELD')
        assert (settings.groom_point(15)[1] < -0.001) == redo
    assert ops.physical_groom_reset() == {'FINISHED'}
    yield 0.4
    state('HELD')
    assert settings.groom_point(15)[:] == start
    assert ops.physical_groom_settle() == {'FINISHED'}
    state('SETTLING')
    for _ in range(40):
        if settings.groom_state == 'HELD':
            break
        yield 0.1
    state('HELD')
    escape()
    yield 0.4
    state('OFF')

    # The paint modal keymap handles Esc while the pen is down.
    enter()
    event('LEFTMOUSE', 'PRESS')
    yield 0.2
    event('MOUSEMOVE', 'NOTHING', -25)
    yield 0.2
    escape()
    event('LEFTMOUSE', 'RELEASE')
    yield 0.4
    state('OFF')
    assert curves.points[15].position[:] == start

    # Commit a real stroke as one undoable rest edit. The preview is never serialized.
    bpy.ops.ed.undo_push(message="Before Apply Style")
    enter()
    event('MOUSEMOVE', 'NOTHING')
    yield 0.1
    event('LEFTMOUSE', 'PRESS')
    yield 0.1
    for i in range(1, 9):
        event('MOUSEMOVE', 'NOTHING', -4 * i)
        yield 0.08
    event('LEFTMOUSE', 'RELEASE', -32)
    yield 0.2
    with ctx.temp_override(area=area, region=region):
        assert ops.physical_groom_apply('EXEC_DEFAULT', True) == {'FINISHED'}
    yield 0.3
    state('OFF')
    styled = ctx.active_object.data.points[15].position[:]
    print('LIVE GROOM styled', styled, flush=True)
    assert styled[1] < -0.001
    for action, expected in ((bpy.ops.ed.undo, start), (bpy.ops.ed.redo, styled)):
        with ctx.temp_override(area=area, region=region):
            assert action() == {'FINISHED'}
        yield 0.3
        state('OFF')
        assert ctx.active_object.data.points[15].position[:] == expected
        assert (".groom_base_position" in ctx.active_object.data.attributes) == (expected == styled)
    enter()
    assert ops.physical_groom_restore() == {'FINISHED'}
    assert ctx.active_object.data.points[15].position[:] == start
    curves = ctx.active_object.data
    obj = ctx.active_object
    scene = ctx.scene
    enter()
    scene.frame_set(2)
    yield 0.4
    state('OFF')
    enter()
    curves.points[15].position.y = 0.035
    yield 0.4
    state('OFF')
    assert abs(curves.points[15].position.y - 0.035) < 1e-6
    enter()
    bpy.ops.object.mode_set(mode='OBJECT')
    state('OFF')
    bpy.ops.object.mode_set(mode='SCULPT_CURVES')
    yield 0.3

    bpy.ops.ed.undo_push(message="Before braid")
    original = obj.data.points[10].position[:]
    with ctx.temp_override(area=area, region=region):
        assert ops.groom_braid('EXEC_DEFAULT', True) == {'FINISHED'}
    yield .3
    assert obj.data.points[10].position[:] != original
    with ctx.temp_override(area=area, region=region):
        assert bpy.ops.ed.undo() == {'FINISHED'}
    yield .3
    obj = ctx.active_object
    assert obj.data.points[10].position[:] == original

    # Undo can preserve the active object's session UID while replacing its data.
    bpy.ops.ed.undo_push(message="Before rename")
    obj.name = "Undo Test"
    bpy.ops.ed.undo_push(message="After rename")
    enter()
    yield 0.2
    with ctx.temp_override(area=area, region=region):
        assert bpy.ops.ed.undo() == {'FINISHED'}
    yield 0.4
    state('OFF')
    enter()
    with ctx.temp_override(area=area, region=region):
        assert bpy.ops.ed.redo() == {'FINISHED'}
    yield 0.4
    state('OFF')
    obj = ctx.active_object
    if obj.mode != 'SCULPT_CURVES':
        bpy.ops.object.mode_set(mode='SCULPT_CURVES')
    enter()
    ops.physical_groom_cancel()
    # Ordinary Comb still writes source guides after leaving Physical Groom.
    before = [p.position[:] for p in obj.data.points]
    event('MOUSEMOVE', 'NOTHING')
    yield .1
    event('LEFTMOUSE', 'PRESS')
    for i in range(1, 8):
        yield .08
        event('MOUSEMOVE', 'NOTHING', 4*i)
    event('LEFTMOUSE', 'RELEASE', 28)
    yield .3
    assert [p.position[:] for p in obj.data.points] != before
    bpy.ops.object.mode_set(mode='OBJECT')
    with ctx.temp_override(area=area, region=region):
        bpy.ops.mesh.primitive_cube_add()
        mesh = ctx.active_object
        for mode in ('SCULPT', 'OBJECT', 'TEXTURE_PAINT', 'OBJECT'):
            assert bpy.ops.object.mode_set(mode=mode) == {'FINISHED'}
            yield .2
        bpy.data.objects.remove(mesh, do_unlink=True)
        ctx.view_layer.objects.active = obj
        obj.select_set(True)
        bpy.ops.object.mode_set(mode='SCULPT_CURVES')
    ctx.preferences.view.ui_scale = 1.5
    area.spaces.active.show_region_ui = True
    yield .5
    sidebar = next(r for r in area.regions if r.type == 'UI')
    sidebar.active_panel_category = 'Tool'
    assert ops.groom_layer(action='CAPTURE') == {'FINISHED'}
    assert ops.groom_layer(action='SELECT', index=1) == {'FINISHED'}
    brush = ctx.tool_settings.curves_sculpt.brush
    brush.use_pressure_strength = True
    brush.size = 46
    yield .5
    enter()
    yield .5
    state('LIVE')
    area.spaces.active.show_region_ui = False
    yield .4
    settings = ctx.tool_settings.curves_sculpt
    before = settings.groom_point(15)[:]
    xy = location_3d_to_region_2d(region, area.spaces.active.region_3d, Vector(before))
    x, y = int(region.x + xy.x), int(region.y + xy.y)
    event('MOUSEMOVE', 'NOTHING')
    yield .1
    event('LEFTMOUSE', 'PRESS')
    for i in range(1, 8):
        yield .08
        event('MOUSEMOVE', 'NOTHING', -4*i)
    event('LEFTMOUSE', 'RELEASE', -28)
    yield .1
    assert settings.groom_point(15)[:] != before
    bpy.data.objects.remove(obj, do_unlink=True)
    yield 0.5
    state('OFF')
    print("LIVE GROOM PASS", flush=True)


steps = test()


def advance():
    try:
        return next(steps)
    except StopIteration:
        pass
    except Exception:
        traceback.print_exc()
        sys.exit(1)
    bpy.ops.wm.quit_blender()


bpy.app.timers.register(advance, first_interval=0.4)
