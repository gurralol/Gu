# SPDX-License-Identifier: GPL-2.0-or-later
"""Run background for CPU fallback or foreground for Vulkan/GL parity and transfer timings."""
import sys
import time
import traceback
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from steel_test import pixels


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
    stack.entries[0].opacity = .37
    np.testing.assert_array_equal(read(True, []), read(False, []))
    np.testing.assert_array_equal(pixels(image), saved)
    print("PASS dense and unsupported stack", size, layers, flush=True)


def run():
    if not bpy.app.background:
        import gpu
        print("DEVICE", gpu.platform.backend_type_get(), gpu.platform.renderer_get(), flush=True)
    compare(131, 3, 2)
    if not bpy.app.background:
        compare(2048, 8, 3)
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
