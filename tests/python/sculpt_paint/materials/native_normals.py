# SPDX-License-Identifier: GPL-2.0-or-later
"""Compare cached derivative halos to all height pixels, including wrapped corners."""
from pathlib import Path
import sys
import time

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from native_eval import evaluate
from native_scalar import editor
from native_brush import activate, paint, pixels, samples


def stack():
    return bpy.context.object.active_material.native_paint


def setup(size):
    bpy.context.preferences.experimental.use_3d_texture_paint = False
    edit = bpy.ops.paint.native_layer
    assert edit(action='START', resolution=size) == {'FINISHED'}
    owner = stack().entries[stack().entries[stack().active_uid].parent_uid].parent_uid
    assert edit(action='CANVAS', uid=owner, channel='height', name='Relief') == {'FINISHED'}
    if '--bench' not in sys.argv:
        assert edit(action='FILTER', uid=owner, channel='height', effect='BLUR') == {'FINISHED'}
        blur = next(e for e in stack().entries if e.role == 'height.BLUR')
        blur.value = (7, 0, 1, 0)
    return editor(False)


def update(role):
    start = time.perf_counter()
    assert bpy.ops.paint.native_evaluate(output=role, channel=role, block=128, reuse=True,
                                         report_blocks=True) == {'FINISHED'}
    return 1000 * (time.perf_counter() - start)


def check(size, role):
    actual = pixels(bpy.data.images[role]).reshape((size, size, 4))
    np.testing.assert_array_equal(actual, evaluate(role, 67))
    heights = evaluate('height', 73)[:, :, 0]
    dy, dx = np.gradient(heights)
    normal = np.stack((-4 * dx, (4 if role == 'normal_dx' else -4) * dy, np.ones_like(dx)), axis=-1)
    normal /= np.linalg.norm(normal, axis=-1, keepdims=True)
    np.testing.assert_allclose(actual[..., :3], normal * .5 + .5, rtol=0, atol=2e-6)
    return actual


def run(size):
    ctx = setup(size)
    bench = '--bench' in sys.argv
    roles = ('normal',) if bench else ('normal', 'normal_dx')
    with bpy.context.temp_override(screen=ctx['screen']):
        brush = activate(ctx, 'Gouache')
        brush.use_alpha = True
        brush.use_unified_color = False
        brush.color = (1, .2, .5)
        brush.texture_paint_settings.use_deposition = True
        bpy.context.tool_settings.image_paint.unified_paint_settings.color = brush.color
        bpy.ops.ed.undo_push(message="Normal previews")
        for role in roles:
            update(role)
        times = []
        for u, v in ((.5, .5), (.25, .75), (.75, .25), (.02, .5), (.005, .005), (.998, .995)):
            ctx = editor(False)
            region = ctx['region']
            events = samples(lambda x, y: region.view2d.view_to_region(u + .01*(x-.5), v, clip=False),
                             'line', 32)
            paint(ctx, events)
            times.append([update(role) for role in roles])
            if not bench:
                for role in roles:
                    actual = check(size, role)
                    assert np.any(actual[..., 2] < 1)
        if not bench:
            assert np.any(actual[0, :, 2] < 1) and np.any(actual[-1, :, 2] < 1)
            assert bpy.ops.ed.undo() == {'FINISHED'}
            for role in roles:
                update(role)
                check(size, role)
            assert bpy.ops.ed.redo() == {'FINISHED'}
            for role in roles:
                update(role)
                check(size, role)
        else:
            np.testing.assert_array_equal(pixels(bpy.data.images['normal']), evaluate('normal', 128).ravel())
        print("PASS normal refresh, ms", np.array(times).round(2).tolist(), flush=True)


run(2048 if '--bench' in sys.argv else 1025)
