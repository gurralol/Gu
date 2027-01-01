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


def projection(stencil):
    from bl_operators import material_surface_projection as proj
    obj = setup()
    stack = obj.active_material.paint_stack
    surface = surf.Surface(obj, obj.data)
    image = bpy.data.images.new("Swatches", 2, 1, alpha=True)
    image.pixels[:] = (.5, .25, 0., 1., 1., .07, .01, 1.)
    image.update()
    opt = bpy.context.scene.material_surface
    opt.tool = opt.native_tool = 'PROJECTION'
    opt.image, opt.stencil, opt.invert = image, stencil, stencil
    opt.flip_x, opt.rotation = True, .43
    view = dict(size=(400, 200), center=(.5, .5),
                matrix=[[.5, 0, 0, -1.], [0, 2., 0, -1.], [0, 0, -1., 0], [0, 0, 0, 1.]])
    expected = proj.paint_projection(surface, stack, 1001, [view],
                                     dict(source.settings(opt), _pixels=proj.linear(image)))
    obj.data.materials[0] = bpy.data.materials.new("Native")
    assert bpy.ops.paint.native_layer(action='START', resolution=64) == {'FINISHED'}
    bpy.context.view_layer.update()
    native = obj.active_material.native_paint

    def pixels():
        return np.array(native.entries[native.active_uid].image.pixels[:]).reshape(64, 64, 4)

    tools.paint_path(bpy.context, 'PROJECTION', [view])
    actual = pixels()
    np.testing.assert_allclose(actual[..., 3], expected['coverage'], atol=1/255)
    if not stencil:
        rgb = actual[..., :3]
        linear = np.where(rgb <= .04045, rgb / 12.92, ((rgb + .055) / 1.055)**2.4)
        np.testing.assert_allclose(linear, expected['pigment'], atol=.005)
    assert bpy.ops.material.surface_settings(load=True, path_index=0) == {'FINISHED'}
    opt.flip_x = False
    assert bpy.ops.material.surface_settings(load=False, path_index=0) == {'FINISHED'}
    changed = pixels()
    assert np.any(changed != actual)
    bpy.data.images.remove(image)
    assert bpy.ops.paint.native_record(action='TOGGLE', index=0) == {'FINISHED'}
    assert bpy.ops.paint.native_record(action='TOGGLE', index=0) == {'FINISHED'}
    np.testing.assert_array_equal(changed, pixels())
    print('PASS native view projection, stencil', stencil, 'flips, rotation, edit, source-free replay')


projection(False)
projection(True)


def projector_visibility():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    mesh = bpy.data.meshes.new("Stacked planes")
    mesh.from_pydata([(x, y, z) for z in (0., .5) for x, y in ((-1,-1), (1,-1), (1,1), (-1,1))],
                     [], [(0, 1, 2, 3), (4, 5, 6, 7)])
    uv = mesh.uv_layers.new()
    for loop in mesh.loops:
        x, y, z = mesh.vertices[loop.vertex_index].co
        uv.uv[loop.index].vector = (x + 1)*.25 + z, (y + 1)*.5
    obj = bpy.data.objects.new("Visibility", mesh)
    bpy.context.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    mesh.materials.append(bpy.data.materials.new("Paint"))
    assert bpy.ops.paint.native_layer(action='START', resolution=64) == {'FINISHED'}
    opt = bpy.context.scene.material_surface
    opt.native_tool = 'PROJECTION'
    opt.image = bpy.data.images.new("Opaque", 4, 4)
    opt.image.pixels[:] = (1, 1, 1, 1) * 16
    opt.image.update()
    view = dict(size=(400, 400), center=(.5, .5), matrix=np.diag([1., 1., -1., 1.]).tolist())
    bpy.context.view_layer.update()
    tools.paint_path(bpy.context, 'PROJECTION', [view])
    stack = obj.active_material.native_paint

    def coverage():
        return np.array(stack.entries[stack.active_uid].image.pixels[3::4]).reshape(64, 64)

    assert not coverage()[:, :32].any() and coverage()[:, 32:].all()
    mesh.polygons[1].hide = True
    mesh.update()
    bpy.context.view_layer.update()
    tools.paint_path(bpy.context, 'PROJECTION', [view], 0)
    assert coverage()[:, :32].all() and not coverage()[:, 32:].any()
    before = coverage()
    for matrix in (np.eye(4), np.zeros((4, 4))):
        try:
            tools.paint_path(bpy.context, 'PROJECTION', [dict(view, matrix=matrix.tolist())], 0)
        except RuntimeError:
            pass
        else:
            raise AssertionError("Invalid or back-facing view accepted")
        np.testing.assert_array_equal(before, coverage())
    print('PASS occlusion, hidden front face, backface and invalid projector rollback')


