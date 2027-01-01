# SPDX-License-Identifier: GPL-2.0-or-later
"""Native graph refresh never replaces the artist's veil or stroke history."""
from pathlib import Path
import sys
import tempfile

import bpy
import numpy as np
from bl_operators import material_designer as md, material_graph_paint as gp

sys.path.insert(0, str(Path(__file__).parent))
from native_eval import evaluate


def stack():
    return bpy.context.object.active_material.native_paint


def instance():
    return gp.native_instance(stack(), gp.native_layer(stack()))


def coverage():
    return stack().entries[stack().active_uid].image


ctx = bpy.context
ctx.object.active_material.node_tree.nodes.clear()
assert bpy.ops.paint.native_layer(action='START', resolution=64) == {'FINISHED'}
tree = md.new("Bronze")
base = md.add(tree, "COLOR", R=.8, G=.5, B=.25, A=.75)
key = md.expose(base, 'G', name="Glaze", minimum=0., maximum=1.).uid
md.output(tree, base, 0, 'color')
md.output(tree, md.add(tree, 'FRACTAL', Seed=713), 0, 'roughness')
md.output(tree, md.add(tree, 'CONSTANT', Value=-.3), 0, 'height')
layer = md.apply(ctx, tree)
assert layer.role == 'DESIGNER' and instance()['graph_source'] == tree
np.testing.assert_allclose(evaluate('color')[0, 0], (.6, .375, .1875, .75))
np.testing.assert_allclose(evaluate('height')[0, 0], (-.3, -.3, -.3, 1))
assert not evaluate('metallic').any()
dab = dict(name="Dab", mouse=(.5, .5), mouse_event=(.5, .5), size=9, pressure=1, is_start=True,
           location=(0, 0, 0), x_tilt=0, y_tilt=0, time=0)
assert bpy.ops.paint.native_record(erase=True, stroke=[dab]) == {'FINISHED'}
original = evaluate('color')
assert not original[32, 32, 3]
uid = stack().active_uid
assert bpy.ops.paint.native_layer(action='MASK', uid=layer.uid) == {'FINISHED'}
mask = coverage()
mask.pixels[3] = 0
mask.update()
stack().select(uid)
original = evaluate('color')
instance()[key] = .125
bpy.ops.ed.undo_push(message="Before regenerate")
assert bpy.ops.material.refresh_graph() == {'FINISHED'}
bpy.ops.ed.undo_push(message="After regenerate")
updated = evaluate('color')
assert not updated[0, 0, 3] and not updated[32, 32, 3]
np.testing.assert_allclose(updated[1, 1], (.6, .09375, .1875, .75))
assert bpy.ops.ed.undo() == {'FINISHED'}
np.testing.assert_array_equal(evaluate('color'), original)
assert bpy.ops.ed.redo() == {'FINISHED'}
np.testing.assert_array_equal(evaluate('color'), updated)
with tempfile.TemporaryDirectory() as folder:
    path = str(Path(folder) / 'designer.blend')
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    np.testing.assert_array_equal(evaluate('color'), updated)
    assert instance()[key] == .125 and stack().active_uid == uid
    assert coverage()['_gu_native_dabs']['count'] == 1
    assert bpy.ops.paint.native_record(action='TOGGLE') == {'FINISHED'}
    assert evaluate('color')[32, 32, 3] > .7
    assert bpy.ops.paint.native_record(action='TOGGLE') == {'FINISHED'}
    instance()[key] = .25
    assert bpy.ops.material.refresh_graph() == {'FINISHED'}
    initial_count = len(bpy.data.images)
    for value in (.4, .25, .6, .25):
        instance()[key] = value
        assert bpy.ops.material.refresh_graph() == {'FINISHED'}
        assert len(bpy.data.images) == initial_count
    before = evaluate('color')
    assert before[1, 1, 1] > updated[1, 1, 1]
    gp.native_layer(stack()).locked = True
    images = set(bpy.data.images)
    try:
        gp.regenerate_native(ctx, stack())
    except RuntimeError as error:
        assert 'unlocked Designer layer' in str(error)
    else:
        raise AssertionError('Locked graph replaced')
    assert set(bpy.data.images) == images
    np.testing.assert_array_equal(evaluate('color'), before)
    gp.native_layer(stack()).locked = False
    md.apply(ctx, instance()['graph_source'], kind='fill', channel='height')
    np.testing.assert_array_equal(evaluate('color'), before)
print("PASS native graph apply, veil, mask, controls, undo, redo, reload, history, locked rollback and fill")

