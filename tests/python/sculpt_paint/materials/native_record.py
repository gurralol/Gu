# SPDX-License-Identifier: GPL-2.0-or-later
"""Native editable UV records, explicit checkpoints, foreign edits and replay."""
from pathlib import Path
import sys
import tempfile

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from steel_test import view


def data():
    return bpy.context.object.active_material.native_paint


def active():
    return data().entries[data().active_uid].image


def pixels():
    return np.array([tile.pixels[:] for tile in active().tiles])


def record(**kwargs):
    if 'stroke' in kwargs:
        kwargs['stroke'] = [dict(name="Dab", mouse_event=sample['mouse'], is_start=i == 0,
                                 location=(0, 0, 0), x_tilt=0, y_tilt=0, time=0, **sample)
                            for i, sample in enumerate(kwargs['stroke'])]
    assert bpy.ops.paint.native_record(**kwargs) == {'FINISHED'}
    assert data().is_valid and active().packed_file


def rejected(**kwargs):
    before = pixels()
    images = len(bpy.data.images)
    uid = active().session_uid
    try:
        record(**kwargs)
    except RuntimeError as err:
        print("Expected rejection", err)
    else:
        raise AssertionError("Invalid history accepted")
    assert len(bpy.data.images) == images and active().session_uid == uid
    np.testing.assert_array_equal(before, pixels())


mat = bpy.context.object.active_material
mat.node_tree.nodes.clear()
assert bpy.ops.paint.native_layer(action='START', resolution=64) == {'FINISHED'}
item = data().entries[data().active_uid]
owner = data().entries[item.parent_uid].parent_uid
target_uid = item.uid
first = [dict(mouse=(.25, .25), size=8, pressure=.7), dict(mouse=(.3, .25), size=6, pressure=.8)]
second = [dict(mouse=(.27, .29), size=7, pressure=.7)]
rejected(stroke=[])
rejected(stroke=[dict(mouse=(.4, .4), size=0, pressure=1)])
rejected(action='TOGGLE')
active().pixels[3] = 1
active().update()
original = pixels()
bpy.ops.ed.undo_push(message="Before")
record(color=(.1, .6, .9), stroke=first, strength=.85)
painted = pixels()
assert np.count_nonzero(painted != original) > 40 and painted[0, 3] == 1
assert data().active_uid == target_uid
first[0].update(mouse=(.93, .93), size=3, pressure=.01)
bpy.ops.ed.undo_push(message="Recorded")
record(erase=True, stroke=second)
erased = pixels()
assert np.any(erased[0, 3::4] < painted[0, 3::4])
bpy.ops.ed.undo_push(message="Erase")
assert bpy.ops.ed.undo() == {'FINISHED'}
np.testing.assert_array_equal(pixels(), painted)
assert active()['_gu_native_dabs']['count'] == 1
assert bpy.ops.ed.redo() == {'FINISHED'}
np.testing.assert_array_equal(pixels(), erased)
assert active()['_gu_native_dabs']['count'] == 2
count = len(bpy.data.images)
record(action='TOGGLE', index=1)
np.testing.assert_array_equal(pixels(), painted)
record(action='TOGGLE', index=0)
np.testing.assert_array_equal(pixels(), original)
record(action='TOGGLE', index=0)
record(action='TOGGLE', index=1)
np.testing.assert_array_equal(pixels(), erased)
record(action='EDIT', index=0, strength=.24, scale=.8)
edited = pixels()
assert len(bpy.data.images) <= count
assert np.any(edited != erased)
with tempfile.TemporaryDirectory() as folder:
    path = str(Path(folder) / "records.blend")
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
    assert data().active_uid == target_uid
    np.testing.assert_array_equal(pixels(), edited)
    record(action='EDIT', index=0, strength=.85, scale=1)
    np.testing.assert_array_equal(pixels(), erased)
    active().pixels[7] = .25
    active().update()
    rejected(action='TOGGLE', index=1)
    assert bpy.ops.paint.native_layer(action='MASK', uid=owner) == {'FINISHED'}
    white = pixels()
    record(erase=True, stroke=second)
    assert np.any(pixels() != white)
    record(action='TOGGLE')
    np.testing.assert_array_equal(pixels(), white)
