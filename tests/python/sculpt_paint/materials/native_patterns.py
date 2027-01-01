# SPDX-License-Identifier: GPL-2.0-or-later
"""Native editable pattern links and adjustments match the legacy reference."""
from pathlib import Path
import sys
import tempfile

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[4] / 'tools/painting'))
from backend_corpus import maps
from native_eval import compare, evaluate
import native_import

obj = bpy.context.object
mat = obj.active_material
mat.use_fake_user = True
mat.paint_stack.resolution = 64
assert bpy.ops.material.paint_stack_setup(editable=True) == {'FINISHED'}
layer = mat.paint_stack.active
layer.fill = True
layer.color = (.4, .25, .6)
layer.low_color = (.1, .05, .01)
layer.exposure = .35
layer.saturation = .7
layer.roughness_offset = .14
layer.opacity = .76
layer.lock_roughness = False
layer.lock_height = False
layer.height = -.2
layer.low_height = .3
layer.roughness = .33
layer.low_roughness = .04
for kind in ('STRIPES', 'WEAVE', 'DOTS', 'CHECKER'):
    layer.color_settings.pattern = kind
    layer.color_settings.scale = 5.3
    layer.color_settings.strength = .62
    layer.color_settings.use_pattern_as_mask = False
    layer.roughness_settings.pattern_source = 'color'
    layer.roughness_settings.invert_pattern = True
    layer.roughness_settings.strength = .42
    layer.roughness_settings.use_pattern_as_mask = True
    layer.height_settings.pattern_source = 'roughness'
    layer.height_settings.use_pattern_as_mask = False
    layer.height_settings.strength = .8
    expected = dict(maps(mat))
    copy = native_import.convert_copy(mat)
    obj.active_material = copy
    for role, value in expected.items():
        compare(role, value)
    stack = copy.native_paint
    pattern = next(item for item in stack.entries if item.role == kind)
    before = {role: evaluate(role) for role in ('color', 'roughness', 'height')}
    pattern.value[0] = 2.4
    for role, previous in before.items():
        assert np.any(previous != evaluate(role)), role
    pattern.hidden = True
    for role in before:
        assert np.ptp(evaluate(role)[..., 0]) == 0
    pattern.hidden = False
    obj.active_material = mat

nodes = {n.get('paint_role'): n for n in mat.node_tree.nodes if n.get('paint_uid') == layer.uid}


def reject_edit():
    count = len(bpy.data.materials), len(bpy.data.images)
    try:
        native_import.convert_copy(mat)
    except ValueError as error:
        assert 'edited' in str(error), error
    else:
        raise AssertionError("Converted an edited signal")
    assert count == (len(bpy.data.materials), len(bpy.data.images))


for socket in (nodes['uv_color_2'].inputs[1], nodes['uv_roughness_strength'].inputs[2],
               nodes['uv_height_range'].inputs[3], nodes['metallic'].inputs[3]):
    old = socket.default_value
    socket.default_value = .174
    reject_edit()
    socket.default_value = old
low = nodes['uv_color_range'].inputs[6]
old = tuple(low.default_value)
low.default_value[2] = .9
reject_edit()
low.default_value = old
nodes['uv_color_3'].operation = 'COSINE'
reject_edit()
nodes['uv_color_3'].operation = 'SINE'
target = nodes['uv_height_strength'].inputs[0]
signal = target.links[0].from_socket
mat.node_tree.links.new(nodes['coverage'].outputs[0], target)
reject_edit()
mat.node_tree.links.new(signal, target)
assert not tuple(native_import.issues(mat))
print("PASS refused seven edited pattern operations, links and constants without allocations")

obj.active_material = copy
expected = {role: evaluate(role) for role in before}
with tempfile.TemporaryDirectory() as folder:
    path = str(Path(folder) / "patterns.blend")
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
    for role, value in expected.items():
        compare(role, value)
print("PASS native stripes, dots, weave, checker, linked channels, masks and adjustment parity")


