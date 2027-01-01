# SPDX-License-Identifier: GPL-2.0-or-later
"""Choose UV tiles when painting starts, and add tiles to a painted material without losing anything."""
from pathlib import Path
import sys
import tempfile

import bpy
import numpy as np
from bpy_extras.view3d_utils import location_3d_to_region_2d

sys.path.insert(0, str(Path(__file__).parent))
from native_channels import editor, equip, paint, samples, view
from native_eval import evaluate
from bl_operators import paint_surface
from bl_operators.material_workspace import stack_tiles, uv_tiles

SIZE = 64


def strip(offsets, *, size=.8, inset=.1, empty=True, first=0):
    """One separate quad per tile offset. All quads use the first material."""
    bpy.ops.wm.read_factory_settings(use_empty=empty)
    if not empty:
        bpy.data.objects.remove(bpy.data.objects["Cube"])
    verts, faces = [], []
    for i in range(len(offsets)):
        faces.append(tuple(len(verts) + (k+first) % 4 for k in range(4)))
        verts += [(i*2, 0, 0), (i*2+1, 0, 0), (i*2+1, 1, 0), (i*2, 1, 0)]
    mesh = bpy.data.meshes.new("Strip")
    mesh.from_pydata(verts, [], faces)
    obj = bpy.data.objects.new("Strip", mesh)
    bpy.context.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    layer = mesh.uv_layers.new()
    for i, (u, v) in enumerate(offsets):
        for k, (x, y) in enumerate(((0, 0), (1, 0), (1, 1), (0, 1))):
            layer.uv[i*4+(k-first) % 4].vector = u+inset+x*size, v+inset+y*size
    mesh.materials.append(bpy.data.materials.new("Strip"))
    bpy.context.view_layer.update()
    return obj


def stack():
    return bpy.context.object.active_material.native_paint


def pixels(image):
    return {tile.number if image.source == 'TILED' else 1001: np.array(tile.pixels[:]) for tile in image.tiles}


def detection():
    for offsets, settings, expected in (
            ([(0, 0)], {}, [1001]),
            ([(0, 0), (2, 0), (0, 1)], {}, [1001, 1003, 1011]),
            ([(3, 2)], {}, [1024]),
            ([(0, 0), (1, 0)], dict(size=1, inset=0), [1001, 1002]),
            ([(0, 0)], dict(size=6, inset=0), [1001]),
            ([(-1, 0)], {}, [1001])):
        obj = strip(offsets, **settings)
        assert uv_tiles(obj, obj.active_material) == expected, (offsets, uv_tiles(obj, obj.active_material))
    obj = strip([(0, 0), (1, 0)])
    obj.data.materials.append(bpy.data.materials.new("Second"))
    obj.data.polygons[1].material_index = 1
    assert [uv_tiles(obj, slot.material) for slot in obj.material_slots] == [[1001], [1002]]
    print("PASS tiles from UVs, with gaps, shared borders, repeats and materials", flush=True)


def start():
    for tiles, expected in (("", [1001, 1003, 1011]), ("1002 1001", [1001, 1002]), ("1005", [1005])):
        strip([(0, 0), (2, 0), (0, 1)])
        assert bpy.ops.material.native_start(resolution=SIZE, tiles=tiles) == {'FINISHED'}
        assert stack_tiles(stack()) == expected
        layer = next(e for e in stack().entries if e.kind == 'LAYER').uid
        for channel in ('height', 'mask'):
            assert bpy.ops.material.native_target(uid=layer, channel=channel) == {'FINISHED'}
        for entry in stack().entries:
            if entry.image:
                assert [t.number for t in entry.image.tiles] == expected and entry.image.packed_files
        for number in expected:
            evaluate('color', tile=number)
    strip([(0, 0)])
    for wrong in ("1000", "2001", "first", "1001-1003"):
        assert bpy.ops.material.native_start(resolution=SIZE, tiles=wrong) == {'CANCELLED'}, wrong
        assert not stack().version and not stack().entries
    obj = strip([(0, 0), (1, 0), (4, 0)])
    obj.data.materials.append(bpy.data.materials.new("Second"))
    obj.data.polygons[1].material_index = obj.data.polygons[2].material_index = 1
    for slot in obj.material_slots:
        slot.material.paint_resolution = SIZE
    assert bpy.ops.material.set_batch() == {'FINISHED'}
    assert [stack_tiles(slot.material.native_paint) for slot in obj.material_slots] == [[1001], [1002, 1005]]
    print("PASS start on chosen and detected tiles, and refuse invalid numbers", flush=True)


