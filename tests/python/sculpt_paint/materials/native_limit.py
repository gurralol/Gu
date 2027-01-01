# SPDX-License-Identifier: GPL-2.0-or-later
"""Limit brushes to a part of the surface, per material, in the 3D view and the Image Editor."""
from pathlib import Path
import sys
import tempfile

import bpy
import numpy as np
from bpy_extras.view3d_utils import location_3d_to_region_2d

sys.path.insert(0, str(Path(__file__).parent))
from native_channels import editor, paint, samples, view
from native_tiles import strip
from bl_operators import paint_limit
from bl_operators.material_workspace import stack_tiles

SIZE = 256


def stack(slot=0):
    return bpy.context.object.material_slots[slot].material.native_paint


def ramp(name="Ramp", tiles=(1001,)):
    """Brightness rises from 0 to 1 along U. Each further tile is reversed."""
    from bl_operators.paint_maps import packed_tiles
    maps = {}
    for i, tile in enumerate(tiles):
        rgba = np.ones((SIZE, SIZE, 4), np.float32)
        rgba[..., :3] = ((np.arange(SIZE)+.5)/SIZE)[:, None]
        maps[tile] = rgba[:, ::-1].copy() if i % 2 else rgba
    return packed_tiles(name, maps)


def alpha(slot=0):
    """Painted coverage of the color canvas by tile."""
    s = stack(slot)
    image = next(e.image for e in s.entries if e.kind == 'TARGET')
    return {tile.number if image.source == 'TILED' else 1001:
            np.array(tile.pixels[:]).reshape(SIZE, SIZE, 4)[..., 3] for tile in image.tiles}


def scene(offsets, materials=1):
    """Square faces in a row, seen from above."""
    obj = strip(offsets, size=1, inset=0, empty=False)
    for i in range(1, materials):
        obj.data.materials.append(bpy.data.materials.new(f"Set {i}"))
        obj.data.polygons[i].material_index = i
    obj.select_set(True)
    assert bpy.ops.material.start_all(resolution=SIZE) == {'FINISHED'}
    return obj


def stroke(projected, count=1, brush_name='Paint Hard', *, height=.5, invert=False, pick=None):
    """Paint across all faces at this height."""
    if projected:
        with bpy.context.temp_override(**view()):
            bpy.ops.view3d.view_axis(type='TOP')
            bpy.ops.view3d.view_selected()
    ctx = editor(projected)
    region = ctx['region']
    events = samples(lambda x, y: (0, 0), 'line', 160)
    if projected:
        view3d = ctx['area'].spaces.active.region_3d
        view3d.update()
        start, end = (location_3d_to_region_2d(region, view3d, (x, height, 0)) for x in (-.2, count*2-.8))
    for i, event in enumerate(events):
        t = i/(len(events)-1)
        if projected:
            point = tuple(start.lerp(end, t))
        else:
            point = region.view2d.view_to_region(-.1+1.2*t, height, clip=False)
        event['mouse'] = event['mouse_event'] = point
        event['size'] = 16
    with bpy.context.temp_override(**ctx):
        bpy.ops.brush.asset_activate(
            asset_library_type='ESSENTIALS',
            relative_asset_identifier='brushes/essentials_brushes-mesh_texture.blend/Brush/' + brush_name)
        settings = bpy.context.tool_settings.image_paint
        brush = settings.brush
        assert brush.name == brush_name
        brush.use_pressure_size = brush.use_pressure_strength = False
        brush.strength = settings.unified_paint_settings.strength = 1
        brush.size = settings.unified_paint_settings.size = 16
        if pick:
            # Ctrl-click sets the cursor here. Its depth lookup needs a window.
            bpy.context.scene.cursor.location = pick
        if invert:
            bpy.ops.paint.image_paint(stroke=events, mode='INVERT')
        else:
            paint(ctx, events)


