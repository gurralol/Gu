# SPDX-License-Identifier: GPL-2.0-or-later
"""Run background for CPU fallback or foreground for Vulkan/GL parity and transfer timings."""
import sys
import time
import traceback
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from native_brush import pixels


def read(use_gpu, times):
    start = time.perf_counter()
    assert bpy.ops.paint.native_evaluate(output='Test', use_gpu=use_gpu, block=128) == {'FINISHED'}
    times.append(1000 * (time.perf_counter() - start))
    image = bpy.data.images['Test']
    result = pixels(image)
    bpy.data.images.remove(image)
    return result


def compare(size, layers, repeat):
    mat = bpy.context.object.active_material = bpy.data.materials.new("Color")
    mat.node_tree.nodes.clear()
    stack = mat.native_paint
    stack.initialize(resolution=size)
    rng = np.random.default_rng(42)
    for _ in range(layers):
        assert bpy.ops.paint.native_layer() == {'FINISHED'}
        image = stack.entries[stack.active_uid].image
        image.pixels.foreach_set(rng.random(size * size * 4, dtype=np.float32))
        image.update()
    saved = pixels(image)
    cpu, gpu = [], []
    for _ in range(repeat):
        expected = read(False, cpu)
        actual = read(True, gpu)
        np.testing.assert_allclose(actual, expected, rtol=0, atol=1e-4)
    np.testing.assert_array_equal(pixels(image), saved)
    print("TIMINGS", size, layers, np.median(cpu[1:]), np.median(gpu[1:]), flush=True)
    if layers <= 8:
        # Keep image identities and dimensions fixed. Change opposite ends
        # of the plane so the last, possibly partial, batch is also tested.
        for pixel in (0, size * size - 1):
            image.pixels[pixel * 4:pixel * 4 + 4] = (.1, .95, .4, 1)
            image.update()
            edited = read(False, [])
            assert np.max(abs(edited - expected)) > .01
            if pixel and not bpy.app.background:
                # Suppress the last transfer, including a partial batch at 131px.
                source = pixels(image)
                old_debug = bpy.app.debug_value
                try:
                    bpy.app.debug_value = 17603
                    np.testing.assert_array_equal(read(True, []), edited)
                finally:
                    bpy.app.debug_value = old_debug
                np.testing.assert_array_equal(pixels(image), source)
                print("PASS missing transfer CPU recovery", size, flush=True)
            np.testing.assert_allclose(read(True, []), edited, rtol=0, atol=1e-4)
            expected = edited
        image.pixels.foreach_set(saved)
        image.update()
        np.testing.assert_allclose(read(True, []), read(False, []), rtol=0, atol=1e-4)
        np.testing.assert_array_equal(pixels(image), saved)
        print("PASS first and last pixel invalidation and restoration", size, flush=True)
    stack.entries[0].opacity = .37
    np.testing.assert_array_equal(read(True, []), read(False, []))
    np.testing.assert_array_equal(pixels(image), saved)
    print("PASS dense and unsupported stack", size, layers, flush=True)


def stroke_recovery(folder, reopen=False):
    """Read the checkpoint in a new process after all GPU resources are gone."""
    if folder:
        path = folder / 'stroke.blend'
        reference = folder / 'stroke.npz'
    if reopen:
        assert Path(bpy.data.filepath).resolve() == path.resolve()
        stack = bpy.context.object.active_material.native_paint
        with np.load(reference) as saved:
            authored = saved['authored']
            expected = saved['expected']
            uid = str(saved['uid'])
    else:
        mat = bpy.context.object.active_material = bpy.data.materials.new("Recorded")
        mat.node_tree.nodes.clear()
        stack = mat.native_paint
        assert bpy.ops.paint.native_layer(action='START', resolution=256) == {'FINISHED'}
        uid = stack.active_uid
        # Prime the resident cache. The transaction replaces the canvas.
        np.testing.assert_array_equal(read(True, []), read(False, []))
        stroke = [dict(name="Dab", mouse=(u, .5), mouse_event=(u, .5), location=(0, 0, 0),
                       pressure=.77, size=48, is_start=i == 0, time=i*.01, x_tilt=0, y_tilt=0)
                  for i, u in enumerate((.3, .4, .5, .6, .7))]
        assert bpy.ops.paint.native_record(stroke=stroke, color=(.2, .4, .7)) == {'FINISHED'}
        authored = pixels(stack.entries[uid].image)
        expected = read(False, [])
        assert np.count_nonzero(expected) > 1024
        debug = bpy.app.debug_value
        try:
            bpy.app.debug_value = 17603
            np.testing.assert_array_equal(read(True, []), expected)
        finally:
            bpy.app.debug_value = debug
        if folder:
            assert not path.exists() and not reference.exists()
            np.savez(reference, authored=authored, expected=expected, uid=uid)
            assert bpy.ops.wm.save_as_mainfile(filepath=str(path)) == {'FINISHED'}
    assert stack.active_uid == uid
    np.testing.assert_array_equal(pixels(stack.entries[uid].image), authored)
    np.testing.assert_array_equal(read(False, []), expected)
    np.testing.assert_allclose(read(True, []), expected, atol=1e-4, rtol=0)
    assert bpy.ops.paint.native_record(action='TOGGLE', index=0) == {'FINISHED'}
    assert not np.any(read(False, []))
    assert bpy.ops.paint.native_record(action='TOGGLE', index=0) == {'FINISHED'}
    np.testing.assert_array_equal(pixels(stack.entries[uid].image), authored)
    np.testing.assert_array_equal(read(False, []), expected)
    np.testing.assert_allclose(read(True, []), expected, atol=1e-4, rtol=0)
    print("PASS recorded stroke, cache recovery and exact replay", "reopen" if reopen else "initial", flush=True)


def run():
    if not bpy.app.background:
        import gpu
        print("DEVICE", gpu.platform.backend_type_get(), gpu.platform.renderer_get(), flush=True)
    if '--checkpoint' in sys.argv:
        stroke_recovery(Path(sys.argv[sys.argv.index('--checkpoint') + 1]), '--reopen' in sys.argv)
        return
    stroke_recovery(None)
    compare(131, 3, 2)
    if '--teardown' in sys.argv:
        return
    if not bpy.app.background:
        compare(2048, 8, 3)
        if '--resident-only' not in sys.argv:
            compare(2048, 20, 3)


def foreground():
    try:
        run()
    except Exception:
        traceback.print_exc()
    bpy.ops.wm.quit_blender()


if bpy.app.background:
    run()
else:
    bpy.context.preferences.view.show_splash = False
    bpy.app.timers.register(foreground, first_interval=1)
