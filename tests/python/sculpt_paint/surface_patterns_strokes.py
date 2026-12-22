# SPDX-License-Identifier: GPL-2.0-or-later
"""Native brush sampling should stay attached to the model across view changes."""
from pathlib import Path
import sys
import bpy
import numpy as np

HERE = Path(__file__).parent
sys.path[:0] = [str(HERE), str(HERE / "stylized")]
import native_sculpt as sculpt
import strokes
from bl_operators.surface_patterns import active_brush


def apply():
    pat = bpy.context.scene.surface_pattern
    pat.kind = 'PORES'
    pat.size = .18
    assert bpy.ops.paint.surface_pattern(action='APPLY') == {'FINISHED'}
    return active_brush(bpy.context)


def projected(pattern, zoom=1):
    ctx, image, transform = strokes.setup(512, False, True, 128)
    if pattern:
        brush = apply()
        assert brush.mask_texture_slot.map_mode == '3D'
    ctx['area'].spaces.active.region_3d.view_distance *= zoom
    before = strokes.pixels(image)
    strokes.paint(ctx, strokes.samples(transform, "curve", diameter=128))
    return np.abs(before - strokes.pixels(image)).reshape(-1, 4).max(axis=1)


def relief():
    mesh, basis, _, ctx = sculpt.clay_compare.setup('Clay', 'masked', 129)
    brush = apply()
    sculpt.line(brush, ctx, pen=True)
    original = basis.reshape(-1, 3)
    delta = sculpt.positions(mesh) - original
    assert not delta[original[:, 0] < 0].any()
    assert np.isfinite(delta).all() and np.any(delta)
    mask = np.array([brush.texture.evaluate(co)[3] for co in original])
    assert not delta[mask == 0].any()


relief()
full = projected(False)
first = projected(True)
second = projected(True, .8)
assert 0 < np.count_nonzero(first) < np.count_nonzero(full)
# Fully covered texels should keep the same pattern when the projection changes.
both = (full > .5) & (projected(False, .8) > .5)
print('overlap', both.sum(), np.count_nonzero(first[both]), np.count_nonzero(second[both]))
assert np.count_nonzero(first[both]) > 5
assert np.mean((first[both] > 0) == (second[both] > 0)) > .95


def modes(sculpting):
    if sculpting:
        mesh, basis, _, ctx = sculpt.clay_compare.setup('Clay', 'flat', 129)
    else:
        ctx, image, transform = strokes.setup(256, False, True, 64)
    pat = bpy.context.scene.surface_pattern
    pat.angle = .5
    pat.mode = 'STAMP'
    brush = apply()
    slot = brush.texture_slot if sculpting else brush.mask_texture_slot
    assert brush.stroke_method == 'ANCHORED' and slot.angle == .5
    assert not slot.use_rake and slot.map_mode == 'VIEW_PLANE'
    live = brush.surface_pattern
    tex = brush.texture if sculpting else brush.mask_texture
    live.size, live.seed, live.angle = .25, 117, .75
    assert tex.noise_scale == .25 and tex['gu_pores_seed_v1'] == 117 and slot.angle == .75
    assert pat.angle == .5 and pat.seed != 117
    pat.mode = 'STROKE'
    pat.spacing = 35
    brush = apply()
    assert slot.use_rake and brush.stroke_method == 'SPACE' and brush.spacing == 35
    brush.surface_pattern.spacing = 42
    assert brush.spacing == 42 and pat.spacing == 35
    if sculpting:
        sculpt.line(brush, ctx, pen=True)
        assert np.any(sculpt.positions(mesh) != basis.reshape(-1, 3))
    else:
        before = strokes.pixels(image)
        strokes.paint(ctx, strokes.samples(transform, 'curve', diameter=64))
        assert np.any(strokes.pixels(image) != before)
    assert bpy.ops.paint.surface_pattern(action='CLEAR') == {'FINISHED'}


for sculpting in (True, False):
    modes(sculpting)


def scatter(seed):
    ctx, image, transform = strokes.setup(256, False, True, 48)
    pat = bpy.context.scene.surface_pattern
    pat.mode = 'STENCIL'
    brush = apply()
    assert brush.mask_texture_slot.map_mode == 'STENCIL'
    brush.mask_stencil_pos = (200, 300)
    brush.mask_stencil_dimension = (100, 100)
    pat.mode = 'SCATTER'
    pat.seed = seed
    brush = apply()
    assert brush.mask_texture_slot.use_random and brush.jitter > 0
    brush.surface_pattern.scatter = .5
    brush.surface_pattern.variation = .25
    assert brush.jitter == .5 and brush['gu_scatter_size'] == .25
    before = strokes.pixels(image)
    strokes.paint(ctx, strokes.samples(transform, 'curve', diameter=48))
    return before - strokes.pixels(image)


a = scatter(10)
np.testing.assert_array_equal(a, scatter(10))
assert np.any(a) and not np.array_equal(a, scatter(11))