def row(values):
    """Coverage along the middle of the stroke, without the outer border."""
    return values[SIZE//2, 8:-8]


U = ((np.arange(SIZE)+.5)/SIZE)[8:-8]


def brushes():
    """The result follows the map exactly, and only the chosen range."""
    for projected in (True, False):
        for settings, expected in ((None, np.ones_like(U)),
                                   ((0, 1, False), U),
                                   ((.25, .75, False), np.clip((U-.25)/.5, 0, 1)),
                                   ((.25, .75, True), 1-np.clip((U-.25)/.5, 0, 1)),
                                   ((.5, .5, False), (U >= .5).astype(float))):
            scene([(0, 0)])
            if settings:
                stack().limit_to('IMAGE', image=ramp(), start=settings[0], end=settings[1])
                stack().invert_limit = settings[2]
            stroke(projected)
            found = row(alpha()[1001])
            error = np.abs(found-expected)
            if settings and settings[0] == settings[1]:
                error[np.abs(U-.5) < 2/SIZE] = 0
            assert error.max() < .02, (projected, settings, error.max(), found[::24], expected[::24])
    print("PASS brushes follow the limit in both editors", flush=True)


def tiles():
    scene([(0, 0), (1, 0)])
    assert stack_tiles(stack()) == [1001, 1002]
    stack().limit_to('IMAGE', image=ramp(tiles=(1001, 1002)))
    stroke(True, 2)
    found = alpha()
    np.testing.assert_allclose(row(found[1001]), U, atol=.02)
    np.testing.assert_allclose(row(found[1002]), U[::-1], atol=.02)
    print("PASS every UV tile reads its own part of the map", flush=True)


def materials():
    """Materials that share UVs have separate limits."""
    scene([(0, 0), (0, 0), (0, 0)], 3)
    stack(0).limit_to('IMAGE', image=ramp())
    stack(1).limit_to('IMAGE', image=ramp())
    stack(1).invert_limit = True
    stroke(True, 3)
    for slot, expected in enumerate((U, 1-U, np.ones_like(U))):
        np.testing.assert_allclose(row(alpha(slot)[1001]), expected, atol=.02, err_msg=str(slot))
    print("PASS separate limits for each material", flush=True)


def clone():
    """The Clone brush copies other paint of the same canvas, and follows the limit."""
    for limited in (False, True):
        obj = scene([(0, 0)])
        s = stack()
        stroke(True, height=.75)
        image = next(e.image for e in s.entries if e.kind == 'TARGET')
        before = np.array(image.pixels[:]).reshape(SIZE, SIZE, 4)
        assert before[SIZE*3//4, 128, 3] > .99 and before[SIZE//4, 128, 3] == 0, before[::16, 128, 3]
        if limited:
            s.limit_to('IMAGE', image=ramp(), start=.5, end=.5)
        # The first dab is left of the face, level with the picked point.
        stroke(True, brush_name='Clone', height=.25, pick=(-.2, .75, 0))
        after = np.array(image.pixels[:]).reshape(SIZE, SIZE, 4)
        found = after[SIZE//4, 16:-16]
        expected = (U[8:-8] >= .5) if limited else np.ones(len(found), bool)
        inside = np.abs(U[8:-8]-.5) > 2/SIZE
        assert (found[expected & inside, 3] > .95).all(), found[::16, 3]
        np.testing.assert_allclose(found[expected & inside, :3], before[SIZE*3//4, 128, :3].reshape(1, 3).repeat(
            (expected & inside).sum(), 0), atol=.03)
        assert not found[~expected & inside, 3].any()
    print("PASS Clone brush copies paint inside the limit", flush=True)


def stencil():
    """The Mask brush protects an area from other brushes, and Ctrl releases it."""
    scene([(0, 0)])
    paint_settings = bpy.context.tool_settings.image_paint
    assert bpy.ops.material.brush_stencil() == {'FINISHED'}
    image = paint_settings.stencil_image
    assert image and paint_settings.use_stencil_layer and not any(image.pixels[:][::4])
    stroke(True, brush_name='Mask')
    drawn = np.array(image.pixels[:]).reshape(SIZE, SIZE, 4)[..., 0]
    assert row(drawn).min() > .95 and drawn[8:16].max() == 0, (drawn[::16, 128], row(drawn)[::16])
    assert not alpha()[1001].any()
    stroke(True)
    assert row(alpha()[1001]).max() < .05
    stroke(True, brush_name='Mask', invert=True)
    assert row(np.array(image.pixels[:]).reshape(SIZE, SIZE, 4)[..., 0]).max() < .05
    stroke(True)
    assert row(alpha()[1001]).min() > .95
    print("PASS Mask brush protects and releases", flush=True)


def kinds():
    """Every choice of the menu selects some of a real shape, but not all of it."""
    bpy.ops.wm.read_factory_settings()
    bpy.data.objects.remove(bpy.context.object)
    bpy.ops.mesh.primitive_monkey_add()
    obj = bpy.context.object
    obj.data.materials.append(bpy.data.materials.new("Head"))
    assert bpy.ops.material.native_start(resolution=SIZE) == {'FINISHED'}
    s = obj.active_material.native_paint
    shares = {}
    for kind in paint_limit.KINDS:
        assert bpy.ops.material.brush_limit(kind=kind) == {'FINISHED'} and s.limit_kind == kind
        values = np.array(s.limit_image.pixels[:]).reshape(-1, 4)
        values = values[values[:, 3] > 0][:, paint_limit.KINDS[kind][2]]
        amount = np.clip((values-s.limit_start)/(s.limit_end-s.limit_start), 0, 1)
        shares[kind] = round(float(amount.mean()), 3)
        assert .02 < amount.mean() < .8 and amount.max() == 1 and amount.min() == 0, (kind, shares)
    assert shares['UPWARD'] + shares['DOWNWARD'] < 1
    # Only one generated map stays in the file, and an unchanged mesh keeps it.
    assert sum("gu_map_role" in image for image in bpy.data.images) == 1
    before = s.limit_image
    s.limit_start = .4
    assert bpy.ops.material.brush_limit(update=True) == {'FINISHED'}
    assert s.limit_image == before and abs(s.limit_start-.4) < 1e-6
    for vertex in obj.data.vertices:
        vertex.co.z *= -2
    assert bpy.ops.material.brush_limit(update=True) == {'FINISHED'}
    assert s.limit_image != before and s.limit_kind == 'TOP' and abs(s.limit_start-.4) < 1e-6
    # New UV tiles get their part of the map.
    assert bpy.ops.material.native_tiles(tiles="1002") == {'FINISHED'}
    assert [tile.number for tile in s.limit_image.tiles] == [1001, 1002] and abs(s.limit_start-.4) < 1e-6
    assert bpy.ops.material.brush_limit(kind='NONE') == {'FINISHED'} and not s.limit_image
    assert not any("gu_map_role" in image for image in bpy.data.images)
    print("PASS all limits on a real shape", shares, flush=True)


def reopen():
    scene([(0, 0)])
    bpy.context.tool_settings.image_paint.mode = 'MATERIAL'
    stack().limit_to('IMAGE', image=ramp(), start=.25, end=.75)
    assert bpy.ops.paint.native_layer(action='SNAPSHOT', name="Copy") == {'FINISHED'}
    copy = bpy.data.materials["Copy"].native_paint
    assert copy.limit_kind == 'NONE' and not copy.limit_image and stack().limit_image.users == 1
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / "limit.blend")
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
    bpy.context.view_layer.objects.active = bpy.data.objects["Strip"]
    assert stack().limit_kind == 'IMAGE' and stack().limit_image.users == 1
    stroke(True)
    np.testing.assert_allclose(row(alpha()[1001]), np.clip((U-.25)/.5, 0, 1), atol=.02)
    # Deleting the map in the file browser of Blender removes the limit instead of blocking the brush.
    bpy.data.images.remove(stack().limit_image)
    assert stack().limit_image is None
    print("PASS limit after saving, copying and losing its map", flush=True)


if __name__ == "__main__":
    names = sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else []
    for check in (brushes, tiles, materials, clone, stencil, kinds, reopen):
        if not names or check.__name__ in names:
            check()