print("PASS immutable recorded dabs, erase, toggles, strength, undo, redo, reload and refusal")

# One gesture spans the seam. Both UDIMs must replay or neither may change.
mat = bpy.context.object.active_material = bpy.data.materials.new("Recorded UDIM")
stack = data()
stack.initialize(resolution=64)
layer = stack.add('LAYER')
layer.paint_rgb = True
channel = stack.add('CHANNEL', role='color', parent_uid=layer.uid)
image = bpy.data.images.new("Dabs", 64, 64, alpha=True, tiled=True)
image.filepath_raw = "//Dabs.<UDIM>.png"
with bpy.context.temp_override(edit_image=image):
    bpy.ops.image.tile_add(number=1002, count=1, width=64, height=64, fill=True, alpha=True,
                           color=(0, 0, 0, 0))
image.pixels[0] = 0
image.update()
image.pack()
stack.select(stack.add('TARGET', image=image, parent_uid=channel.uid).uid)
before = pixels()
record(color=(1, 0, 0), stroke=[dict(mouse=(1, .5), size=10, pressure=1)])
after = pixels()
assert all(np.any(a != b) for a, b in zip(before, after))
record(action='TOGGLE')
np.testing.assert_array_equal(pixels(), before)
record(action='TOGGLE')
np.testing.assert_array_equal(pixels(), after)
# Resolve a textured dab once across both tiles. A horizontal border in
# the tip should cut each half of the stroke by the same amount.
record(action='TOGGLE')
bpy.context.preferences.experimental.use_3d_texture_paint = False
bpy.ops.paint.texture_paint_toggle()
with bpy.context.temp_override(**view()):
    assert bpy.ops.brush.asset_activate(
        asset_library_type='ESSENTIALS',
        relative_asset_identifier='brushes/essentials_brushes-mesh_texture.blend/Brush/Paint Hard'
    ) == {'FINISHED'}
    from bl_operators.material_shelf_io import equip_image
    pattern = bpy.data.images.new("Border", width=64, height=64)
    values = np.ones((64, 64, 4), dtype=np.float32)
    values[:32, :, :3] = 0
    pattern.pixels.foreach_set(values.ravel())
    pattern.update()
    equip_image(bpy.context, pattern, dict(kind='stamp', title="Border"))
    rejected(mask_tip=True, stroke=[dict(mouse=(2.5, 2.5), size=8, pressure=1)])
    record(mask_tip=True, stroke=[dict(mouse=(1, .5), size=10, pressure=1)])
    masked = pixels()
    # The first generated tile starts opaque, the second is transparent.
    for index, component in enumerate((0, 3)):
        original = before[index, component::4]
        partial = np.abs(masked[index, component::4] - original).sum()
        full = np.abs(after[index, component::4] - original).sum()
        assert .4 < partial / full < .6, (index, partial, full)
    bpy.context.tool_settings.image_paint.brush.mask_texture = None
    record(action='TOGGLE', index=1)
    np.testing.assert_array_equal(pixels(), before)
    record(action='TOGGLE', index=1)
    np.testing.assert_array_equal(pixels(), masked)
    brush = bpy.context.tool_settings.image_paint.brush
    tip = bpy.data.textures.new("Red and green", type='IMAGE')
    values[:, :, :3] = 0
    values[:, :32, 0] = 1
    values[:, 32:, 1] = 1
    values[..., 3] = .5
    pattern.pixels.foreach_set(values.ravel())
    pattern.update()
    tip.image = pattern
    brush.texture = tip
    brush.texture_slot.map_mode = 'RANDOM'
    dabs = [dict(mouse=(1, .5), size=10, pressure=1)]
    rejected(mask_tip=True, stroke=dabs)
    brush.texture_slot.map_mode = 'VIEW_PLANE'
    record(action='TOGGLE', index=1)
    record(mask_tip=True, stroke=dabs, color=(1, .8, 1))
    colored = pixels()
    assert active()['_gu_native_dabs']['version'] == 2
    assert np.any(colored[0, 0::4] > .1) and np.any(colored[1, 1::4] > .1)
    assert .4 < colored[1, 3::4].max() < .6, colored[1, 3::4].max()
    brush.texture = None
    bpy.data.textures.remove(tip)
    bpy.data.images.remove(pattern)
    record(action='TOGGLE', index=2)
    np.testing.assert_array_equal(pixels(), before)
    record(action='TOGGLE', index=2)
    np.testing.assert_array_equal(pixels(), colored)
    print("PASS colored UDIM stamp, fractional alpha and independent replay")