projector_visibility()


def material_marks():
    import tempfile
    from native_eval import evaluate
    from bl_operators import material_surface_stamps as stamps
    obj = setup()
    surface = surf.Surface(obj, obj.data)
    legacy = obj.active_material.paint_stack
    points = [dict(handle(surface, 24.5/16, 32.5/64), pressure=.25),
              dict(handle(surface, 2.64, .54), pressure=1)]
    opt = bpy.context.scene.material_surface
    opt.tool = opt.native_tool = 'STAMP'
    opt.width, opt.rotation = .91, .27
    obj.data.materials[0] = bpy.data.materials.new("Native")
    assert bpy.ops.paint.native_layer(action='START', resolution=64) == {'FINISHED'}
    bpy.context.view_layer.update()
    stack = obj.active_material.native_paint
    for kind, *_ in stamps.STAMPS:
        opt.mark = kind
        expected = stamps.paint(surface, legacy, 1001, points, source.settings(opt))
        bpy.ops.ed.undo_push(message="Before stamp")
        tools.paint_path(bpy.context, 'STAMP', points)
        bpy.ops.ed.undo_push(message="After stamp")
        layer = next(e for e in reversed(list(stack.entries)) if e.kind == 'LAYER')
        targets = [e for e in stack.entries if e.image and stack.entries[e.parent_uid].parent_uid == layer.uid]
        assert len(targets) == 5 and all(e.image.packed_file for e in targets)
        first = {}
        for role in ('color', 'metallic', 'roughness', 'height', 'tangent_normal'):
            value = expected['normal' if role == 'tangent_normal' else role]
            result = evaluate(role)
            first[role] = result
            np.testing.assert_allclose(result[..., 3], expected['coverage'], atol=1e-5, rtol=0)
            if value.ndim == 2:
                np.testing.assert_allclose(result[..., 0], value*expected['coverage'], atol=1e-5, rtol=0)
            else:
                np.testing.assert_allclose(result[..., :3], value*expected['coverage'][..., None],
                                           atol=1e-5, rtol=0, err_msg=kind + role)
        layer.hidden = True
    layer.hidden = False
    assert bpy.ops.ed.undo() == {'FINISHED'}
    assert not evaluate('color').any()
    assert bpy.ops.ed.redo() == {'FINISHED'}
    for role, expected in first.items():
        np.testing.assert_array_equal(evaluate(role), expected)
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / 'stamp.blend')
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
        for role, expected in first.items():
            np.testing.assert_array_equal(evaluate(role), expected)
    stack = bpy.context.object.active_material.native_paint
    kind, handles, options = tools.mark_data(stack)
    assert kind == 'STAMP' and [p['pressure'] for p in handles] == [.25, 1]
    assert options['mark'] == stamps.STAMPS[-1][0]
    image = stack.entries[stack.active_uid].image
    image['_gu_native_stamp'][20] = 1
    try:
        tools.mark_data(stack)
    except ValueError:
        pass
    else:
        raise AssertionError("Corrupt stamp accepted")
    print("PASS bolt, scar, seam, panel, pressure, five channels, undo, redo and reload")


material_marks()


