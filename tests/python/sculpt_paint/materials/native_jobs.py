# SPDX-License-Identifier: GPL-2.0-or-later
"""Foreground scheduling, cancellation, stale input and file switch. Pass -- DIR."""
from pathlib import Path
import sys
import time
import traceback

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from native_eval import evaluate
from native_publish import publish, outputs, verify

folder = Path(sys.argv[-1]).resolve()
schedule = bpy.ops.paint.native_schedule


def exercise():
    mat = bpy.context.object.active_material
    assert mat.node_tree
    stack = mat.native_paint
    stack.initialize(resolution=512)
    assert bpy.ops.paint.native_layer() == {'FINISHED'}
    image = stack.entries[stack.active_uid].image
    image.pixels.foreach_set(np.random.default_rng(42).random(len(image.pixels), dtype=np.float32))
    image.update()
    assert bpy.ops.wm.save_as_mainfile(filepath=str(folder / 'previous.blend')) == {'FINISHED'}
    yield .3
    try:
        schedule(output='Low', budget=1)
    except RuntimeError as error:
        assert 'budget' in str(error)
    else:
        raise AssertionError("Low memory request accepted")
    assert schedule(output='Canceled') == {'FINISHED'}
    assert schedule(cancel=True) == {'FINISHED'}
    assert schedule(output='Outdated') == {'FINISHED'}
    image.pixels[3] = 0
    image.update()
    yield .55
    assert 'Outdated' not in bpy.data.images
    assert schedule(output='Metadata') == {'FINISHED'}
    stack.entries[0].opacity = .55
    yield .55
    assert 'Metadata' not in bpy.data.images
    assert schedule(output='Old') == {'FINISHED'}
    assert schedule(output='Latest', x=412, y=363) == {'FINISHED'}
    start = time.monotonic()
    while 'Latest' not in bpy.data.images:
        assert time.monotonic() - start < 8
        yield .05
    assert all(name not in bpy.data.images for name in ('Low', 'Canceled', 'Old'))
    expected = evaluate('color')
    np.testing.assert_array_equal(bpy.data.images['Latest'].pixels[:], expected.ravel())
    assert image.is_dirty
    assert schedule(output='Pending') == {'FINISHED'}
    path = str(folder / 'second.blend')
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
    assert schedule(output='Abandoned') == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=str(folder / 'previous.blend'), load_ui=False) == {'FINISHED'}
    yield .55
    assert 'Abandoned' not in bpy.data.images and 'Pending' not in bpy.data.images
    assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
    yield .55
    np.testing.assert_array_equal(evaluate('color'), expected)
    print("PASS bounded scheduling, supersession, stale pixels and metadata, save and file switch", flush=True)

    stack = bpy.context.object.active_material.native_paint
    for channel in stack.entries:
        if channel.role in ('roughness', 'metallic', 'height'):
            channel.locked = False
            channel.value = (.68, .68, .68, 1)
    assert publish(live=True) == {'FINISHED'}
    verify(height=True)
    managed = outputs()
    source = stack.entries[stack.active_uid].image

    def change(seed):
        source.pixels.foreach_set(np.random.default_rng(seed).random(len(source.pixels), dtype=np.float32))
        source.update()

    def sample():
        return [tuple(managed[index].pixels[:8]) for index in (1, 2, 3, 4)]

    original = sample()
    change(101)
    try:
        # Fits a single 512px preview but cannot stage four outputs together.
        schedule(live=True, budget=16)
    except RuntimeError as err:
        assert 'budget' in str(err)
    else:
        raise AssertionError('Live channel budget not enforced')
    assert schedule(live=True) == {'FINISHED'}
    change(102)
    yield .6
    assert sample() == original
    assert schedule(live=True) == {'FINISHED'}
    start = time.monotonic()
    while sample() == original:
        assert time.monotonic() - start < 8
        yield .05
    assert all(a != b for a, b in zip(sample(), original))
    verify(height=True)
    if sys.platform.startswith("linux"):
        import resource
        print("PEAK RSS MiB", resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, flush=True)
    path = str(folder / 'live.blend')
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
    yield .55
    verify(height=True)
    stack = bpy.context.object.active_material.native_paint
    managed = outputs()
    source = stack.entries[stack.active_uid].image
    change(103)
    assert schedule(live=True) == {'FINISHED'}
    managed[4].pixels[0] = .25
    managed[4].update()
    edited = sample()
    yield .65
    assert sample() == edited
    print("PASS four live shader outputs, budget, stale source, reload and edited destination", flush=True)


def poll():
    try:
        return next(test)
    except StopIteration:
        pass
    except Exception:
        traceback.print_exc()
    bpy.ops.wm.quit_blender()


bpy.context.preferences.view.show_splash = False
test = exercise()
bpy.app.timers.register(poll, first_interval=1, persistent=True)
