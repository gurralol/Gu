# SPDX-License-Identifier: GPL-2.0-or-later
"""The brush lies on the surface, so dabs keep their shape where the mesh tilts away."""
import math
from pathlib import Path
import sys

import bpy
import numpy as np
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).parent))
from native_brush import view

SIZE = 512


def square(matrix, offset=(0, 0), scale=1.0):
    """Corners and UVs of a 2 x 2 wall with the same texel size in both directions."""
    corners = [(-1, -1), (1, -1), (1, 1), (-1, 1)]
    return ([matrix @ Vector((x, 0, z)) for x, z in corners],
            [((x + 1)/2*scale + offset[0], (z + 1)/2*scale + offset[1]) for x, z in corners])


def scene(walls, *, persp=False, object_scale=(1, 1, 1)):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.experimental.use_3d_texture_paint = False
    points, uvs = [], []
    for matrix, offset, scale in walls:
        co, uv = square(matrix, offset, scale)
        points += co
        uvs += uv
    shrink = Matrix.Diagonal([1/s for s in object_scale])
    mesh = bpy.data.meshes.new("Wall")
    mesh.from_pydata([shrink @ p for p in points], [], [range(i, i + 4) for i in range(0, len(points), 4)])
    layer = mesh.uv_layers.new(name="UVMap")
    layer.uv.foreach_set('vector', np.array(uvs, dtype=np.float32).ravel())
    obj = bpy.data.objects.new("Wall", mesh)
    obj.scale = object_scale
    bpy.context.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    ctx = view()
    region = ctx['area'].spaces.active.region_3d
    region.view_rotation = Matrix.Rotation(math.radians(90), 3, 'X').to_quaternion()
    region.view_location = (0, 0, 0)
    region.view_distance = 6
    region.view_perspective = 'PERSP' if persp else 'ORTHO'
    region.update()
    bpy.ops.paint.texture_paint_toggle()
    bpy.ops.paint.add_texture_paint_slot(type='BASE_COLOR', slot_type='IMAGE', name="Canvas", width=SIZE,
                                         height=SIZE, alpha=True, color=(0, 0, 0, 1), generated_type='BLANK')
    ctx = view()
    with bpy.context.temp_override(**ctx):
        brush(ctx)
    return ctx, bpy.data.images["Canvas"]


def brush(ctx, name="Paint Hard", size=60):
    assert bpy.ops.brush.asset_activate(
        asset_library_type='ESSENTIALS',
        relative_asset_identifier='brushes/essentials_brushes-mesh_texture.blend/Brush/' + name) == {'FINISHED'}
    paint = bpy.context.tool_settings.image_paint
    paint.unified_paint_settings.size = size
    paint.unified_paint_settings.color = (1, 1, 1)
    paint.unified_paint_settings.strength = 1
    paint.brush.use_pressure_size = False
    return paint.brush


def dab(ctx, at=(0, 0, 0), radius=30, path=None, seed=0):
    """Paint at points in the world."""
    from bpy_extras.view3d_utils import location_3d_to_region_2d
    region = ctx['region']
    events = []
    for i, point in enumerate(path or [at]):
        xy = tuple(location_3d_to_region_2d(region, ctx['area'].spaces.active.region_3d, Vector(point)))
        events.append(dict(name="", mouse=xy, mouse_event=xy, is_start=i == 0, location=(0, 0, 0), pressure=1,
                           size=radius, time=i, x_tilt=0, y_tilt=0))
    with bpy.context.temp_override(**ctx):
        assert bpy.ops.paint.image_paint(stroke=events, stroke_seed=seed) == {'FINISHED'}


def red(image):
    data = np.empty(len(image.pixels), dtype=np.float32)
    image.pixels.foreach_get(data)
    return data.reshape(SIZE, SIZE, -1)[..., 0]