bpy.ops.paint.texture_paint_toggle()
print("PASS textured stroke across the UDIM seam and empty stamp refusal")
active().tiles[1].pixels[7] = .42
active().update()
rejected(action='TOGGLE')
print("PASS all-or-nothing recorded dabs across UDIMs")

# Screen-space dabs resolve against visible selected faces once, independent of
# later selection, transforms, brush changes and the availability of a viewport.
bpy.ops.wm.read_factory_settings()
bpy.context.preferences.experimental.use_3d_texture_paint = False
assert bpy.ops.paint.native_layer(action='START', resolution=256) == {'FINISHED'}
mesh = bpy.context.object.data
mesh.use_paint_mask = True
with bpy.context.temp_override(**view()):
    bpy.ops.view3d.view_axis(type='FRONT')
    bpy.ops.view3d.view_selected()
bpy.ops.paint.texture_paint_toggle()
data().select(data().active_uid)
ctx = view()
with bpy.context.temp_override(**ctx):
    assert bpy.ops.brush.asset_activate(
        asset_library_type='ESSENTIALS',
        relative_asset_identifier='brushes/essentials_brushes-mesh_texture.blend/Brush/Paint Hard'
    ) == {'FINISHED'}
region = ctx['region']
point = dict(mouse=(region.width / 2, region.height / 2), size=100, pressure=.7)
before = pixels()
with bpy.context.temp_override(**ctx):
    ctx["area"].spaces.active.region_3d.update()
    for face in mesh.polygons:
        face.select = False
    mesh.update()
    bpy.context.view_layer.update()
    rejected(stroke=[point], project=True)
    for face in mesh.polygons:
        face.select = face.normal.y < -.9
    mesh.update()
    bpy.context.view_layer.update()
    record(stroke=[point], project=True, color=(.2, .5, .8))
    after = pixels()
    assert np.count_nonzero(after != before) > 40
    record(action='TOGGLE')
    np.testing.assert_array_equal(pixels(), before)
    pattern = bpy.data.images.new("Half Mask", width=64, height=64)
    values = np.ones((64, 64, 4), dtype=np.float32)
    values[:, :32, :3] = 0
    pattern.pixels.foreach_set(values.ravel())
    pattern.update()
    from bl_operators.material_shelf_io import equip_image
    equip_image(bpy.context, pattern, dict(kind='stamp', title="Half Stamp"))
    brush = bpy.context.tool_settings.image_paint.brush
    tip = brush.mask_texture
    assert tip.image == pattern
    tip.image = None
    rejected(stroke=[point], project=True)
    tip.image = pattern
    brush.mask_texture_slot.mask_map_mode = 'RANDOM'
    rejected(stroke=[point], project=True)
    brush.mask_texture_slot.mask_map_mode = 'VIEW_PLANE'
    record(stroke=[point], project=True, color=(.2, .5, .8))
    stamped = pixels()
    coverage = stamped[:, 3::4].sum() / after[:, 3::4].sum()
    assert .35 < coverage < .65, coverage
    assert np.all(stamped[:, 3::4] <= after[:, 3::4])
    brush.mask_texture = None
    bpy.data.textures.remove(tip)
    bpy.data.images.remove(pattern)
    record(action='TOGGLE', index=1)
    np.testing.assert_array_equal(pixels(), before)
    record(action='TOGGLE', index=1)
    np.testing.assert_array_equal(pixels(), stamped)
    print("PASS projected image mask, invalid mapping and missing tip refusal, independent replay")
