# SPDX-License-Identifier: GPL-2.0-or-later
"""Native non-destructive style pass against the V1 CPU reference."""
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import style_reference as paint_style
from native_eval import evaluate


def setup(size):
    bpy.ops.wm.read_factory_settings()
    mat = bpy.context.object.active_material
    mat.node_tree.nodes.clear()
    op = bpy.ops.paint.native_layer
    assert op(action='START', resolution=size) == {'FINISHED'}
    stack = mat.native_paint
    image = stack.entries[stack.active_uid].image
    rng = np.random.default_rng(411)
    data = rng.random((size, size, 4), dtype=np.float32)
    data[::8, ::3, 3] = 0
    data[:4, :, 3] = 1
    image.pixels.foreach_set(data.ravel())
    image.update()
    assert op(action='FILL') == {'FINISHED'}
    layer = stack.entries[stack.active_uid]

    def effect(role, values):
        item = stack.add('EFFECT', parent_uid=layer.uid, role=role)
        item.value = values
        return item

    treatment = effect('STYLE', (1.1, .63, 9, .27))
    palette = effect('STYLE_PALETTE', (.24, 0, 0, 0))
    palette.opacity = .53
    for role, value in [('SHADOW', (.1, .12, .17)), ('MIDDLE', (.38, .45, .68)), ('LIGHT', (.97, .87, .8))]:
        effect('STYLE_' + role, (*value, 1))
    return layer, treatment, palette


def compare():
    layer, treatment, palette = setup(64)
    layer.hidden = True
    base = evaluate('color')
    layer.hidden = False
    alpha = base[..., 3:]
    rgb = np.divide(base[..., :3], alpha, out=np.zeros_like(base[..., :3]), where=alpha > 0)
    settings = SimpleNamespace(contrast=treatment.value[0], simplify=treatment.value[1],
                               levels=9, seed=17, protect=treatment.value[3], strokes=0, finish=0,
                               edge=0, cavity=0, lighting=0, weave=palette.value[0], palette=palette.opacity,
                               shadow=(.1, .12, .17), middle=(.38, .45, .68), light=(.97, .87, .8))
    result = paint_style.finish(paint_style.filter_steps(rgb, alpha, settings))
    for opacity in (1, .39, 0):
        layer.opacity = opacity
        actual = evaluate('color')
        coverage = alpha*opacity
        expected = base * (1-coverage) + np.concatenate((result*coverage, coverage), axis=-1)
        np.testing.assert_allclose(actual, expected, rtol=0, atol=1e-5)
        np.testing.assert_array_equal(evaluate('color', 13), actual)
    layer.opacity = 1
    treatment.value[2] = 0
    try:
        evaluate('color')
    except RuntimeError as err:
        assert 'stylization' in str(err)
    else:
        raise AssertionError("Invalid tone bands accepted")
    treatment.value[2] = 7
    edited = evaluate('color')
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / 'style.blend')
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
        np.testing.assert_array_equal(evaluate('color'), edited)
    print("PASS native simplification, contrast, detail protection, palette, weave and reload")


compare()


def brushwork():
    layer, treatment, palette = setup(128)
    stack = bpy.context.object.active_material.native_paint
    base = evaluate('color')
    brush = stack.add('EFFECT', parent_uid=layer.uid, role='STYLE_BRUSH')
    brush.value = (11, 42, .45, 0)
    brush.opacity = .85
    original = evaluate('color')
    np.testing.assert_array_equal(original[..., 3], base[..., 3])
    assert np.count_nonzero(original != base) > 20000
    np.testing.assert_array_equal(original, evaluate('color', 17))
    brush.value[1] = 43
    assert np.any(original != evaluate('color'))
    brush.value[1] = 42
    np.testing.assert_array_equal(original, evaluate('color'))
    brush.value[3] = 1
    grain = evaluate('color')
    assert np.any(grain != original)
    assert not np.any(grain[base[..., 3] == 0])
    brush.hidden = True
    np.testing.assert_array_equal(base, evaluate('color'))
    brush.hidden = False
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / 'marks.blend')
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
        np.testing.assert_array_equal(evaluate('color'), grain)
    print("PASS seeded brushwork, grain, transparent boundaries, block invariance and reload")


brushwork()