def aligned_clone():
    from native_eval import evaluate
    obj = setup()
    for loop in list(obj.data.loops)[8:]:
        uv = obj.data.uv_layers.active.uv[loop.index].vector
        uv.x = 1.5 - uv.x
    surface = surf.Surface(obj, obj.data)
    points = [handle(surface, x, .5) for x in (.5, 2.5, 3.5)]
    obj.data.materials[0] = bpy.data.materials.new("Native")
    stack = obj.active_material.native_paint
    stack.initialize(resolution=64)
    layer = stack.add('LAYER', name="Engraving")
    layer.fill = True
    values = dict(color=(.14, .3, .7), roughness=(.2,)*3, metallic=(.8,)*3,
                  height=(-.35,)*3, tangent_normal=(.8, .5, .9))
    for role, rgb in values.items():
        channel = stack.add('CHANNEL', role=role, parent_uid=layer.uid)
        channel.value = (*rgb, 1)
        if role == 'metallic':
            channel.opacity = .4
    opt = bpy.context.scene.material_surface
    opt.native_tool, opt.width, opt.source_layer, opt.strength = 'CLONE', .4, 'Engraving', 1
    bpy.context.view_layer.update()
    layer.hidden = True
    count = len(stack.entries)
    try:
        tools.paint_path(bpy.context, 'CLONE', points)
    except RuntimeError as error:
        assert 'No visible source' in str(error), error
    else:
        raise AssertionError('Empty clone accepted')
    assert len(stack.entries) == count
    layer.hidden = False
    tools.paint_path(bpy.context, 'CLONE', points)
    layer.hidden = True
    for channel in stack.entries:
        if channel.parent_uid == layer.uid:
            channel.value = (0, 0, 0, 1)
    results = {}
    values['tangent_normal'] = (.2, .5, .9)
    for role, rgb in values.items():
        result = results[role] = evaluate(role)
        alpha = .4 if role == 'metallic' else 1
        for x in (42, 54):
            np.testing.assert_allclose(result[32, x], np.array((*rgb, 1))*alpha, atol=1e-5, err_msg=role)
        assert result[32, 20, 3] == 0
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / 'clone.blend')
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
        for role, expected in results.items():
            np.testing.assert_array_equal(evaluate(role), expected)
    kind, handles, options = tools.mark_data(bpy.context.object.active_material.native_paint)
    assert kind == 'CLONE' and len(handles) == 3 and options['source_layer'] == 'Engraving'
    print("PASS aligned clone, mirrored UV, independent alpha, empty rollback, source edit and reload")


aligned_clone()


def sparse_marks():
    from native_eval import evaluate
    obj = setup()
    for loop in list(obj.data.loops)[8:]:
        uv = obj.data.uv_layers.active.uv[loop.index].vector
        uv.x += 1.5
    surface = surf.Surface(obj, obj.data)
    obj.data.materials[0] = bpy.data.materials.new("Sparse")
    stack = obj.active_material.native_paint
    stack.initialize(resolution=64)
    layer = stack.add('LAYER')
    layer.paint_rgb = True
    channel = stack.add('CHANNEL', role='color', parent_uid=layer.uid)
    image = bpy.data.images.new("Layout", 64, 64, alpha=True, tiled=True)
    image.filepath_raw = "//Layout.<UDIM>.png"
    with bpy.context.temp_override(edit_image=image):
        bpy.ops.image.tile_add(number=1003, count=1, width=64, height=64, fill=True, alpha=True,
                               color=(0, 0, 0, 0))
    image.pixels[0] = 0
    image.update()
    image.pack()
    stack.select(stack.add('TARGET', image=image, parent_uid=channel.uid).uid)
    layer.hidden = True
    bpy.context.view_layer.update()
    opt = bpy.context.scene.material_surface
    opt.width = .66
    points = [handle(surface, x, .5) for x in (.5, 2.5)]
    tools.paint_path(bpy.context, 'STAMP', points[:1])
    roles = ('color', 'metallic', 'roughness', 'height', 'tangent_normal')
    original = {role: evaluate(role) for role in roles}
    assert original['color'][32, 8, 3] > 0
    assert not evaluate('color', tile=1003).any()
    stamp = next(e for e in reversed(list(stack.entries)) if e.kind == 'LAYER')
    opt.width = .9
    tools.paint_path(bpy.context, 'CLONE', points)
    stamp.hidden = True
    for role, expected in original.items():
        np.testing.assert_allclose(evaluate(role, tile=1003), expected, atol=1e-5, err_msg=role)
        assert not evaluate(role).any()
    for entry in stack.entries:
        if entry.image:
            assert [t.number for t in entry.image.tiles] == [1001, 1003]
            assert len(entry.image.packed_files) == 2
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / 'sparse.blend')
        bpy.ops.wm.save_as_mainfile(filepath=path, compress=True)
        bpy.ops.wm.open_mainfile(filepath=path)
        for role, expected in original.items():
            np.testing.assert_allclose(evaluate(role, tile=1003), expected, atol=1e-5, err_msg=role)
            assert not evaluate(role).any()
    print("PASS five-channel stamp and aligned clone from 1001 to sparse 1003 after compressed reload")


sparse_marks()
