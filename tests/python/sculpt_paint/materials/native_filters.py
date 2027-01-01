# SPDX-License-Identifier: GPL-2.0-or-later
"""Compare ordered mask and channel filters including signed values and wrap boundaries."""
from pathlib import Path
import sys
import tempfile

import bpy
import numpy as np
from bl_operators.material_stack_v2 import add_effect
from bl_operators.material_effects import new_curve
from bl_operators.material_recipe import sync_effects

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[4] / 'tools/painting'))
from backend_corpus import maps
from native_eval import evaluate
import native_import

obj = bpy.context.object
mat = obj.active_material
mat.use_fake_user = True
stack = mat.paint_stack
stack.resolution = 128
assert bpy.ops.material.paint_stack_setup(editable=True) == {'FINISHED'}
bottom = stack.active
source = np.zeros((128, 128, 4), dtype=np.float32)
source[:6, :, 3] = 1
source[60:75, 58:65, 3] = .64
source[:, :4, 3] = .75
bottom.coverage.pixels.foreach_set(source.ravel())
bottom.coverage.update()
bottom.coverage.pack()
assert bpy.ops.material.paint_layer_add() == {'FINISHED'}
layer = stack.active
layer.fill = True
layer.color = (.9, .18, .64)
layer.low_color = (.3, .04, .1)
layer.roughness = .4
layer.height = -.8
layer.low_height = .63
layer.color_settings.pattern = 'STRIPES'
layer.color_settings.scale = 5.3
layer.height_settings.pattern_source = 'color'
layer.height_settings.use_pattern_as_mask = False
layer.lock_roughness = layer.lock_height = False
add_effect(layer, 'Source', anchor_uid=bottom.uid)
add_effect(layer, 'Base mask', kind='FILL', value=.15, operation='ADD', mix=.8)
texture = bpy.data.images.new("UV Fill", 17, 9, alpha=True)
texture.pixels.foreach_set(np.random.default_rng(42).random(17 * 9 * 4, dtype=np.float32))
texture.update()
texture.pack()
for channel in ('MASK', 'color', 'roughness', 'height'):
    def add(kind, **kwargs):
        if channel != 'MASK':
            kwargs.update(channel=channel, target='LAYER')
        return add_effect(layer, kind, kind=kind, **kwargs)

    if channel != 'MASK':
        add('FILL', value=.5, tint=(.26, .78, .35), mix=.23)
    add('FILL', mapping='UV', uv_map=stack.uv_map, texture=texture, angle=.41,
        tiling=(-2.1, 1.75), offset=(.13, -.27, 0), mix=.31, operation='ADD',
        address={'MASK': 'MIRROR', 'roughness': 'CLAMP'}.get(channel, 'REPEAT'))
    add('LEVELS', black=.14, white=.86, gamma=1.4, mix=.38)
    add('COLOR', contrast=1.35, exposure=.14, saturation=.7, mix=.71)
    response = add('CURVE', mix=.47)
    new_curve(response)
    mapping = response.curve_tree.nodes['Response'].mapping
    points = mapping.curves[0].points
    points.new(.3, .61)
    points.new(.72, .46)
    points[1].handle_type = 'VECTOR'
    points[2].handle_type = 'AUTO_CLAMPED'
    mapping.extend = 'HORIZONTAL' if channel == 'MASK' else 'EXTRAPOLATED'
    mapping.update()
    add('BLUR', radius=5, mix=.68)
    add('SHARPEN', radius=2, amount=1.4, mix=.62)
# Member order can be independent of the folder's position.
add_effect(layer, 'Inset', kind='FILL', mask_group='detail', value=.36, mix=.67)
add_effect(layer, 'Inset source', anchor_uid=bottom.uid, mask_group='detail', operation='MAX')
add_effect(layer, 'Inset blur', kind='BLUR', mask_group='detail', radius=3)
folder_id = add_effect(layer, 'Detail', kind='FOLDER', mask_group='detail',
                       operation='SUBTRACT', mix=.58).uid
add_effect(layer, 'Empty', kind='FOLDER', mask_group='empty', operation='SUBTRACT')
previous = None
for wrap in (False, True):
    for effect in layer.effects:
        effect.wrap = wrap
    sync_effects(layer)
    if not wrap:
        nodes = {n.get('paint_role'): n for n in mat.node_tree.nodes if n.get('paint_uid') == layer.uid}
        for role, component in (('effect_texture', 3), ('filtered_color', 1)):
            image = nodes[role].image
            old = image.pixels[component]
            image.pixels[component] = old + .25
            assert any('edited ' + role in issue for issue in native_import.issues(mat)), role
            image.pixels[component] = old
    expected = dict(maps(mat))
    copy = native_import.convert_copy(mat, detach=True)
    obj.active_material = copy
    for role, value in expected.items():
        full = evaluate(role)
        np.testing.assert_array_equal(evaluate(role, 31), full)
        if value.shape[-1] == 2:
            full = full[..., (0, 3)]
        np.testing.assert_allclose(full, value, atol=1e-5, rtol=0, err_msg=role)
    if previous is not None:
        assert np.any(previous != evaluate('color'))
    previous = evaluate('color')
    obj.active_material = mat