# Tile layouts come from the native material, including sparse UDIMs.
tree = instance()['graph_source']
ctx.object.active_material = bpy.data.materials.new("Sparse")
stack().initialize(resolution=64)
layer = stack().add('LAYER')
channel = stack().add('CHANNEL', role='color', parent_uid=layer.uid)
layout = bpy.data.images.new("Layout", 64, 64, alpha=True, tiled=True)
layout.filepath_raw = "//Layout.<UDIM>.png"
with ctx.temp_override(edit_image=layout):
    bpy.ops.image.tile_add(number=1003, count=1, width=64, height=64, fill=True, alpha=True)
layout.pixels[0] = 0
layout.update()
layout.pack()
first, second = layout.tiles
old_first, old_second = first.pixel_revision, second.pixel_revision
assert old_first >= 0 and old_second >= 0
for value in (.2, .4):
    second.pixels[0] = value
    assert second.pixel_revision != old_second and first.pixel_revision == old_first
    old_second = second.pixel_revision
layout.pack()
stack().select(stack().add('TARGET', image=layout, parent_uid=channel.uid).uid)
layer.hidden = True
md.apply(ctx, tree)
assert [part.number for part in instance().tiles] == [1001, 1003]
instance()[key] = .25
held = instance()
held.use_fake_user = True
assert bpy.ops.material.refresh_graph() == {'FINISHED'}
assert held != instance() and held.use_fake_user
for number in (1001, 1003):
    np.testing.assert_allclose(evaluate('color', tile=number)[0, 0], (.6, .1875, .1875, .75))
print("PASS sparse Designer tiles, refresh and retained user copy")

# A mask is a separate graph instance on the selected layer.
mask_tree = md.new("Fade")
node = md.add(mask_tree, 'CONSTANT', Value=.6)
mask_key = md.expose(node, 'Value', name="Mix", minimum=0, maximum=1).uid
md.output(mask_tree, node, 0, 'mask')
layer = md.apply(ctx, mask_tree, kind='mask')
effect = next(e for e in stack().entries if e.role == 'MASK.GRAPH')
color_before = np.array((.6, .1875, .1875, .75))
uid = stack().active_uid
for tile in (1001, 1003):
    np.testing.assert_allclose(evaluate('color', tile=tile)[0, 0], color_before*.6, atol=1e-6)
graph_mask = gp.native_instance(stack(), layer, effect.uid)
graph_mask[mask_key] = .25
assert bpy.ops.material.refresh_graph(effect=effect.uid) == {'FINISHED'}
assert stack().active_uid == uid and instance()[key] == .25
effect.opacity = .5
for tile in (1001, 1003):
    np.testing.assert_allclose(evaluate('color', tile=tile)[0, 0], color_before*.625, atol=1e-6)
node.controls.clear()
try:
    gp.regenerate_native(ctx, stack(), effect.uid)
except ValueError as error:
    assert 'missing graph controls' in str(error)
else:
    raise AssertionError("Removed mask override lost")
with tempfile.TemporaryDirectory() as folder:
    path = str(Path(folder) / 'masked.blend')
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    for tile in (1001, 1003):
        np.testing.assert_allclose(evaluate('color', tile=tile)[0, 0], color_before*.625, atol=1e-6)
print("PASS native sparse graph mask, edits, independent strength, missing control refusal and reload")

# Regeneration must stop at the filter. Upper layers and its own earlier output
# cannot be fed back into a new revision.
bpy.ops.wm.read_factory_settings()
ctx = bpy.context
ctx.object.active_material.node_tree.nodes.clear()
assert bpy.ops.paint.native_layer(action='START', resolution=64) == {'FINISHED'}
tree = md.new("Filter")
value = md.add(tree, 'SOURCE')
adjust = md.add(tree, 'COLOR_ADJUST', Exposure=1)
md.link(tree, value, 0, adjust, 0)
md.output(tree, adjust, 0, 'color')
before = set(bpy.data.images)
try:
    md.apply(ctx, tree, kind='filter')
except RuntimeError as err:
    assert 'visible base color' in str(err)
else:
    raise AssertionError("Filtered an empty stack")