def quarter(size, repeats):
    from time import perf_counter
    layer, _, _ = setup(size)
    stack = bpy.context.object.active_material.native_paint
    brush = stack.add('EFFECT', parent_uid=layer.uid, role='STYLE_BRUSH')
    brush.value = (13, 17, .45, .35)
    brush.opacity = .65
    source = next(e.image for e in stack.entries if e.image)
    width = (size + 3)//4
    samples = []
    preview = None
    for _ in range(repeats):
        start = perf_counter()
        assert bpy.ops.paint.native_evaluate(quarter=True, output='Quarter') == {'FINISHED'}
        samples.append((perf_counter() - start)*1000)
        image = bpy.data.images['Quarter']
        assert tuple(image.size) == (width, width)
        result = np.empty((width, width, 4), dtype=np.float32)
        image.pixels.foreach_get(result.ravel())
        if preview is not None:
            np.testing.assert_array_equal(result, preview)
        preview = result
        bpy.data.images.remove(image)
    pixels = np.empty((size, size, 4), dtype=np.float32)
    source.pixels.foreach_get(pixels.ravel())
    layer, _, _ = setup(width)
    stack = bpy.context.object.active_material.native_paint
    source = next(e.image for e in stack.entries if e.image)
    source.pixels.foreach_set(pixels[::4, ::4].ravel())
    source.update()
    brush = stack.add('EFFECT', parent_uid=layer.uid, role='STYLE_BRUSH')
    brush.value = (3, 17, .45, .35)
    brush.opacity = .65
    np.testing.assert_array_equal(evaluate('color'), preview)
    print("PASS quarter style against reduced stack", size, "median ms", float(np.median(samples)),
          "samples", samples)


quarter(128, 2)
if '--benchmark' in sys.argv:
    quarter(2048, 11)


def command():
    bpy.ops.wm.read_factory_settings()
    mat = bpy.context.object.active_material
    mat.node_tree.nodes.clear()
    op = bpy.ops.paint.native_layer
    assert op(action='START', resolution=64) == {'FINISHED'}
    assert bpy.ops.paint.native_record(region_face=0, color=(.21, .61, .47)) == {'FINISHED'}
    before = evaluate('color')
    bpy.ops.ed.undo_push(message="Before Style")
    assert op(action='STYLE', name="Style") == {'FINISHED'}
    bpy.ops.ed.undo_push(message="After Style")
    result = evaluate('color')
    assert np.any(result != before)
    assert bpy.ops.ed.undo() == {'FINISHED'}
    np.testing.assert_array_equal(evaluate('color'), before)
    assert bpy.ops.ed.redo() == {'FINISHED'}
    np.testing.assert_array_equal(evaluate('color'), result)
    print("PASS native stylization command, undo and redo")


command()


def migration():
    sys.path.insert(0, str(Path(__file__).resolve().parents[4] / 'tools/painting'))
    import native_import
    from backend_corpus import maps
    bpy.ops.wm.read_factory_settings()
    obj = bpy.context.object
    mat = obj.active_material
    mat.paint_stack.resolution = 128
    assert bpy.ops.material.paint_stack_setup() == {'FINISHED'}
    layer = mat.paint_stack.active
    layer.color = (.73, .24, .38)
    image = layer.coverage
    image.pixels.foreach_set(np.random.default_rng(42).random(len(image.pixels), dtype=np.float32))
    image.update()
    image.pack()
    assert bpy.ops.material.paint_style(create=True) == {'FINISHED'}
    original = mat.paint_stack.active
    from bl_operators import paint_maps
    rng = np.random.default_rng(42)
    for name in ('CURVATURE', 'LIGHT'):
        entry = mat.paint_stack.maps.add()
        entry.name = name
        entry.image = paint_maps.packed_map(name, rng.random((128, 128, 4), dtype=np.float32),
                                            channel_packed=True)
        entry.signature = paint_maps.fingerprint(obj.data, {0}, 128)
    original.style.edge, original.style.cavity, original.style.lighting = .45, .2, .7
    original.style.finish = .41
    assert bpy.ops.material.paint_style() == {'FINISHED'}
    assert bpy.ops.material.paint_stack_pack() == {'FINISHED'}
    entry.stale = True
    assert any("Rebake and pack LIGHT" in problem for problem in native_import.issues(mat))
    entry.stale = False
    expected = dict(maps(mat))['color']
    copy = native_import.convert_copy(mat, detach=True)
    obj.active_material = copy
    copy.node_tree.nodes.clear()
    stack = copy.native_paint
    saved = next(e for e in stack.entries if e.kind == 'EFFECT' and e.role == 'PIGMENT')
    signal = next(e for e in stack.entries if e.parent_uid == saved.uid)
    assert signal.image != original.pigment and signal.locked
    np.testing.assert_array_equal(signal.image.pixels[:], original.pigment.pixels[:])
    first = evaluate('color')
    np.testing.assert_allclose(first, expected, atol=1e-5, rtol=0)
    saved.hidden = True
    new = evaluate('color')
    assert np.any(first != new)
    lighting = next(e for e in stack.entries if e.role == 'STYLE_SHADE')
    strength = lighting.opacity
    assert strength == original.style.lighting
    lighting.opacity = 0
    assert np.any(new != evaluate('color'))
    lighting.opacity = strength
    np.testing.assert_array_equal(new, evaluate('color'))
    saved.hidden = False
    np.testing.assert_array_equal(evaluate('color'), first)
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / 'converted.blend')
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
        np.testing.assert_array_equal(evaluate('color'), first)
    print("PASS preserved V1 pigment, independent coverage, reversible recalculation and reload")