mesh.use_paint_mask = False
bpy.ops.paint.texture_paint_toggle()
bpy.context.object.rotation_euler.y = .3
with tempfile.TemporaryDirectory() as folder:
    path = str(Path(folder) / "projection.blend")
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
    np.testing.assert_array_equal(pixels(), stamped)
    record(action='TOGGLE', index=1)
    record(action='TOGGLE', index=0)
    np.testing.assert_array_equal(pixels(), after)
    rejected(action='EDIT', scale=2)
    record(action='EDIT', strength=.1)
    assert pixels()[:, 3::4].sum() < after[:, 3::4].sum()
    record(action='EDIT', strength=1)
    np.testing.assert_array_equal(pixels(), after)
    record(action='TOGGLE')
    np.testing.assert_array_equal(pixels(), before)
print("PASS projected face selection, strength, fixed radius, toggle and independent cold replay")

# Clone snapshots store sampled colors with the resolved coverage, including
# self-overlap. Removing the source must not break later history edits.
bpy.ops.wm.read_factory_settings()
bpy.context.preferences.experimental.use_3d_texture_paint = False
assert bpy.ops.paint.native_layer(action='START', resolution=64) == {'FINISHED'}
bpy.ops.paint.texture_paint_toggle()
with bpy.context.temp_override(**view()):
    assert bpy.ops.brush.asset_activate(
        asset_library_type='ESSENTIALS',
        relative_asset_identifier='brushes/essentials_brushes-mesh_texture.blend/Brush/Clone'
    ) == {'FINISHED'}
settings = bpy.context.tool_settings.image_paint
dabs = [dict(mouse=(.5, .5), size=12, pressure=1)]
record(stroke=[dict(mouse=(.05, .05), size=2, pressure=1)])
original = pixels()
rejected(clone=True, stroke=dabs)
source = bpy.data.images.new("Clone stripes", width=64, height=64, alpha=True)
pattern = np.ones((64, 64, 4), dtype=np.float32)
pattern[..., :3] = 0
pattern[:, 0::2, 0] = 1
pattern[:, 1::2, 1] = 1
pattern[:32, :, 3] = .5
source.pixels.foreach_set(pattern.ravel())
source.update()
settings.clone_image = source
settings.clone_offset = (1/64, 0)
rejected(clone=True, erase=True, stroke=dabs)
rejected(clone=True, project=True, stroke=dabs)
record(clone=True, stroke=dabs)
assert active()['_gu_native_dabs']['version'] == 2
cloned = pixels()
grid = cloned.reshape(64, 64, 4)
np.testing.assert_allclose(grid[28:36, 28:36], pattern[28:36, 27:35], atol=1/255)
settings.clone_image = active()
record(clone=True, stroke=[dict(mouse=(.5, .55), size=5, pressure=1)])
overlap = pixels()
np.testing.assert_array_equal(overlap.reshape(64, 64, 4)[34:37, 30:35], grid[34:37, 29:34])
settings.clone_image = None
bpy.data.images.remove(source)
bpy.ops.paint.texture_paint_toggle()
with tempfile.TemporaryDirectory() as folder:
    path = str(Path(folder) / "clone.blend")
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
    np.testing.assert_array_equal(pixels(), overlap)
    record(action='TOGGLE', index=2)
    np.testing.assert_array_equal(pixels(), cloned)
    record(action='TOGGLE', index=1)
    np.testing.assert_array_equal(pixels(), original)
    record(action='TOGGLE', index=1)
    record(action='EDIT', index=1, strength=.25)
    assert pixels()[:, 3::4].sum() < cloned[:, 3::4].sum()
    record(action='EDIT', index=1, strength=1)
    np.testing.assert_array_equal(pixels(), cloned)
    rejected(action='EDIT', index=1, scale=2)
