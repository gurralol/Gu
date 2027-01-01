# SPDX-License-Identifier: GPL-2.0-or-later
"""One projected stroke across adjacent faces with independent material stacks."""
from pathlib import Path
import sys
import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from assets_test import activate
from strokes import paint, pixels, samples, set_view3d_context_override

udim = '--udim' in sys.argv
mixed = '--mixed' in sys.argv
native = udim or mixed or '--native' in sys.argv
bpy.ops.wm.read_factory_settings(use_empty=True)
mesh = bpy.data.meshes.new("Two panels")
mesh.from_pydata([(x, 0, z) for z in (-1, 1) for x in (-1, 0, 1)], [],
                 [(0, 1, 4, 3), (1, 2, 5, 4)])
uv = mesh.uv_layers.new()
for i, loop in enumerate(mesh.loops):
    x, _, z = mesh.vertices[loop.vertex_index].co
    uv.uv[i].vector = (x + (1 if udim or i < 4 else 0), .5 + .375*z)
obj = bpy.data.objects.new("Two panels", mesh)
bpy.context.collection.objects.link(obj)
bpy.context.view_layer.objects.active = obj
obj.select_set(True)
for i in range(2):
    if udim and i:
        mesh.materials.append(mesh.materials[0])
        mesh.polygons[i].material_index = i
        break
    mat = bpy.data.materials.new("Panel")
    mesh.materials.append(mat)
    mesh.polygons[i].material_index = i
    obj.active_material_index = i
    bpy.context.view_layer.update()
    if native:
        mat.node_tree.nodes.clear()
        stack = mat.native_paint
        stack.initialize(resolution=128)
        layer = stack.add('LAYER')
        layer.paint_rgb = True
        role = 'roughness' if mixed and i else 'color'
        channel = stack.add('CHANNEL', role=role, parent_uid=layer.uid)
        image = bpy.data.images.new("Native", 128, 128, alpha=True, tiled=udim)
        if role == 'roughness':
            image.colorspace_settings.name = 'Non-Color'
        image.generated_color = (0, 0, 0, 0)
        if udim:
            image.filepath_raw = "//Native.<UDIM>.png"
            with bpy.context.temp_override(edit_image=image):
                bpy.ops.image.tile_add(number=1002, count=1, width=128, height=128,
                                       fill=True, alpha=True, color=(0, 0, 0, 0))
            image.pixels[0] = 0
            image.update()
        stack.select(stack.add('TARGET', image=image, parent_uid=channel.uid).uid)
    else:
        mat.paint_stack.resolution = 128
        assert bpy.ops.material.paint_stack_setup() == {'FINISHED'}
        mat.paint_stack.active.color = (i, 1-i, 0)
ctx = bpy.context.copy()
set_view3d_context_override(ctx)
with bpy.context.temp_override(**ctx):
    bpy.ops.view3d.view_axis(type='FRONT')
    bpy.ops.view3d.view_selected()
bpy.ops.paint.texture_paint_toggle()
if not native:
    assert bpy.ops.material.paint_all_slots() == {"FINISHED"}
ctx = bpy.context.copy()
set_view3d_context_override(ctx)
brush = activate(ctx, 'Gouache')
brush.use_alpha = True
if mixed:
    brush.use_unified_color = False
    brush.color = (.2, .5, .8)
    bpy.context.tool_settings.image_paint.unified_paint_settings.color = brush.color
region = ctx['region']


def selection():
    return [(stack.active_uid, stack.entries[stack.active_uid].parent_uid,
             stack.entries[stack.active_uid].image.name,
             stack.entries[stack.entries[stack.active_uid].parent_uid].role)
            for stack in (mat.native_paint for mat in bpy.context.object.data.materials)]


def read():
    if udim:
        stack = bpy.context.object.active_material.native_paint
        return [pixels(tile) for tile in stack.entries[stack.active_uid].image.tiles]
    if native:
        return [pixels(mat.native_paint.entries[mat.native_paint.active_uid].image)
                for mat in bpy.context.object.data.materials]
    return [pixels(mat.paint_stack.active.coverage) for mat in bpy.context.object.data.materials]


targets = selection() if native else None
bpy.ops.ed.undo_push(message="Panels")
before = read()
events = samples(lambda x, y: (region.width*x, region.height*y), 'line', 96)
if native:
    # A damaged second target must not paint just the first panel. A tile that the material does
    # not have is skipped, without falling back to tile 1001.
    broken = stack.entries[stack.active_uid].image
    if udim:
        broken.tiles.remove(broken.tiles[1])
    else:
        broken.scale(64, 64)
    unchanged = read()
    if udim:
        paint(ctx, events)
        partial, = read()
        assert np.count_nonzero(partial != unchanged[0]) > 50
        assert [tile.number for tile in broken.tiles] == [1001]
        broken.tiles[0].pixels.foreach_set(unchanged[0])
        broken.update()
    else:
        try:
            with bpy.context.temp_override(**ctx):
                result = bpy.ops.paint.image_paint(stroke=events)
        except RuntimeError as error:
            assert 'native paint' in str(error).lower(), error
        else:
            assert result == {'CANCELLED'}, result
        for old, current in zip(unchanged, read(), strict=True):
            np.testing.assert_array_equal(old, current)
    if udim:
        with bpy.context.temp_override(edit_image=broken):
            bpy.ops.image.tile_add(number=1002, count=1, width=128, height=128,
                                   fill=True, alpha=True, color=(0, 0, 0, 0))
    else:
        broken.scale(128, 128)
    before = read()
    bpy.ops.ed.undo_push(message="Repaired")
    print("PASS", "missing UDIM tile skipped" if udim else "partial target refusal")
