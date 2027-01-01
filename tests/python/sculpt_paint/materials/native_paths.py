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


def decals():
    import tempfile
    from bl_operators import material_surface_projection as projection
    obj = setup()
    stack = obj.active_material.paint_stack
    surface = surf.Surface(obj, obj.data)
    points = [handle(surface, 1.94, .5), handle(surface, 2.64, .55)]
    opt = bpy.context.scene.material_surface
    opt.tool = opt.native_tool = 'DECAL'
    opt.strength, opt.scale, opt.rotation = 1, .84, .32
    image = bpy.data.images.new("Decal", 21, 13, alpha=True)
    pixels = np.random.default_rng(42).random((13, 21, 4), dtype=np.float32)
    pixels[..., 3] = .7
    image.pixels.foreach_set(pixels.ravel())
    image.update()
    opt.image = image
    options = dict(source.settings(opt), _pixels=projection.linear(image))
    expected = projection.paint_decal(surface, stack, 1001, points, options)
    obj.data.materials[0] = bpy.data.materials.new("Native")
    assert bpy.ops.paint.native_layer(action='START', resolution=64) == {'FINISHED'}
    bpy.context.view_layer.update()
    stack = obj.active_material.native_paint

    def canvas():
        native = bpy.context.object.active_material.native_paint
        return np.array(native.entries[native.active_uid].image.pixels[:]).reshape(64, 64, 4)

    tools.paint_path(bpy.context, 'DECAL', points)
    first = canvas()
    assert np.count_nonzero(first[..., 3]) > 120
    np.testing.assert_allclose(first[..., 3], expected['coverage'], atol=1/255)
    rgb = first[..., :3]
    linear = np.where(rgb <= .04045, rgb / 12.92, ((rgb + .055) / 1.055)**2.4)
    np.testing.assert_allclose(linear, expected['pigment'], atol=.005)
    assert tools.path_data(stack, 0)[0] == 'DECAL'
    assert bpy.ops.paint.native_record(region_face=0, strength=.4) == {'FINISHED'}
    original = canvas()
    opt.rotation += .42
    tools.paint_path(bpy.context, 'DECAL', points[:1], 0)
    edited = canvas()
    assert np.any(original != edited)
    np.testing.assert_array_equal(edited[:, :16], original[:, :16])
    assert len(tools.path_data(stack, 0)[1]) == 1
    bpy.data.images.remove(image)
    assert bpy.ops.paint.native_record(action='TOGGLE', index=0) == {'FINISHED'}
    assert bpy.ops.paint.native_record(action='TOGGLE', index=0) == {'FINISHED'}
    np.testing.assert_array_equal(canvas(), edited)
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / 'decal.blend')
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
        np.testing.assert_array_equal(canvas(), edited)
        mat = bpy.context.object.active_material
        assert bpy.ops.paint.native_record(action='VERIFY', material=mat.name, uid=mat.native_paint.active_uid) == {'FINISHED'}
    print("PASS sampled decal, alpha and linear pigment, handle edit, later fill and source-free reload")


decals()
