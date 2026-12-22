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