def painted():
    """Color with recorded fills, a height canvas with unsaved pixels and a mask with a hole."""
    strip([(0, 0), (1, 0), (2, 1)])
    assert bpy.ops.material.native_start(resolution=SIZE, tiles="1001") == {'FINISHED'}
    layer = next(e for e in stack().entries if e.kind == 'LAYER').uid
    bpy.context.tool_settings.image_paint.unified_paint_settings.color = (.2, .4, .6)
    paint_surface.fill_region(bpy.context, dict(face=0, point=[.5, .5, 0], uv=[.5, .5]))
    rng = np.random.default_rng(3)
    for channel in ('height', 'mask'):
        assert bpy.ops.material.native_target(uid=layer, channel=channel) == {'FINISHED'}
        image = stack().entries[stack().active_uid].image
        values = rng.random(SIZE*SIZE*4, dtype=np.float32)
        image.pixels.foreach_set(values)
        image.update()
        assert image.is_dirty
    assert bpy.ops.material.native_target(uid=layer, channel='color') == {'FINISHED'}
    return layer


def canvases():
    return {e.uid: pixels(e.image) for e in stack().entries if e.image}


def same(first, second):
    assert first.keys() == second.keys()
    for uid, tiles in first.items():
        assert tiles.keys() == second[uid].keys(), (uid, list(tiles), list(second[uid]))
        for number, values in tiles.items():
            np.testing.assert_array_equal(values, second[uid][number], err_msg=f"{uid} {number}")