print("PASS clone offset, alpha, overlap, independent replay and mixed history reload")


def regions():
    bpy.ops.wm.read_factory_settings(use_empty=False)
    obj = bpy.context.object
    mesh = bpy.data.meshes.new("Strip")
    mesh.from_pydata([(x, y, 0) for y in range(2) for x in range(5)], [],
                     [(x, x+1, x+6, x+5) for x in range(4)])
    obj.data = mesh
    uv = mesh.uv_layers.new()
    for i, face in enumerate(mesh.polygons):
        # Split the last two polygons from the first two in UV space.
        for j in face.loop_indices:
            x, y, _ = mesh.vertices[mesh.loops[j].vertex_index].co
            uv.uv[j].vector = (x*.1875 + (.25 if i >= 2 else 0), y)
    for i in range(2):
        mesh.materials.append(bpy.data.materials.new(f"Strip {i}"))
        obj.active_material_index = i
        assert bpy.ops.paint.native_layer(action='START', resolution=32) == {'FINISHED'}
    mesh.polygons[3].material_index = 1
    obj.active_material_index = 0
    bpy.context.view_layer.update()
    record(region_face=0, region_mode='FACE', color=(1, 0, 0))
    assert np.count_nonzero(pixels()[:, 3::4]) == 6*32
    record(region_face=0, region_mode='ISLAND')
    assert np.count_nonzero(pixels()[:, 3::4]) == 12*32
    record(region_face=0, region_mode='MATERIAL')
    assert np.count_nonzero(pixels()[:, 3::4]) == 18*32
    record(region_face=2, region_mode='FACE', region_replace=True, strength=.5)
    assert .49 < pixels()[:, 3::4].max() < .51
    assert np.count_nonzero(pixels()[:, 3::4]) == 6*32
    mesh.polygons[1].hide = True
    bpy.context.view_layer.update()
    rejected(region_face=1)
    record(region_face=0, region_mode='ELEMENT', region_replace=True)
    assert np.count_nonzero(pixels()[:, 3::4]) == 6*32
    mesh.polygons[1].hide = False
    bpy.context.view_layer.update()
    second = mesh.materials[1].native_paint
    second.entries[second.active_uid].locked = True
    rejected(region_face=0, region_mode='ELEMENT', region_sets=True)
    second.entries[second.active_uid].locked = False
    first = pixels()
    bpy.ops.ed.undo_push(message="Before sets")
    record(region_face=0, region_mode='ELEMENT', region_sets=True)
    assert np.count_nonzero(pixels()[:, 3::4]) == 18*32
    bpy.ops.ed.undo_push(message="Both sets")

    def second_count():
        other = bpy.context.object.data.materials[1].native_paint
        return np.count_nonzero(other.entries[other.active_uid].image.pixels[3::4])

    assert second_count() == 6*32
    assert bpy.ops.ed.undo() == {'FINISHED'}
    np.testing.assert_array_equal(pixels(), first)
    assert second_count() == 0
    assert bpy.ops.ed.redo() == {'FINISHED'}
    assert second_count() == 6*32
    record(region_face=0, region_mode='ELEMENT', region_sets=True, erase=True)
    assert not np.any(pixels()[:, 3::4]) and not second_count()
    print("PASS polygon, material, UV split, hidden boundary, replacement, locked set and joint undo")


regions()


