# SPDX-License-Identifier: GPL-2.0-or-later
"""Foreground check at factory UI scale with --enable-event-simulate -p 0 0 1280 940."""
import sys
import traceback

import bpy
import numpy as np
from mathutils import Vector


def step(callback, interval=.35):
    def go():
        try:
            callback()
        except Exception:
            traceback.print_exc()
            bpy.ops.wm.quit_blender()
    bpy.app.timers.register(go, first_interval=interval)


def event(kind, value='NOTHING', **kwargs):
    bpy.context.window.event_simulate(type=kind, value=value, **kwargs)


def dismiss():
    event('ESC', 'PRESS')
    event('ESC', 'RELEASE')
    step(start)


def viewport():
    area = next(a for a in bpy.context.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    return bpy.context.temp_override(area=area, region=region)


def positions():
    mesh = bpy.context.object.data
    coords = np.empty(len(mesh.vertices) * 3, np.float32)
    mesh.vertices.foreach_get('co', coords)
    return coords


def layer():
    return bpy.context.object.data['_bp_sculpt_layers']['layer_1']


def start():
    global original, initial
    with viewport():
        bpy.ops.object.select_all(action='SELECT')
        bpy.ops.object.delete()
        bpy.ops.mesh.primitive_uv_sphere_add(segments=256, ring_count=128, radius=1)
        bpy.ops.object.shade_smooth()
        bpy.ops.object.mode_set(mode='SCULPT')
        bpy.ops.sculpt.layer_edit('EXEC_DEFAULT', True, action='PATTERN', pattern_type=12,
                                  pattern_size=.15, pattern_mapping=1, height_scale=.035, name='Plates')
        view = bpy.context.space_data.region_3d
        view.view_distance = 3.4
        view.view_location = view.view_rotation @ Vector((.9, 0, 0))
        bpy.context.space_data.overlay.show_overlays = False
        original = positions()
        initial = layer()['size']
    step(open_layers, .75)


def open_layers(callback=None):
    x, y = 749, bpy.context.window.height - 65
    event('MOUSEMOVE', x=x, y=y)
    event('LEFTMOUSE', 'PRESS', x=x, y=y)
    event('LEFTMOUSE', 'RELEASE', x=x, y=y)
    step(callback or review)


def review():
    if '--' in sys.argv:
        bpy.ops.screen.screenshot(filepath=sys.argv[-1])
    step(drag)


def drag():
    event('MOUSEMOVE', x=X, y=Y)
    event('LEFTMOUSE', 'PRESS', x=X, y=Y)
    for dx in (5, 12, 19, 27, 38):
        event('MOUSEMOVE', x=X+dx, y=Y)
    step(check_preview)


def check_preview():
    global preview, preview_size
    preview = positions()
    preview_size = layer()['size']
    print('Preview', initial, preview_size, np.max(abs(preview - original)), flush=True)
    assert preview_size != initial and not np.array_equal(preview, original)
    event('LEFTMOUSE', 'RELEASE', x=X+38, y=Y)
    step(check_commit)


def check_commit():
    np.testing.assert_array_equal(preview, positions())
    assert layer()['size'] == preview_size
    event('ESC', 'PRESS')
    event('ESC', 'RELEASE')
    step(undo)


def undo():
    with viewport():
        assert bpy.ops.ed.undo() == {'FINISHED'}
    step(check_undo)


def check_undo():
    assert layer()['size'] == initial
    np.testing.assert_array_equal(positions(), original)
    with viewport():
        assert bpy.ops.ed.redo() == {'FINISHED'}
    step(check_redo)


def check_redo():
    assert layer()['size'] == preview_size
    np.testing.assert_array_equal(positions(), preview)
    step(open_again)


def open_again():
    open_layers(start_cancel)


def start_cancel():
    global name, y, previous
    name, offset = remaining.pop()
    y = bpy.context.window.height - offset
    previous = layer()[name]
    event('MOUSEMOVE', x=X, y=y)
    event('LEFTMOUSE', 'PRESS', x=X, y=y)
    for dx in (5, 12, 19, 27, 38):
        event('MOUSEMOVE', x=X+dx, y=y)
    step(cancel)


def cancel():
    print('Cancel', name, previous, layer()[name], flush=True)
    assert layer()[name] != previous and not np.array_equal(positions(), preview)
    event('ESC', 'PRESS')
    event('ESC', 'RELEASE')
    event('LEFTMOUSE', 'RELEASE', x=X+38, y=y)
    step(restored)


def restored():
    np.testing.assert_array_equal(positions(), preview)
    assert layer()[name] == previous
    if remaining:
        event('ESC', 'PRESS')
        event('ESC', 'RELEASE')
        step(open_again)
        return
    print('PASS preview, release, single undo, redo and cancel', flush=True)
    bpy.ops.wm.quit_blender()


remaining = [('seed', 196), ('angle', 176), ('depth', 156)]
X, Y = 709, bpy.context.window.height - 137
step(dismiss, .7)