def baked_signal():
    bpy.ops.wm.read_factory_settings()
    material = bpy.context.object.active_material
    material.node_tree.nodes.clear()
    stack = material.native_paint
    stack.initialize(resolution=32)
    layer = stack.add('LAYER')
    layer.fill = True
    for role in ('color', 'roughness'):
        channel = stack.add('CHANNEL', role=role, parent_uid=layer.uid)
        channel.value = (.8, .8, .8, 1)
    source = stack.add('EFFECT', role='BAKED_PATTERN', parent_uid=layer.uid)
    for role in ('color', 'roughness.mask'):
        reference = stack.add('REFERENCE', role=role, parent_uid=layer.uid, source_uid=source.uid)
        reference.value = (.2, .2, .2, 1)
        reference.invert = role != 'color'
        reference.opacity = .64
    try:
        evaluate('color')
    except RuntimeError as error:
        assert 'Missing baked' in str(error)
    else:
        raise AssertionError("Missing signal accepted")
    image = bpy.data.images.new("Signal", 32, 32, alpha=True, float_buffer=True, is_data=True)
    pixels = np.random.default_rng(8143).random((32, 32, 4), dtype=np.float32)
    image.pixels.foreach_set(pixels.ravel())
    stack.add('TARGET', role='SIGNAL', parent_uid=source.uid, image=image)
    for flip in range(2):
        alpha = pixels[..., 3:]
        ramp = .2 + .6 * (.36 + .64 * alpha)
        coverage = 1 - .64 * alpha
        compare('color', np.concatenate([np.repeat(ramp, 3, axis=2), np.ones_like(alpha)], axis=2))
        compare('roughness', np.concatenate([.8 * coverage, coverage], axis=2))
        pixels[:] = 1 - pixels
        image.pixels.foreach_set(pixels.ravel())
        image.update()
    print("PASS packed baked pattern range, inverted linked mask, refresh and missing source")


baked_signal()


def convert_baked():
    from bl_operators import paint_stack
    bpy.ops.wm.read_factory_settings()
    mat = bpy.context.object.active_material
    mat.paint_stack.resolution = 32
    assert bpy.ops.material.paint_stack_setup(editable=True) == {'FINISHED'}
    layer = mat.paint_stack.active
    layer.fill = True
    layer.lock_height = False
    layer.height = -.23
    layer.low_height = .39
    settings = layer.color_settings
    settings.pattern, settings.mapping, settings.uv_map = 'PORES', 'UV', 'Paint UV'
    settings.size, settings.seed, settings.angle = .45, 3321, 1.5
    settings.strength = .62
    image = paint_stack.new_canvas(mat.paint_stack, "Surface bake", floating=True)
    pixels = np.random.default_rng(42).random(32*32*4, dtype=np.float32)
    image.pixels.foreach_set(pixels)
    image.update()
    image.pack()
    settings.baked = image
    layer.height_settings.pattern_source = 'color'
    layer.height_settings.invert_pattern = True
    layer.height_settings.use_pattern_as_mask = True
    expected = dict(maps(mat))
    node = next(n for n in mat.node_tree.nodes if n.get('paint_role') == 'uv_color_baked')
    node.image = layer.coverage
    assert any('edited' in error for error in native_import.issues(mat))
    node.image = image
    copy = native_import.convert_copy(mat)
    bpy.context.object.active_material = copy
    copy.node_tree.nodes.clear()
    effect = next(e for e in copy.native_paint.entries if e.role == 'BAKED_PATTERN')
    assert effect.name == 'PORES'
    np.testing.assert_allclose(effect.value, (.45, 3321, 1.5, 2))
    texture = next(e for e in copy.native_paint.entries if e.role == 'SIGNAL')
    assert texture.name == 'Paint UV' and texture.image != image and texture.image.packed_file
    image.pixels.foreach_set(np.zeros_like(pixels))
    for role, value in expected.items():
        compare(role, value)
    print("PASS packed channel migration, source settings, edited link rejection and shader deletion")


convert_baked()


def commands():
    bpy.ops.wm.read_factory_settings()
    bpy.context.object.active_material.node_tree.nodes.clear()
    op = bpy.ops.paint.native_layer
    assert op(action='START', resolution=32) == {'FINISHED'}
    assert op(action='FILL') == {'FINISHED'}

    def stack():
        return bpy.context.object.active_material.native_paint

    uid = stack().active_uid
    root = stack().entries[uid]
    for entry in stack().entries:
        if entry.parent_uid == uid and entry.kind == 'CHANNEL':
            entry.locked = False
            entry.value = (.63, .63, .63, 1)

    def rejected(**kwargs):
        before = list(stack().entries.keys())
        try:
            op(action='PATTERN', uid=uid, **kwargs)
        except RuntimeError:
            pass
        else:
            raise AssertionError('Invalid pattern accepted')
        assert list(stack().entries.keys()) == before and stack().active_uid == uid

    rejected(effect='SURFACE.UNKNOWN')
    root.locked = True
    rejected(effect='SURFACE.WOOD')
    root.locked = False
    bpy.ops.ed.undo_push(message="Before pattern")
    assert op(action='PATTERN', uid=uid, effect='SURFACE.WOOD') == {'FINISHED'}
    assert stack().active_uid == uid
    source = next(e for e in stack().entries if e.role == 'SURFACE.WOOD')
    source_uid = source.uid
    rejected(effect='STRIPES')
    rejected(channel='height', source_uid=uid)
    assert op(action='PATTERN', uid=uid, channel='height', source_uid=source_uid,
              pattern_mask=True) == {'FINISHED'}
    assert stack().active_uid == uid
    bpy.ops.ed.undo_push(message="Pattern linked")
    original = evaluate('color')
    height = evaluate('height')
    source.value[0] = .21
    assert np.any(original != evaluate('color')) and np.any(height != evaluate('height'))
    assert bpy.ops.ed.undo() == {'FINISHED'}
    assert not stack().entries.get(source_uid)
    assert bpy.ops.ed.redo() == {'FINISHED'}
    np.testing.assert_array_equal(evaluate('color'), original)
    np.testing.assert_array_equal(evaluate('height'), height)
    assert op(action='PATTERN', uid=uid, channel='roughness', effect='CHECKER') == {'FINISHED'}
    assert np.ptp(evaluate('roughness')[..., 0]) > .1
    print("PASS pattern commands, linked range and mask, lock and collision refusal, undo and redo")