paint(ctx, events)
after = read()
if udim:
    # Every Gouache stroke has its own variation, so compare the total coverage.
    np.testing.assert_allclose(after[0][3::4].sum(), partial[3::4].sum(), rtol=.02)
if mixed:
    color, roughness = (values.reshape(-1, 4) for values in after)
    solid = color[color[:, 3] > .5]
    assert len(solid) and np.all(solid[:, 2] > solid[:, 0])
    solid = roughness[roughness[:, 3] > .5]
    assert len(solid)
    np.testing.assert_allclose(solid[:, :3], .2, atol=.005)
    assert selection() == targets
for orig, result in zip(before, after):
    assert np.count_nonzero(result[3::4] != orig[3::4]) > 50

# Ctrl uses the same Gouache brush to remove coverage from the active layers.
blend = brush.blend
with bpy.context.temp_override(**ctx):
    assert bpy.ops.paint.image_paint(stroke=events, mode='INVERT') == {'FINISHED'}
    assert bpy.context.tool_settings.image_paint.brush == brush and brush.blend == blend
erased = read()
for painted, result in zip(after, erased):
    assert np.count_nonzero(result[3::4] < painted[3::4]) > 50
    assert np.all(result[3::4] <= painted[3::4])
paint(ctx, events)
for orig, result in zip(erased, read()):
    assert np.count_nonzero(result[3::4] > orig[3::4]) > 50
if mixed:
    activate(ctx, 'Speckle')
bpy.ops.ed.undo()
np.testing.assert_array_equal(erased, read())
bpy.ops.ed.undo()
np.testing.assert_array_equal(after, read())
bpy.ops.ed.undo()
np.testing.assert_array_equal(before, read())
bpy.ops.ed.redo()
np.testing.assert_array_equal(after, read())

if native:
    import tempfile
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / "stroke.blend")
        assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
        assert bpy.ops.ed.undo() == {'FINISHED'}
        np.testing.assert_array_equal(before, read())
        assert selection() == targets
        assert bpy.ops.ed.redo() == {'FINISHED'}
        np.testing.assert_array_equal(after, read())
        assert selection() == targets
        assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
        np.testing.assert_array_equal(after, read())
        assert selection() == targets
        assert not bpy.ops.ed.undo.poll()
    print("PASS one projected gesture across native targets, undo after save and cold reopen")

if native and not mixed and not udim:
    def canvases():
        return [mat.native_paint.entries[mat.native_paint.active_uid].image
                for mat in bpy.context.object.data.materials]

    def project(erase=False):
        context = bpy.context.copy()
        set_view3d_context_override(context)
        with bpy.context.temp_override(**context):
            assert bpy.ops.paint.native_record(stroke=events, project=True, erase=erase,
                                               color=(.9, .1, .6)) == {'FINISHED'}

    def refuse(message):
        state = read()
        ids = selection()
        users = {i.session_uid: i.users for i in bpy.data.images}
        try:
            project(erase=True)
        except RuntimeError as err:
            assert message in str(err), err
        else:
            raise AssertionError("Partial gesture accepted")
        np.testing.assert_array_equal(read(), state)
        assert ids == selection()
        assert users == {i.session_uid: i.users for i in bpy.data.images}

    if bpy.context.object.mode != 'TEXTURE_PAINT':
        bpy.ops.paint.texture_paint_toggle()
    ctx = bpy.context.copy()
    set_view3d_context_override(ctx)
    with bpy.context.temp_override(**ctx):
        bpy.ops.view3d.view_axis(type='FRONT')
        bpy.ops.view3d.view_selected()
        ctx['area'].spaces.active.region_3d.update()
        assert bpy.ops.brush.asset_activate(
            asset_library_type='ESSENTIALS',
            relative_asset_identifier='brushes/essentials_brushes-mesh_texture.blend/Brush/Paint Hard'
        ) == {'FINISHED'}
    region = ctx['region']
    events = samples(lambda x, y: (region.width*x, region.height*y), 'line', 96)
    bpy.context.object.active_material_index = 0
    assert bpy.ops.paint.native_record(action='ARM') == {'FINISHED'}
    refuse('Enable recording')
    bpy.context.object.active_material_index = 1
    assert bpy.ops.paint.native_record(action='ARM') == {'FINISHED'}
    before = read()
    targets = selection()
    bpy.ops.ed.undo_push(message="Recorded panels")
    project()
    after = read()
    assert all(np.any(a != b) for a, b in zip(after, before, strict=True))
    assert all(i['_gu_native_dabs']['count'] == 1 for i in canvases())
    changed = selection()
    assert [s[0] for s in changed] == [s[0] for s in targets]
    bpy.ops.ed.undo_push(message="Across both materials")
    assert bpy.ops.ed.undo() == {'FINISHED'}
    assert selection() == targets
    np.testing.assert_array_equal(read(), before)
    assert all('_gu_native_dabs' not in i for i in canvases())
    assert bpy.ops.ed.redo() == {'FINISHED'}
    assert selection() == changed
    np.testing.assert_array_equal(read(), after)
    for image in canvases():
        image['_gu_native_dabs']['version'] = 999
        refuse('Unknown recorded stroke format')
        image['_gu_native_dabs']['version'] = 1
    project(erase=True)
    erased = read()
    assert all(np.any(a[3::4] < b[3::4]) for a, b in zip(erased, after, strict=True))
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / "recorded.blend")
        assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
        assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
        np.testing.assert_array_equal(erased, read())
        for slot in range(2):
            bpy.context.object.active_material_index = slot
            assert bpy.ops.paint.native_record(action='TOGGLE', index=1) == {'FINISHED'}
        np.testing.assert_array_equal(after, read())
    print("PASS multi-material recording rollback, users, full undo, redo, cold erase and replay")
