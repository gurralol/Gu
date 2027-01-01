# SPDX-License-Identifier: GPL-2.0-or-later
"""Compare recorded world-space surface paths with the original reference tool."""
import sys
from pathlib import Path

import bpy
import numpy as np
from bl_operators import material_surface_tools as tools, material_surface_source as source
from bl_operators import material_surface_mesh as surf

sys.path.insert(0, str(Path(__file__).parent))
from surface_tools_test import setup, handle


def exercise(tool, cap='ROUND', profile='CONSTANT', closed=False, smooth=False, stripe=False):
    obj = setup()
    stack = obj.active_material.paint_stack
    surface = surf.Surface(obj, obj.data)
    points = [handle(surface, x, y) for x, y in ((.23, .22), (1.42, .24), (2., .77), (3.77, .77))]
    if smooth:
        points[1]['tangent'] = handle(surface, 1.65, .35)
    opt = bpy.context.scene.material_surface
    opt.tool = opt.native_tool = tool
    opt.width, opt.spacing, opt.twist, opt.taper = .32, .46, .17, .2
    opt.closed, opt.cap, opt.profile = closed, cap, profile
    opt.smooth, opt.stripe, opt.phase = smooth, stripe, .32
    expected = source.RENDER[tool](surface, stack, 1001, points, source.settings(opt))['coverage']
    assert expected.max() > .5
    obj.data.materials[0] = bpy.data.materials.new("Native")
    assert bpy.ops.paint.native_layer(action='START', resolution=64) == {'FINISHED'}
    bpy.context.view_layer.update()
    native = obj.active_material.native_paint

    def coverage():
        return np.array(native.entries[native.active_uid].image.pixels[3::4]).reshape(64, 64)

    tools.paint_path(bpy.context, tool, points)
    painted = coverage()
    print(tool, cap, profile, closed, smooth, stripe, np.abs(painted - expected).max(), flush=True)
    np.testing.assert_allclose(painted, expected, atol=1/255)
    obj.location.z = 5
    bpy.context.view_layer.update()
    opt.width = .05
    assert bpy.ops.paint.native_record(action='TOGGLE', index=0) == {'FINISHED'}
    assert not coverage().any()
    assert bpy.ops.paint.native_record(action='TOGGLE', index=0) == {'FINISHED'}
    np.testing.assert_array_equal(coverage(), painted)


exercise('RIBBON')
exercise('RIBBON', 'FLAT', 'PULSE', smooth=True, stripe=True)
exercise('RIBBON', 'SQUARE', 'BELL')
exercise('RIBBON', closed=True, smooth=True, stripe=True)
exercise('STITCHES', smooth=True)
exercise('STITCHES', closed=True)
print("PASS surface paths, caps, profiles, tangent, loops, stripes, twist and immutable replay")

# Deform a bound path, edit it and verify an unrelated later stroke survives.
import tempfile

obj = bpy.context.object
assert bpy.ops.paint.native_record(region_face=3, strength=.7) == {'FINISHED'}
with tempfile.TemporaryDirectory() as tmp:
    path = str(Path(tmp) / 'editable.blend')
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    obj = bpy.context.object
    stack = obj.active_material.native_paint
    tool, points, values = tools.path_data(stack, 0)
    assert len(points) == 4 and tool == 'STITCHES' and values['closed']
    assert bpy.ops.material.surface_settings(load=True, path_index=0) == {'FINISHED'}
    opt = bpy.context.scene.material_surface
    assert abs(opt.width - .32) < 1e-6
    opt.width = .19
    obj.data.vertices[2].co.z += .14
    obj.data.update()
    bpy.context.view_layer.update()

    def image():
        return stack.entries[stack.active_uid].image

    original = np.array(image().pixels[:])
    later = list(image()['_gu_native_dabs']['1'])
    assert bpy.ops.material.surface_settings(load=False, path_index=0) == {'FINISHED'}
    assert not np.array_equal(image().pixels[:], original)
    history = image()['_gu_native_dabs']
    assert history['count'] == 2 and list(history['1']) == later
    assert abs(tools.path_data(stack, 0)[2]['width'] - .19) < 1e-6
    assert bpy.ops.paint.native_record(action='TOGGLE', index=0) == {'FINISHED'}
    alpha = np.array(image().pixels[3::4]).reshape(64, 64)
    assert not np.any(alpha[:, :48]) and np.allclose(alpha[:, 48:], .7, atol=1/255)
    uid = image().session_uid
    obj.data.polygons[0].hide = True
    assert bpy.ops.material.surface_settings(load=False, path_index=0) == {'CANCELLED'}
    assert image().session_uid == uid
print("PASS saved path handles, deformed surface, edited width, later fill and hidden anchor refusal")


def trails(mode):
    obj = setup()
    # Separate the last two faces from the emitter by hiding one face.
    obj.data.polygons[1].hide = True
    surface = surf.Surface(obj, obj.data)
    points = [handle(surface, .42, .55)]
    opt = bpy.context.scene.material_surface
    opt.native_tool, opt.trail = 'TRAILS', mode
    opt.field = (1, 0, 0)
    opt.particles, opt.steps, opt.seed = 7, 17, 92
    opt.width, opt.travel = .24, 1.4
    obj.data.materials[0] = bpy.data.materials.new("Particles")
    assert bpy.ops.paint.native_layer(action='START', resolution=64) == {'FINISHED'}
    bpy.context.view_layer.update()
    stack = obj.active_material.native_paint

    def pixels():
        return np.array(stack.entries[stack.active_uid].image.pixels[3::4]).reshape(64, 64)

    tools.paint_path(bpy.context, 'TRAILS', points)
    first = pixels()
    assert first.max() > .1 and not np.any(first[:, 16:])
    opt.seed = 742
    assert bpy.ops.material.surface_settings(load=True, path_index=0) == {'FINISHED'}
    assert opt.seed == 92 and opt.trail == mode
    assert bpy.ops.material.surface_settings(load=False, path_index=0) == {'FINISHED'}
    np.testing.assert_array_equal(first, pixels())
    opt.seed = 99
    assert bpy.ops.material.surface_settings(load=False, path_index=0) == {'FINISHED'}
    assert np.any(pixels() != first)
    current = pixels()
    opt.field = (0, 0, 0)
    assert bpy.ops.material.surface_settings(load=False, path_index=0) == {'CANCELLED'}
    np.testing.assert_array_equal(current, pixels())
    opt.field, opt.steps, opt.particles = (1, 0, 0), 128, 48
    try:
        tools.paint_path(bpy.context, 'TRAILS', points * 2)
    except RuntimeError as err:
        assert '8192' in str(err)
    else:
        raise AssertionError('Accepted excessive steps')
    np.testing.assert_array_equal(current, pixels())
    print('PASS native emitter', mode, 'determinism, reseed, hidden boundary and limits')


for mode in ('RAIN', 'DRIP', 'CRACK', 'IMPACT'):
    trails(mode)