def add():
    for first in (["1002, 1013"], ["1002", "1013"]):
        painted()
        mat = bpy.context.object.active_material
        names = {e.uid: e.image.name for e in stack().entries if e.image}
        active = stack().active_uid
        before = canvases()
        colors = {role: evaluate(role) for role in ('color', 'height')}
        bpy.ops.ed.undo_push(message="Painted")
        for tiles in first:
            assert bpy.ops.material.native_tiles(tiles=tiles) == {'FINISHED'}
            bpy.ops.ed.undo_push(message="Tiles")
        assert stack_tiles(stack()) == [1001, 1002, 1013] and stack().active_uid == active
        after = canvases()
        masks = {e.uid for e in stack().entries if e.kind == 'MASK'}
        for uid, tiles in after.items():
            np.testing.assert_array_equal(tiles[1001], before[uid][1001])
            for number in (1002, 1013):
                np.testing.assert_array_equal(tiles[number], 1 if uid in masks else 0)
            assert stack().entries[uid].image.name == names[uid]
            assert len(stack().entries[uid].image.packed_files) == 3
        for role, expected in colors.items():
            np.testing.assert_array_equal(evaluate(role), expected, err_msg=role)
            assert not evaluate(role, tile=1013).any(), role
        # The records still replay, and the new tiles can be filled.
        verify()
        bpy.context.tool_settings.image_paint.unified_paint_settings.color = (1, 0, 0)
        paint_surface.fill_region(bpy.context, dict(face=2, point=[4.5, .5, 0], uv=[2.5, 1.5]))
        assert evaluate('color', tile=1013).reshape(-1, 4)[SIZE*SIZE//2 + SIZE//2, 0] > .99
        np.testing.assert_array_equal(evaluate('color'), colors['color'])
        live = [n.image for n in mat.node_tree.nodes if n.type == 'TEX_IMAGE' and n.image]
        assert live and all([t.number for t in image.tiles] == [1001, 1002, 1013] for image in live)
    with tempfile.TemporaryDirectory() as folder:
        saved = canvases()
        path = str(Path(folder) / "tiles.blend")
        assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
        assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
        same(canvases(), saved)
        assert not [image.name for image in bpy.data.images if "previous" in image.name]
    print("PASS add tiles and keep unsaved paint, masks, records and live output", flush=True)


def verify():
    """Replay the recorded fills from their original and compare with the canvas."""
    material = bpy.context.object.active_material
    assert bpy.ops.paint.native_record(action='VERIFY', material=material.name,
                                       uid=material.native_paint.active_uid) == {'FINISHED'}


def undo():
    painted()
    bpy.ops.ed.undo_push(message="Painted")
    before = canvases()
    assert bpy.ops.material.native_tiles(tiles="1002") == {'FINISHED'}
    bpy.ops.ed.undo_push(message="Tiles")
    after = canvases()
    for _ in range(3):
        assert bpy.ops.ed.undo() == {'FINISHED'}
        same(canvases(), before)
        verify()
        assert bpy.ops.ed.redo() == {'FINISHED'}
        same(canvases(), after)
        verify()
    print("PASS undo and redo tiles with unsaved paint", flush=True)


def refuse():
    painted()
    before = canvases()
    count = len(bpy.data.images)
    for wrong in ("1001", "", "900", "two"):
        assert bpy.ops.material.native_tiles(tiles=wrong) == {'CANCELLED'}, wrong
    same(canvases(), before)
    assert len(bpy.data.images) == count
    print("PASS refuse existing and invalid tiles", flush=True)


def strokes():
    """Brushes paint the tiles that exist. Faces may start on the border of the next tile."""
    def begin(offsets, tiles, first):
        obj = strip(offsets, size=1, inset=0, empty=False, first=first)
        obj.select_set(True)
        assert bpy.ops.material.native_start(resolution=256, tiles=tiles) == {'FINISHED'}
        with bpy.context.temp_override(**view()):
            bpy.ops.view3d.view_axis(type='TOP')
            bpy.ops.view3d.view_selected()
        ctx = editor(True)
        region, view3d = ctx['region'], ctx['area'].spaces.active.region_3d
        view3d.update()
        start, end = (location_3d_to_region_2d(region, view3d, (x, .5, 0)) for x in (.2, len(offsets)*2-1.2))
        events = samples(lambda x, y: (0, 0), 'line', 96)
        for i, event in enumerate(events):
            point = start.lerp(end, i/(len(events)-1))
            event['mouse'] = event['mouse_event'] = tuple(point)
        return ctx, events

    def coverage():
        image = stack().entries[stack().active_uid].image
        return {number: values.reshape(-1, 4)[:, 3].sum() for number, values in pixels(image).items()}

    for first in range(4):
        # The missing tile is not painted elsewhere, and does not stop the stroke.
        results = []
        for tiles in ("1001 1002 1013", "1001 1002"):
            ctx, events = begin([(0, 0), (1, 0), (2, 1)], tiles, first)
            with bpy.context.temp_override(**ctx):
                equip(ctx)
                paint(ctx, events)
            results.append(coverage())
        full, partial = results
        assert min(full.values()) > 200, (first, full)
        for number in (1001, 1002):
            assert abs(partial[number] - full[number]) < .01*full[number], (first, full, partial)
    ctx, events = begin([(2, 1)], "1001 1002", 0)
    with bpy.context.temp_override(**ctx):
        equip(ctx)
        try:
            bpy.ops.paint.image_paint(stroke=events)
        except RuntimeError as error:
            assert "Add UV Tiles" in str(error), error
        else:
            raise AssertionError("A stroke without any tile must explain itself")
    assert not any(coverage().values())

    # A canvas that lost a tile of its material is damaged, so nothing is painted.
    ctx, events = begin([(0, 0), (1, 0)], "1001 1002", 0)
    layer = next(e for e in stack().entries if e.kind == 'LAYER').uid
    assert bpy.ops.material.native_target(uid=layer, channel='height') == {'FINISHED'}
    assert bpy.ops.material.native_target(uid=layer, channel='color') == {'FINISHED'}
    image = stack().entries[stack().active_uid].image
    image.tiles.remove(image.tiles[1])
    with bpy.context.temp_override(**ctx):
        equip(ctx)
        try:
            bpy.ops.paint.image_paint(stroke=events)
        except RuntimeError as error:
            assert "Missing or resized" in str(error), error
        else:
            raise AssertionError("A damaged canvas must refuse the stroke")
    assert not any(coverage().values())
    print("PASS strokes paint existing tiles and report missing ones", flush=True)


def smart():
    bpy.ops.wm.read_factory_settings()
    obj = bpy.context.object
    obj.modifiers.new("Bevel", 'BEVEL').segments = 3
    bpy.ops.object.modifier_apply(modifier="Bevel")
    faces = obj.data.polygons
    uv = obj.data.uv_layers.active.uv
    for face in faces:
        for k, loop in enumerate(face.loop_indices):
            x, y = ((0, 0), (1, 0), (1, 1), (0, 1))[k % 4]
            row, col = divmod(face.index, 8)
            uv[loop].vector = (face.index >= len(faces)//2) + .02+(col+x*.9)/8.5, .02+(row % 8+y*.9)/8.5
    bpy.context.view_layer.update()
    expected = None
    for start in ("", "1001"):
        mat = obj.active_material = bpy.data.materials.new("Smart")
        assert bpy.ops.material.native_start(resolution=128, tiles=start) == {'FINISHED'}
        item = mat.native_paint
        assert bpy.ops.material.smart_material(kind='offline-smart-005') == {'FINISHED'}
        if start:
            first = evaluate('color')
            assert bpy.ops.material.native_tiles(tiles="1002") == {'FINISHED'}
            np.testing.assert_allclose(evaluate('color'), first, atol=.02)
        assert stack_tiles(item) == [1001, 1002]
        maps = {e.image for e in item.entries if e.image and e.image.get("gu_map_signature")}
        assert maps
        for image in maps:
            values = pixels(image)
            assert all(tile.reshape(-1, 4)[:, 3].any() for tile in values.values()), image.name
        results = [evaluate('color', tile=tile).reshape(-1, 4)[:, :3] for tile in (1001, 1002)]
        assert all(result.std() > .02 for result in results)
        if start:
            np.testing.assert_allclose(results[1], expected, atol=1e-5)
        expected = results[1]
    print("PASS smart materials on several tiles, before and after adding them", flush=True)


if __name__ == '__main__':
    chosen = sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else ()
    for check in (detection, start, add, undo, refuse, strokes, smart):
        if not chosen or check.__name__ in chosen:
            check()