assert set(bpy.data.images) == before
assert bpy.ops.paint.native_layer(action='FILL', color=(.2, .4, .6, 1)) == {'FINISHED'}
base = gp.native_layer(stack())
base.opacity = .5
layer = md.apply(ctx, tree, kind='filter')
uid = stack().active_uid
first = evaluate('color')
np.testing.assert_allclose(first[0, 0], (.25, .5, .75, .75), atol=1e-6)
gp.regenerate_native(ctx, stack())
np.testing.assert_array_equal(evaluate('color'), first)
assert bpy.ops.paint.native_layer(action='FILL', color=(1, 0, 0, 1)) == {'FINISHED'}
top = gp.native_layer(stack())
stack().select(uid)
base.opacity = .25
gp.regenerate_native(ctx, stack())
np.testing.assert_array_equal(evaluate('color')[0, 0], (1, 0, 0, 1))
top.hidden = True
np.testing.assert_allclose(evaluate('color')[0, 0], (.1375, .275, .4125, .4375), atol=1e-6)
before = set(bpy.data.images)
base.hidden = True
try:
    gp.regenerate_native(ctx, stack())
except RuntimeError as err:
    assert 'visible base color' in str(err)
else:
    raise AssertionError("Allowed feedback from prior filter revision")
assert set(bpy.data.images) == before
base.hidden = False
np.testing.assert_allclose(evaluate('color')[0, 0], (.1375, .275, .4125, .4375), atol=1e-6)
print("PASS native filter straight input, lower edit, upper isolation, feedback and empty rollback")

# All optional roles use the same staged replacement as the four base channels.
from bl_operators import material_channels
bpy.ops.wm.read_factory_settings()
ctx.object.active_material.node_tree.nodes.clear()
assert bpy.ops.paint.native_layer(action='START', resolution=64) == {'FINISHED'}
tree = md.new("Extended")
tint = md.add(tree, "COLOR", R=.5, G=.5, B=1.)
scalar = md.add(tree, "CONSTANT", Value=.4)
key = md.expose(scalar, 'Value', name="Gloss", minimum=0., maximum=1.).uid
md.output(tree, tint, 0, 'color')
for role, desc in material_channels.BUILTIN.items():
    sink = md.output(tree, tint if desc.components == 3 else scalar, 0, role)
layer = md.apply(ctx, tree)
instance()[key] = .7
assert bpy.ops.material.refresh_graph() == {'FINISHED'}
for role in ('ao', 'opacity', 'coat'):
    np.testing.assert_allclose(evaluate(role)[0, 0, 0], .7)
for role in ('emission', 'tangent_normal', 'sheen_tint'):
    np.testing.assert_allclose(evaluate(role)[0, 0, :3], (.5, .5, 1))
tree.nodes.remove(sink)
instance()[key] = .3
before = set(bpy.data.images)
try:
    gp.regenerate_native(ctx, stack())
except RuntimeError as err:
    assert "original Designer outputs" in str(err)
else:
    raise AssertionError("Replaced a graph after an output was removed")
assert set(bpy.data.images) == before
np.testing.assert_allclose(evaluate('coat')[0, 0, 0], .7)
print("PASS optional graph fields, control refresh and removed output refusal")

# A packed sculpt-layer mask survives without the originating sculpt object.
from bl_operators import paint_maps
bpy.ops.wm.read_factory_settings()
ctx.object.active_material.node_tree.nodes.clear()
assert bpy.ops.paint.native_layer(action='START', resolution=64) == {'FINISHED'}
assert bpy.ops.paint.native_layer(action='FILL', color=(1., .5, .2, 1)) == {'FINISHED'}
tree = md.new("Sculpt paint")
md.output(tree, md.add(tree, "MESH_MAP", Role='SCULPT_MASK'), 'Value', 'mask')
group = stack().add('GROUP', role='GRAPH_MAPS')
data = np.full((64, 64, 4), .25, dtype=np.float32)
data[:, 32:, 0] = .6
field = paint_maps.packed_map("Baked mask", data, channel_packed=True)
binding = stack().add('TARGET', role='SCULPT_MASK', parent_uid=group.uid, image=field)
binding.locked = True
md.apply(ctx, tree, kind='mask')
effect = next(e for e in stack().entries if e.role == 'MASK.GRAPH')
np.testing.assert_allclose(evaluate('color')[..., 3], data[..., 0])
binding.hidden = True
try:
    gp.regenerate_native(ctx, stack(), effect.uid)
except ValueError as err:
    assert 'SCULPT_MASK' in str(err)
else:
    raise AssertionError("Used a stale sculpt mask")
binding.hidden = False
with tempfile.TemporaryDirectory() as folder:
    path = str(Path(folder) / 'sculpt-mask.blend')
    effect_id = effect.uid
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    gp.regenerate_native(ctx, stack(), effect_id)
    np.testing.assert_allclose(evaluate('color')[..., 3], data[..., 0])