# Needs the old layer system, which only old builds have.
if hasattr(bpy.types.Material, 'paint_stack'):
    migration()


def shading():
    from bl_operators import paint_maps
    layer, treatment, palette = setup(128)
    stack = bpy.context.object.active_material.native_paint
    treatment.value = (1, 0, 9, 0)
    palette.opacity = palette.value[0] = 0
    source = next(e.image for e in stack.entries if e.image)
    source.pixels.foreach_set(np.tile(np.array([.3, .6, .9, 1], np.float32), 128*128))
    source.update()
    base = evaluate('color')
    group = stack.add('GROUP', role='GRAPH_MAPS')
    rng = np.random.default_rng(411)
    curvature, light = rng.random((2, 128, 128, 4), dtype=np.float32)
    for name, data in (('CURVATURE', curvature), ('LIGHT', light)):
        image = paint_maps.packed_map(name, data, channel_packed=True)
        target = stack.add('TARGET', role=name, parent_uid=group.uid, image=image)
        target.locked = True
    relief = stack.add('EFFECT', parent_uid=layer.uid, role='STYLE_RELIEF')
    relief.opacity, relief.value[0] = .45, .37
    shade = stack.add('EFFECT', parent_uid=layer.uid, role='STYLE_SHADE')
    shade.opacity, shade.value = .6, (.3, .4, .5, 1)
    target.hidden = True
    try:
        evaluate('color')
    except RuntimeError as err:
        assert 'light map' in str(err)
    else:
        raise AssertionError("Used stale lighting")
    target.hidden = False
    rgb = paint_style.relief(base[..., :3], curvature, .45, .37)
    expected = paint_style.lit_color(rgb, light, (.3, .4, .5), .6)
    np.testing.assert_allclose(evaluate('color')[..., :3], expected, atol=1e-6)
    assert bpy.ops.paint.native_evaluate(quarter=True, output='Quarter') == {'FINISHED'}
    preview = np.array(bpy.data.images['Quarter'].pixels[:]).reshape(32, 32, 4)
    np.testing.assert_allclose(preview[..., :3], expected[::4, ::4], atol=1e-6)
    print("PASS curvature, cavity and tinted light, full and quarter size, stale map rejection")


shading()


def bind():
    from bl_operators import paint_maps
    setup(64)
    op = bpy.ops.material.bind_native_map
    stack = bpy.context.object.active_material.native_paint
    selection = stack.active_uid
    data = np.ones((64, 64, 4), dtype=np.float32)
    a = paint_maps.packed_map("Original", data, channel_packed=True)
    b = paint_maps.packed_map("Edited", data*.6, channel_packed=True)
    bad = paint_maps.packed_map("Partial", data[:16], channel_packed=True)
    assert op(role='LIGHT', image=bad.name) == {'CANCELLED'}
    assert not any(e.role == 'GRAPH_MAPS' for e in stack.entries)
    assert op(role='LIGHT', image=a.name) == {'FINISHED'}
    target = next(e for e in stack.entries if e.role == 'LIGHT')
    uid = target.uid
    bpy.ops.ed.undo_push(message="Original")
    assert op(role='LIGHT', image=b.name) == {'FINISHED'}
    assert stack.entries[uid].image == b and stack.active_uid == selection
    assert op(role='LIGHT', image=bad.name) == {'CANCELLED'}
    assert stack.entries[uid].image == b
    bpy.ops.ed.undo_push(message="Edited")
    assert bpy.ops.ed.undo() == {'FINISHED'}
    assert bpy.context.object.active_material.native_paint.entries[uid].image.name == "Original"
    assert bpy.ops.ed.redo() == {'FINISHED'}
    assert bpy.context.object.active_material.native_paint.entries[uid].image.name == "Edited"
    print("PASS mesh map binding, replacement, selection, partial rejection, undo and redo")


bind()