def shape(mask):
    """Center, and the lengths of the long and short axis, in texels."""
    y, x = np.nonzero(mask > .5)
    assert len(x) > 30, len(x)
    points = np.stack((x, y))
    spread = np.sqrt(np.linalg.eigvalsh(np.cov(points)))*2
    return points.mean(1), spread[1], spread[0]


def tilted(degrees, axis='Z'):
    return Matrix.Rotation(math.radians(degrees), 3, axis)


def check_round():
    ctx, image = scene([(tilted(0), (0, 0), 1)])
    dab(ctx)
    _, size, other = shape(red(image))
    assert size/other < 1.03
    for persp in (False, True):
        for axis in 'ZX':
            for degrees in (40, 70, 78):
                ctx, image = scene([(tilted(degrees, axis), (0, 0), 1)], persp=persp)
                dab(ctx)
                center, long, short = shape(red(image))
                assert long/short < 1.04, (persp, axis, degrees, long/short)
                np.testing.assert_allclose(center, SIZE/2, atol=1.5)
                if not persp:
                    np.testing.assert_allclose(long, size, rtol=.04)
    # The setting brings the old stretched dab back.
    ctx, image = scene([(tilted(70), (0, 0), 1)])
    bpy.context.tool_settings.image_paint.use_follow_surface = False
    dab(ctx)
    _, long, short = shape(red(image))
    assert long/short > 2.5, long/short


def check_scaled_object():
    ctx, image = scene([(tilted(60), (0, 0), 1)], object_scale=(1.6, .8, 1.2))
    dab(ctx)
    _, long, short = shape(red(image))
    assert long/short < 1.04, long/short


def check_mirror():
    left = Matrix.Scale(-1, 3, (1, 0, 0))
    wall = tilted(60)
    # Two walls that mirror each other, side by side in the UV map.
    points, _ = square(wall @ Matrix.Scale(.45, 3))
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.experimental.use_3d_texture_paint = False
    points = [p + Vector((.6, 0, 0)) for p in points]
    mirrored = [left @ p for p in points]
    mesh = bpy.data.meshes.new("Wall")
    mesh.from_pydata(points + mirrored, [], [(0, 1, 2, 3), (7, 6, 5, 4)])
    uv = [(.05, .05), (.45, .05), (.45, .45), (.05, .45)]
    other = [(x + .5, y + .5) for x, y in uv]
    mesh.uv_layers.new(name="UVMap").uv.foreach_set(
        'vector', np.array(uv + other[::-1], dtype=np.float32).ravel())
    mesh.use_mirror_x = True
    obj = bpy.data.objects.new("Wall", mesh)
    bpy.context.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    ctx = view()
    region = ctx['area'].spaces.active.region_3d
    region.view_rotation = Matrix.Rotation(math.radians(90), 3, 'X').to_quaternion()
    region.view_location = (0, 0, 0)
    region.view_distance = 4
    region.view_perspective = 'ORTHO'
    region.update()
    bpy.ops.paint.texture_paint_toggle()
    bpy.ops.paint.add_texture_paint_slot(type='BASE_COLOR', slot_type='IMAGE', name="Canvas", width=SIZE,
                                         height=SIZE, alpha=True, color=(0, 0, 0, 1), generated_type='BLANK')
    ctx = view()
    with bpy.context.temp_override(**ctx):
        brush(ctx)
    dab(ctx, (.6, 0, 0), 12)
    data = red(bpy.data.images["Canvas"])
    half = SIZE//2
    first, second = data[:half, :half], data[half:, half:]
    for part in (first, second):
        _, long, short = shape(part)
        assert long/short < 1.1, long/short
    assert abs(np.count_nonzero(first) - np.count_nonzero(second)) < .03*np.count_nonzero(first)


def check_edge():
    """With the cursor just off the mesh, the brush still paints what it touches."""
    ctx, image = scene([(tilted(0), (0, 0), 1)])
    dab(ctx, (1.02, 0, 0))
    off_mesh = np.count_nonzero(red(image) > .5)
    assert off_mesh > 30, off_mesh