obj.active_material = copy
folder = copy.native_paint.entries[folder_id]
folder.hidden = True
layer.effects['Detail'].enabled = False
hidden = evaluate('color')
assert np.any(hidden != previous)
np.testing.assert_allclose(hidden, dict(maps(mat))['color'], atol=1e-5, rtol=0)
folder.hidden = False
layer.effects['Detail'].enabled = True
for op in ('MULTIPLY', 'ADD', 'MAX', 'REPLACE', 'SUBTRACT'):
    folder.mask_operation = op
    layer.effects['Detail'].operation = op
    np.testing.assert_allclose(evaluate('color'), dict(maps(mat))['color'], atol=1e-5, rtol=0)
try:
    bpy.ops.paint.native_layer(action='REMOVE_EFFECT', uid=folder_id)
except RuntimeError as err:
    assert 'members' in str(err)
else:
    raise AssertionError('Deleted a populated folder')
np.testing.assert_array_equal(evaluate('color'), previous)
entries = copy.native_paint.entries
uv_sources = [e for e in entries if e.role == 'UV_TEXTURE']
assert len(uv_sources) == 4 and len({e.image for e in uv_sources}) == 1
assert all(e.image != texture and e.locked for e in uv_sources)
assert bpy.ops.paint.native_check_sources() == {'FINISHED'}
uv = next(e for e in entries if e.role == 'color.UV_FILL')
old = tuple(uv.value)
uv.value[0] = 3.2
assert np.any(evaluate('color') != previous)
uv.value = old
response = next(e for e in entries if e.role == 'color.CURVE')
points = [e for e in entries if e.parent_uid == response.uid]
assert len(points) == 4 and [p.value[2] for p in points[1:3]] == [1, 2]
original = tuple(points[1].value)
points[1].value[1] = .05
assert np.any(evaluate('color') != previous)
points[1].value[0] = points[0].value[0]
try:
    evaluate('color')
except RuntimeError as err:
    assert 'distinct' in str(err)
else:
    raise AssertionError('Accepted duplicate curve inputs')
points[1].value = original
np.testing.assert_array_equal(evaluate('color'), previous)
effect = next(e for e in copy.native_paint.entries if e.role == 'MASK.BLUR')
effect.hidden = True
assert np.any(evaluate('color') != previous)
effect.hidden = False
with tempfile.TemporaryDirectory() as folder:
    path = str(Path(folder) / 'filters.blend')
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
    np.testing.assert_array_equal(evaluate('color'), previous)
print("PASS ordered mask and channel filters, linked motifs, signed height, wrapping and reload")


def projected_fills():
    bpy.ops.wm.read_factory_settings(use_empty=False)
    obj = bpy.context.object
    obj.scale = (-1.25, .6, 1.4)
    for polygon in obj.data.polygons:
        polygon.use_smooth = True
    uv = obj.data.uv_layers.new(name="Alternate")
    for item in uv.uv:
        item.vector = (item.vector.y*.78, item.vector.x*.95)
    bpy.context.view_layer.update()
    mat = obj.active_material
    stack = mat.paint_stack
    stack.resolution = 64
    assert bpy.ops.material.paint_stack_setup(editable=True) == {'FINISHED'}
    layer = stack.active
    layer.fill = True
    texture = bpy.data.images.new("Projection", 13, 7, alpha=True)
    texture.pixels.foreach_set(np.random.default_rng(59).random(13*7*4, dtype=np.float32))
    texture.update()
    texture.pack()
    for channel, mode in (('MASK', 'UV'), ('color', 'OBJECT'), ('color', 'TRIPLANAR')):
        add_effect(layer, mode, kind='FILL', mapping=mode, texture=texture,
                   target='MASK' if channel == 'MASK' else 'LAYER', channel='color',
                   uv_map=uv.name, tiling=(-1.2, 1.3), offset=(.17, -.22, .31),
                   angle=.35, size=1.8, mix=.65, sharpness=2.3, address='MIRROR')
    reference = dict(maps(mat))['color']
    copy = native_import.convert_copy(mat)
    obj.active_material = copy
    entries = copy.native_paint.entries
    coords = [item for item in entries if item.role == 'PROJECTION_COORDS']
    assert len(coords) == 3 and coords[1].image == coords[2].image != coords[0].image
    np.testing.assert_allclose(evaluate('color', 13), reference, atol=1e-5, rtol=0)
    coords[-1].value[2] = .45
    changed = evaluate('color')
    assert np.max(abs(changed - reference)) > .01
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder)/'mapped.blend')
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
        np.testing.assert_array_equal(evaluate('color'), changed)
    print("PASS alternate UV, object and triplanar projections, editable blend and reload")


projected_fills()