def id_map(index, role, number):
    stack = bpy.context.object.data.materials[index].native_paint
    uid = stack.active_uid
    layer = stack.entries[stack.entries[uid].parent_uid].parent_uid
    image = bpy.data.images.new(role, width=32, height=32, alpha=True, float_buffer=True, is_data=True)
    image.alpha_mode = 'CHANNEL_PACKED'
    values = np.zeros((32, 32, 4), dtype=np.float32)
    values[1:, :, 3] = 1
    values[:16, :, 0] = number
    image.pixels[:] = values.ravel()
    image.pack()
    effect = stack.add('EFFECT', parent_uid=layer, role='MASK.MAP')
    target = stack.add('TARGET', image=image, parent_uid=effect.uid, role=role)
    target.locked = True
    stack.select(uid)
    return image


pick = dict(region_face=0, region_mode='ID', region_sets=True, region_uv=(.05, .2))
rejected(**pick)
source = id_map(0, 'MATERIAL_ID', 42)
rejected(**pick)
id_map(1, 'MATERIAL_ID', 42)
rejected(**dict(pick, region_uv=(.05, .01)))
rejected(**dict(pick, region_uv=(1.05, .2)))
record(**pick)
assert np.count_nonzero(pixels()[:, 3::4]) == 18 * 15
other = bpy.context.object.data.materials[1].native_paint
assert np.count_nonzero(other.entries[other.active_uid].image.pixels[3::4]) == 6 * 15
before = pixels()
source.pixels[:] = np.zeros(32 * 32 * 4, dtype=np.float32)
record(action='VERIFY', material=bpy.context.object.active_material.name, uid=data().active_uid)
np.testing.assert_array_equal(pixels(), before)
id_map(0, 'OBJECT_ID', 7)
id_map(1, 'OBJECT_ID', 8)
record(**pick, region_id_role='OBJECT_ID', region_replace=True)
assert np.count_nonzero(pixels()[:, 3::4]) == 18 * 15
assert not any(other.entries[other.active_uid].image.pixels[3::4])
id_map(0, 'OBJECT_ID', 12)
rejected(**pick, region_id_role='OBJECT_ID')
print("PASS baked ID matching, invalid coverage, missing and ambiguous maps, clear-only set, replay")

# Region runs must not downgrade the history when followed by a sampled-color record.
record(stroke=first)
record(region_face=0)
bpy.ops.paint.texture_paint_toggle()
with bpy.context.temp_override(**view()):
    assert bpy.ops.brush.asset_activate(
        asset_library_type='ESSENTIALS',
        relative_asset_identifier='brushes/essentials_brushes-mesh_texture.blend/Brush/Clone'
    ) == {'FINISHED'}
settings = bpy.context.tool_settings.image_paint
settings.clone_image = active()
record(clone=True, stroke=[dict(mouse=(.05, .2), size=3, pressure=1)])
history = active()['_gu_native_dabs']
assert history['version'] == 3
runs = history[str(history['count'] - 2)]
assert runs[6] == -2
runs[10] = 33
rejected(action='TOGGLE', index=0)
runs[10] = 6
runs[12] = runs[8]
rejected(action='TOGGLE', index=0)

bpy.ops.wm.read_factory_settings()
obj = bpy.context.object
bpy.ops.mesh.primitive_plane_add()
bpy.context.object.data.materials.append(obj.active_material)
assert bpy.ops.paint.native_layer(action='START', resolution=2048) == {'FINISHED'}
record(region_face=0, region_replace=True, strength=.5)
history = active()['_gu_native_dabs']
assert history['count'] == 2 and len(history['1']) == 7 + 4*2048
buffer = np.empty(2048 * 2048 * 4, dtype=np.float32)
active().pixels.foreach_get(buffer)
assert np.allclose(buffer[3::4], .5, atol=1/255)
with tempfile.TemporaryDirectory() as directory:
    path = str(Path(directory) / "region.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    record(action='TOGGLE', index=1)
    active().pixels.foreach_get(buffer)
    assert not np.any(buffer[3::4])
    record(action='TOGGLE', index=1)
    active().pixels.foreach_get(buffer)
    assert np.allclose(buffer[3::4], .5, atol=1/255)
print("PASS full 2K two-record Replace, compact history, reload, malformed runs and clone coexistence")