def stroke_on(matrix, settings, jitter):
    """Paint the same path across a wall, however the wall is turned."""
    ctx, image = scene([(matrix, (0, 0), 1)])
    tool = bpy.context.tool_settings.image_paint.brush
    tool.stroke_method = 'SPACE'
    tool.jitter = jitter
    tool.texture_paint_settings.use_deposition = True
    for name, value in settings.items():
        setattr(tool.texture_paint_settings, name, value)
    dab(ctx, radius=15, path=[matrix @ Vector((x, 0, .4*x)) for x in np.linspace(-.7, .7, 30)], seed=7)
    return red(image)


def check_stroke():
    """A stroke on a tilted wall matches the same stroke on a wall that faces the view."""
    cases = dict(
        flow=(dict(flow=.1, use_build_up=True, use_spacing_compensation=True), 0),
        taper=(dict(start_taper=.5, end_taper=.5), 0),
        scatter=(dict(scatter_along=.6, scatter_across=1.2, extra_stamps=2), 0),
        jitter=({}, .6))
    for name, (settings, jitter) in cases.items():
        flat = stroke_on(tilted(0), settings, jitter)
        for axis in 'ZX':
            turned = stroke_on(tilted(65, axis), settings, jitter)
            difference = np.abs(flat - turned).sum()/flat.sum()
            print("stroke", name, axis, round(float(difference), 4), flush=True)
            assert flat.sum() > 500 and difference < .06, (name, axis, difference)


def write(image, data):
    image.pixels.foreach_set(data.astype(np.float32).ravel())
    image.update()


def equip_tip(ctx, kind='mask', angle=0, rake=False):
    """Give the brush a square tip with one corner missing, so a wrong turn or a stretch shows."""
    data = np.ones((64, 64, 4))
    data[..., :3] = 0
    data[12:52, 12:52, :3] = 1
    data[36:52, 36:52, :3] = 0
    image = bpy.data.images.new("Tip", 64, 64)
    write(image, data)
    texture = bpy.data.textures.new("Tip", 'IMAGE')
    texture.image = image
    texture.extension = 'CLIP'
    # The essentials brushes cannot hold a local texture.
    settings = bpy.context.tool_settings.image_paint
    tool = settings.brush.copy()
    tool.name = "Tip"
    tool.asset_mark()
    with bpy.context.temp_override(**ctx):
        assert bpy.ops.brush.asset_activate(
            asset_library_type='LOCAL', relative_asset_identifier="Brush/Tip") == {'FINISHED'}
    tool = settings.brush
    assert tool.name == "Tip"
    if kind == 'color':
        tool.texture = texture
        slot = tool.texture_slot
        slot.map_mode = 'VIEW_PLANE'
    else:
        tool.mask_texture = texture
        slot = tool.mask_texture_slot
        slot.mask_map_mode = 'VIEW_PLANE'
    slot.angle = angle
    slot.use_rake = rake
    return tool