commands()


def layer_commands():
    bpy.ops.wm.read_factory_settings()
    mat = bpy.context.object.active_material
    mat.node_tree.nodes.clear()
    op = bpy.ops.paint.native_layer
    assert op(action='START', resolution=32) == {'FINISHED'}
    stack = mat.native_paint
    assert op(action='GROUP') == {'FINISHED'}
    group = stack.active_uid
    before = len(stack.entries), len(bpy.data.images)
    try:
        op(action='PATTERN_LAYER', uid=group, effect='SURFACE.UNKNOWN')
    except RuntimeError:
        pass
    else:
        raise AssertionError("Invalid source accepted")
    assert before == (len(stack.entries), len(bpy.data.images)) and group == stack.active_uid
    assert op(action='PATTERN_LAYER', uid=group, effect='SURFACE.WOOD') == {'FINISHED'}
    layer = stack.entries[stack.active_uid]
    assert layer.parent_uid == group and layer.fill
    refs = {e.role: e for e in stack.entries if e.kind == 'REFERENCE'}
    assert len(refs) == 4 and len({e.source_uid for e in refs.values()}) == 1
    original = evaluate('color')[..., 3]
    assert np.ptp(original) > .1
    refs['local.color'].opacity = .4
    refs['local.color'].invert = True
    np.testing.assert_allclose(evaluate('color')[..., 3], (1-original)*.4, atol=1e-6)
    next(e for e in stack.entries if e.role == 'roughness' and e.parent_uid == layer.uid).locked = False
    np.testing.assert_array_equal(evaluate('roughness')[..., 3], original)
    refs['local.color'].hidden = True
    assert np.all(evaluate('color')[..., 3] == 1)
    refs['local.color'].hidden = False
    assert op(action='DUPLICATE', uid=layer.uid) == {'FINISHED'}
    controls = [e.image for e in stack.entries if e.role == 'LOCAL_MASK']
    assert len(set(controls)) == 2 and all(im.packed_file for im in controls)
    print("PASS pattern layer commands, group, invalid rollback, per-channel controls and duplication")


layer_commands()


def shelf_patterns():
    from bl_operators import material_shelf_core as core
    from bl_operators.surface_patterns import UV_KEYS
    bpy.ops.wm.read_factory_settings()
    ctx = bpy.context
    mat = ctx.object.active_material
    mat.node_tree.nodes.clear()
    stack = mat.native_paint
    assert bpy.ops.paint.native_layer(action='START', resolution=128) == {'FINISHED'}
    for i, name in enumerate(core.PATTERNS, 1):
        asset = dict(kind='pattern', id=f'offline-pattern-{i:03d}', features=[core.FEATURE], title=name)
        assert core.apply(ctx, None, asset, insert=True, resolution=128) == mat
        layer = stack.entries[stack.active_uid]
        assert layer.name == name and layer.fill
        children = [e for e in stack.entries if e.parent_uid == layer.uid]
        source = next(e for e in children if e.kind == 'EFFECT')
        ref = next(e for e in children if e.kind == 'REFERENCE')
        assert ref.source_uid == source.uid and ref.role == 'color'
        assert source.role == (name if name in UV_KEYS else 'SURFACE.'+name)
        assert source.value[3] == (0 if name in UV_KEYS else 2)
        pixels = evaluate('color')
        assert np.min(pixels[..., 0]) >= .0229 and np.max(pixels[..., 0]) <= .7501, name
        assert np.ptp(pixels[..., 0]) > .001, name
    before = len(stack.entries), stack.active_uid, set(bpy.data.images)
    try:
        bpy.ops.paint.native_layer(action='FILL', pattern_fill=True, effect='SURFACE.WOOD',
                                   source_uid='missing')
    except RuntimeError as err:
        assert 'same group' in str(err)
    else:
        raise AssertionError("Invalid placement accepted")
    assert before == (len(stack.entries), stack.active_uid, set(bpy.data.images))
    assert not mat.node_tree.nodes
    print("PASS 16 editable shelf patterns, object and UV fills, insertion rollback without shader nodes")


shelf_patterns()
