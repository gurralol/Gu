# SPDX-License-Identifier: GPL-2.0-or-later
"""Native non-destructive style pass against the V1 CPU reference."""
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace

import bpy
import numpy as np
from bl_operators import paint_style

sys.path.insert(0, str(Path(__file__).parent))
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