def checker():
    y, x = np.mgrid[:SIZE, :SIZE]
    data = np.ones((SIZE, SIZE, 4))
    data[..., :3] = ((x//16 + y//24) % 2)[..., None]
    return data


def tool_on(matrix, name, persp=False):
    """Use one kind of brush on a wall, however the wall is turned. Returns the change."""
    ctx, image = scene([(matrix, (0, 0), 1)], persp=persp)
    path, radius = [matrix @ Vector((x, 0, .6*x)) for x in np.linspace(-.5, .5, 12)], 30
    if name in {'stamp', 'rake', 'color', 'anchored'}:
        tool = equip_tip(ctx, 'color' if name == 'color' else 'mask', .3, name in {'rake', 'color'})
        if name == 'stamp':
            path = path[5:6]
        elif name == 'anchored':
            tool.stroke_method = 'ANCHORED'
            path = [matrix @ Vector(p) for p in ((0, 0, 0), (.15, 0, .1), (.3, 0, .2))]
    else:
        write(image, checker())
        with bpy.context.temp_override(**ctx):
            tool = brush(ctx, dict(smear="Smear", blur="Blur", clone="Clone")[name])
        if name == 'clone':
            bpy.context.scene.cursor.location = matrix @ Vector((-.5, 0, -.3))
            path = [matrix @ Vector((x, 0, .2)) for x in np.linspace(.13, .5, 10)]
    before = red(image)
    dab(ctx, radius=radius, path=path)
    after = red(image)
    assert np.abs(after - before).sum() > 100, name
    return before, after


def check_tools():
    """Tips, stamps, smear, blur and clone do on a tilted wall what they do on one that faces the view."""
    for name in ('stamp', 'rake', 'color', 'anchored', 'smear', 'blur', 'clone'):
        before, flat = tool_on(tilted(0), name)
        for axis in 'ZX':
            _, turned = tool_on(tilted(60, axis), name)
            difference = np.abs(flat - turned).sum()/np.abs(flat - before).sum()
            print("tool", name, axis, round(float(difference), 4), flush=True)
            # Threads that blur read each other's pixels, so its result varies a little. Painting from
            # the view differs by more than .4 for every tool.
            assert difference < (.1 if name == 'blur' else .02), (name, axis, difference)


def check_record():
    """A recorded stroke lands like a painted one."""
    from bpy_extras.view3d_utils import location_3d_to_region_2d
    results = []
    for matrix in (tilted(0), tilted(60), tilted(60, 'X')):
        for tipped in (False, True):
            ctx, _ = scene([(matrix, (0, 0), 1)])
            bpy.ops.paint.texture_paint_toggle()
            bpy.context.object.data.materials.clear()
            bpy.context.object.data.materials.append(bpy.data.materials.new("Recorded"))
            bpy.context.object.active_material.node_tree.nodes.clear()
            assert bpy.ops.paint.native_layer(action='START', resolution=SIZE) == {'FINISHED'}
            if bpy.context.mode != 'PAINT_TEXTURE':
                bpy.ops.paint.texture_paint_toggle()
            stack = bpy.context.object.active_material.native_paint
            stack.select(stack.active_uid)
            ctx = view()
            with bpy.context.temp_override(**ctx):
                brush(ctx)
                if tipped:
                    equip_tip(ctx)
                xy = tuple(location_3d_to_region_2d(
                    ctx['region'], ctx['area'].spaces.active.region_3d, matrix @ Vector((.2, 0, .1))))
                assert bpy.ops.paint.native_record(
                    'EXEC_DEFAULT', stroke=[dict(
                        name="", mouse=xy, mouse_event=xy, is_start=True, location=(0, 0, 0), size=40, pressure=1,
                        x_tilt=0, y_tilt=0, time=0)], project=True,
                    color=(1, 1, 1)) == {'FINISHED'}
            stack = bpy.context.object.active_material.native_paint
            image = stack.entries.get(stack.active_uid).image
            data = np.empty(len(image.pixels), dtype=np.float32)
            image.pixels.foreach_get(data)
            results.append(data.reshape(SIZE, SIZE, 4)[..., 3])
            if not tipped:
                _, long, short = shape(results[-1])
                assert long/short < 1.04, long/short
    for i in range(2, 6):
        difference = np.abs(results[i] - results[i % 2]).sum()/results[i % 2].sum()
        print("record", i, round(float(difference), 4), flush=True)
        assert difference < .05, (i, difference)


CHECKS = dict(round=check_round, scaled=check_scaled_object, mirror=check_mirror, edge=check_edge,
              stroke=check_stroke, tools=check_tools, record=check_record)

if __name__ == "__main__":
    chosen = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else CHECKS
    for name in chosen or CHECKS:
        CHECKS[name]()
        print("PASS", name, flush=True)
