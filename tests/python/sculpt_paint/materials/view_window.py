# SPDX-License-Identifier: GPL-2.0-or-later
"""Foreground with --enable-event-simulate -- <output directory>."""
from pathlib import Path
import sys
import traceback

import bpy
import numpy as np
from bpy_extras.view3d_utils import location_3d_to_region_2d
from mathutils import Vector
from bl_operators.material_workspace import area_of
from bl_operators import material_view as view

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'stylized'))
from strokes import pixels, samples


def later(fn, delay=.5):
    def run():
        try:
            fn()
        except BaseException:
            traceback.print_exc()
            bpy.ops.wm.quit_blender()
    bpy.app.timers.register(run, first_interval=delay)


def keys(kind, x=200, y=200):
    for value in ('PRESS', 'RELEASE'):
        bpy.context.window.event_simulate(type=kind, value=value, x=x, y=y)


def shot(name):
    path = str(Path(sys.argv[-1]) / (name + ".png"))
    bpy.ops.screen.screenshot(filepath=path)
    return path


def start():
    keys('ESC')
    later(enter)


def enter():
    bpy.context.object.active_material.paint_stack.resolution = 128
    bpy.ops.material.apply_steel()
    assert bpy.ops.material.paint_workspace() == {'FINISHED'}
    later(solo, 1)


def command(mode):
    with bpy.context.temp_override(area=area, region=region):
        assert bpy.ops.material.paint_view(mode=mode) == {'FINISHED'}, mode


def solo():
    global area, region, space, old, layer, before, key
    area = area_of(bpy.context.screen, 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    space = area.spaces.active
    key = space.as_pointer()
    old = {prop: getattr(space.shading, prop) for prop in view.LIGHT}
    mat = bpy.context.object.active_material
    before = len(mat.node_tree.nodes), len(bpy.data.images)
    layer = mat.paint_stack.active
    command('color')
    later(checks, .9)


def ensure(mode):
    state = view._views[key]
    assert not state.error and state.channel == mode and state.batch and state.texture, state.error
    image = bpy.data.images.load(shot('view-' + mode.lower()))
    try:
        # A fixed-size center crop can land inside one checker on a large view.
        # Sample the interior of the projected cube at the current screen scale.
        obj = bpy.context.object
        points = np.array([location_3d_to_region_2d(region, space.region_3d, obj.matrix_world @ Vector(corner))
                           for corner in obj.bound_box])
        center = (points.min(axis=0)+points.max(axis=0))*.5
        x, y = int(region.x + center[0]), int(region.y + center[1])
        radius = int(np.ptp(points, axis=0).min()*.22)
        assert radius > 8
        rgb = pixels(image).reshape(image.size[1], image.size[0], 4)
        return rgb[y-radius:y+radius, x-radius:x+radius, :3].copy()
    finally:
        bpy.data.images.remove(image)


def checks():
    global color
    color = ensure('color')
    command('CHECK')
    with bpy.context.temp_override(area=area, region=region):
        assert bpy.ops.material.paint_checks(count='32') == {'FINISHED'}
        assert view._views[key].checks == 32
    later(mask)


def mask():
    check = ensure('CHECK')
    assert np.abs(check-color).mean() > .03
    assert check.std() > .04
    if not layer.mask:
        assert bpy.ops.material.paint_layer_mask() == {'FINISHED'}
    layer.invert_mask = True
    command('OVERLAY')
    later(light)


def light():
    global old_texture
    tint = ensure('OVERLAY')
    assert (tint[..., 0] - tint[..., 1]).mean() > .1
    # Synthetic pen pressure, including a tilt trace. The inspector must not capture strokes.
    initial = pixels(layer.mask)
    old_texture = view._views[key].texture
    with bpy.context.temp_override(area=area, region=region):
        events = samples(lambda x, y: (region.width*(.4 + x*.2), region.height*y), 'ramp', 32)
        for event in events:
            event['x_tilt'] = .57
        assert bpy.ops.paint.image_paint(stroke=events, mode='INVERT') == {'FINISHED'}
    assert np.count_nonzero(initial != pixels(layer.mask)) > 10
    later(lighting)


def lighting():
    global old_texture
    assert view._views[key].texture and view._views[key].texture != old_texture
    del old_texture
    assert space.overlay.show_overlays
    view.suspend(None)
    assert not space.overlay.show_overlays
    view.resume(None)
    assert space.overlay.show_overlays
    command('MATERIAL')
    assert not space.overlay.show_overlays
    command('LIGHT')
    assert space.shading.studio_light == 'studio.exr'
    space.shading.studiolight_rotate_z = .51
    view.suspend(None)
    assert {prop: getattr(space.shading, prop) for prop in view.LIGHT} == old
    view.resume(None)
    assert abs(space.shading.studiolight_rotate_z - .51) < 1e-5
    bpy.context.preferences.view.ui_scale = 1.25
    later(popover, .9)


def popover():
    shot('view-light')
    header = next(r for r in area.regions if r.type == 'HEADER')
    x = int(header.x + 182*bpy.context.preferences.system.ui_scale)
    y = header.y + header.height//2
    bpy.context.window.event_simulate(type='MOUSEMOVE', value='NOTHING', x=x, y=y)
    keys('LEFTMOUSE', x, y)
    later(keyboard)


def keyboard():
    shot('view-options')
    keys('DOWN_ARROW', region.x+100, region.y+region.height-120)
    keys('ESC', region.x+100, region.y+region.height-120)
    later(search)


def search():
    with bpy.context.temp_override(area=area, region=region):
        assert bpy.ops.material.paint_view('INVOKE_DEFAULT') == {'INTERFACE'}
    later(type_channel)


def type_channel():
    for ch in 'metallic':
        bpy.context.window.event_simulate(type=ch.upper(), unicode=ch, value='PRESS')
        bpy.context.window.event_simulate(type=ch.upper(), value='RELEASE')
    keys('RET')
    later(finish)


def finish():
    assert view._views[key].channel == 'metallic'
    command('RESTORE')
    assert key not in view._views
    assert {prop: getattr(space.shading, prop) for prop in view.LIGHT} == old
    assert space.shading.type == 'MATERIAL'
    mat = bpy.context.object.active_material
    assert len(bpy.data.images) <= before[1]+1
    assert all(not n.get('paint_inspection') for n in mat.node_tree.nodes)
    # Leave an inspector alive to exercise shutdown with restricted data access.
    command('CHECK')
    print("PASS channel, checker, mask, light, keyboard and restore")
    bpy.ops.wm.quit_blender()


later(start, 1)