print("PASS packed sculpt mask, stale map rejection, reload and graph regeneration")


def workspace():
    from bl_operators import material_designer_space as space
    bpy.ops.wm.read_factory_settings()
    mat = ctx.object.active_material
    mat.node_tree.nodes.clear()
    op = bpy.ops.paint.native_layer
    assert op(action='START', resolution=64) == {'FINISHED'}
    assert op(action='FILL', color=(.12, .23, .42, 1)) == {'FINISHED'}
    base = gp.native_layer(stack())
    channel = next(e for e in stack().entries if e.parent_uid == base.uid and e.role == 'color')
    tree = md.new("Inspect lower source")
    tree.preview_size = '128'
    adjust = md.add(tree, "COLOR_ADJUST", Exposure=1)
    md.link(tree, md.add(tree, "SOURCE"), 0, adjust, 0)
    md.output(tree, adjust, 0, 'color')
    md.apply(ctx, tree, kind='filter')
    original = stack().active_uid
    view = space.view(ctx)

    def update(tree, expected):
        before = view.updates
        images = set(bpy.data.images)
        for _ in range(3):
            space.refresh(ctx, tree)
        assert not view.error, view.error
        assert view.updates == before + 1
        assert images == set(bpy.data.images)
        np.testing.assert_allclose(view.studio.fields[0][0, 0, :3], expected, atol=1e-6)

    update(tree, (.24, .46, .84))
    channel.value[1] = .37
    update(tree, (.24, .74, .84))
    assert stack().active_uid == original
    image_tree = md.new("Dirty image")
    image = bpy.data.images.new("Editable", 8, 8, alpha=True, float_buffer=True)
    md.output(image_tree, md.add(image_tree, "IMAGE", image=image), 0, 'color')
    for level in (.12, .74, .81):
        image.pixels[:] = [level, 0, 0, 1]*64
        image.update()
        assert image.is_dirty
        update(image_tree, (level, 0, 0))
    mapped = md.new("Relief")
    md.output(mapped, md.add(mapped, "MESH_MAP", Role='SCULPT_RELIEF'), 0, 'color')
    for level in (.1, .6):
        field = np.full((64, 64, 4), level, np.float32)
        field[..., 3] = 1.
        image = paint_maps.packed_map("Relief", field, channel_packed=True)
        assert op(action='BIND_MAP', channel='SCULPT_RELIEF', map_image_uid=image.session_uid) == {'FINISHED'}
        update(mapped, (level, level, level))
    assert stack().active_uid == original
    print("PASS native preview inputs, no filter feedback, repeated dirty pixel edits and map replacement")


workspace()


def shelf_filters():
    from unittest.mock import patch
    from bl_operators import material_shelf_core as core
    from bl_operators.material_style_nodes import SHELF_FILTERS
    for index, name in enumerate(SHELF_FILTERS, 1):
        bpy.ops.wm.read_factory_settings()
        ctx = bpy.context
        assert bpy.ops.paint.native_layer(action='START', resolution=32) == {'FINISHED'}
        asset = dict(kind='filter', id=f'offline-filter-{index:03d}', features=[core.FEATURE], title=name)
        if index == 1:
            before = set(bpy.data.node_groups)
            try:
                core.apply(ctx, None, asset, insert=True, resolution=32)
            except RuntimeError as err:
                assert 'visible base color' in str(err)
            else:
                raise AssertionError("Filter accepted empty paint")
            assert set(bpy.data.node_groups) == before
        image = coverage()
        image.pixels.foreach_set(np.random.default_rng(index).random(32*32*4, dtype='f'))
        image.update()
        source = gp.native_filter_input(None, 1001)
        rgb, alpha = source[..., :3], source[..., 3:]
        expected = core.filter_color(index, rgb, alpha)
        with patch.object(core, 'filter_color', side_effect=AssertionError("Python filter")):
            core.apply(ctx, None, asset, insert=True, resolution=32)
            value = evaluate('color')
            np.testing.assert_allclose(value[..., :3], (expected+rgb*(1-alpha))*alpha, atol=1e-5, err_msg=name)
            np.testing.assert_allclose(value[..., 3:], alpha*(2-alpha), atol=1e-6)
            owner = instance()
            control = next(iter(md.parameters(owner['graph_source'])))
            owner[control.uid] = 0.
            gp.regenerate_native(ctx, stack())
            np.testing.assert_allclose(evaluate('color')[..., :3], rgb*alpha*(2-alpha), atol=1e-5)
    print("PASS six editable native shelf filters, alpha, regeneration and empty input cleanup")


shelf_filters()
