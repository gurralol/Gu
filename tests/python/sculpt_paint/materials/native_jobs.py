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
from native_export import export, verify as verify_maps
from native_brush import view, samples, activate, paint, pixels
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
    # An additional float signal costs 4 MiB at 512². A worker must own the
    # signal independently of the image pool, including when a job is superseded.
    layer = stack.entries[0]
    effect = stack.add('EFFECT', parent_uid=layer.uid, role='BAKED_PATTERN')
    extra = bpy.data.images.new("Signal", 512, 512, alpha=True, float_buffer=True, is_data=True)
    extra.pixels.foreach_set(np.random.default_rng(411).random(len(extra.pixels), dtype=np.float32))
    stack.add('TARGET', role='SIGNAL', parent_uid=effect.uid, image=extra)
    ref = stack.add('REFERENCE', role='color.mask', parent_uid=layer.uid, source_uid=effect.uid)
    try:
        schedule(output='OverBudget', budget=11)
    except RuntimeError as error:
        assert 'budget' in str(error)
    else:
        raise AssertionError("Snapshot omitted the signal from its budget")
    assert schedule(output='SignalStale') == {'FINISHED'}
    extra.pixels[3] = 0
    extra.update()
    yield .45
    assert 'SignalStale' not in bpy.data.images
    assert schedule(output='SignalResult') == {'FINISHED'}
    start = time.monotonic()
    while 'SignalResult' not in bpy.data.images:
        assert time.monotonic() - start < 8
        yield .05
    np.testing.assert_array_equal(bpy.data.images['SignalResult'].pixels[:], evaluate('color').ravel())
    ref.hidden = True
    print("PASS independent baked signal snapshot, budget and stale rejection", flush=True)
    pattern = stack.add('EFFECT', parent_uid=layer.uid, role='SURFACE.IMAGE')
    pattern.value = (.25, 0, 0, 0)
    stamp = bpy.data.images.new("Small", 31, 9, alpha=True, is_data=True)
    stamp.pixels.foreach_set(np.random.default_rng(42).random(len(stamp.pixels), dtype=np.float32))
    stamp.update()
    stamp.pack()
    stack.add('TARGET', role='PATTERN_IMAGE', parent_uid=pattern.uid, image=stamp)
    link = stack.add('REFERENCE', role='color.mask', parent_uid=layer.uid, source_uid=pattern.uid)
    assert schedule(output='PatternStale') == {'FINISHED'}
    stamp.pixels[0] = 1 - stamp.pixels[0]
    stamp.update()
    yield .45
    assert 'PatternStale' not in bpy.data.images
    assert schedule(output='PatternResult') == {'FINISHED'}
    start = time.monotonic()
    while 'PatternResult' not in bpy.data.images:
        assert time.monotonic() - start < 8
        yield .05
    np.testing.assert_array_equal(bpy.data.images['PatternResult'].pixels[:], evaluate('color').ravel())
    link.hidden = True
    print("PASS independent small image pattern snapshot and stale rejection", flush=True)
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
    # Introduce a pending localized edit while continuous publication is paused.
    # This leaves the actual ImBuf brush rectangles for both export and the worker.
    mat = bpy.context.object.active_material
    layer = stack.entries[stack.entries[stack.active_uid].parent_uid].parent_uid
    effect = stack.add('EFFECT', parent_uid=layer, role='color.UV_FILL')
    effect.value = (1.3, -.75, .2, -.12)
    target = stack.add('TARGET', image=source, role='UV_TEXTURE', parent_uid=effect.uid)
    target.value = (.25, 1, 0, 0)
    blur = stack.add('EFFECT', parent_uid=layer, role='color.BLUR')
    blur.value = (3, 0, 1, 0)
    with bpy.context.temp_override(**view()):
        bpy.ops.view3d.view_axis(type='FRONT')
        bpy.ops.view3d.view_selected()
    bpy.ops.paint.texture_paint_toggle()
    stack.select(stack.active_uid)
    ctx = view()
    activate(ctx, 'Gouache').use_alpha = True
    region = ctx['region']
    events = samples(lambda u, v: (region.width*(.42+.08*u), region.height*.5), 'line', 20)
    live_key = "_gu_native_live_v1"
    token = mat[live_key]
    mat[live_key] = 0
    before = pixels(managed[1])
    try:
        paint(view(), events)
    finally:
        mat[live_key] = token
    expected = evaluate('color').ravel()
    assert np.any(before != expected)
    np.testing.assert_array_equal(pixels(managed[1]), before)
    export(folder/'pending')
    verify_maps(folder/'pending')
    np.testing.assert_array_equal(pixels(managed[1]), before)
    assert schedule(live=True) == {'FINISHED'}
    start = time.monotonic()
    while np.array_equal(pixels(managed[1]), before):
        assert time.monotonic() - start < 8
        yield .05
    verify(height=True)
    assert schedule(live=True) == {'FINISHED'}
    yield .45
    verify(height=True)
    export(folder/'current')
    verify_maps(folder/'current')
    bpy.ops.paint.texture_paint_toggle()
    print("PASS pending transformed stroke, immutable export, partial and unchanged live jobs", flush=True)
    if sys.platform.startswith("linux"):
        import resource
        print("PEAK RSS MiB", resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, flush=True)
    path = str(folder / 'live.blend')
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
    yield .55
    verify(height=True)
    stack = bpy.context.object.active_material.native_paint
    source = stack.entries[stack.active_uid].image
    owner = stack.entries[stack.entries[stack.active_uid].parent_uid].parent_uid
    stack.add('CHANNEL', role='ior', parent_uid=owner).value = (2, 2, 2, 1)
    stack.add('EFFECT', role='OUTPUT.ior', parent_uid=owner).shader_output = True
    assert publish(live=True) == {'FINISHED'}
    managed = outputs()
    before = managed[16].pixels[:8]
    change(104)
    assert schedule(live=True) == {'FINISHED'}
    start = time.monotonic()
    while managed[16].pixels[:8] == before:
        assert time.monotonic() - start < 8
        yield .05
    np.testing.assert_allclose(managed[16].pixels[:][3::4], evaluate('color')[..., 3].ravel(), atol=1e-6)
    print("PASS asynchronous optional output with sparse tags", flush=True)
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
