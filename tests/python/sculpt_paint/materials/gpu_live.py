# SPDX-License-Identifier: GPL-2.0-or-later
"""Run in foreground Blender with a compute-capable GPU and checkout scripts."""
from pathlib import Path
import sys
import traceback
from unittest.mock import patch

import bpy
import gpu
import numpy as np
from bl_operators import material_eval as cpu, material_gpu, material_recipe, material_stack_v2 as v2

sys.path.insert(0, str(Path(__file__).parent))
from evaluation_test import write_alpha


def fixture():
    stack = bpy.context.object.active_material.paint_stack
    size = stack.resolution = 259
    assert bpy.ops.material.paint_stack_setup(editable=True) == {'FINISHED'}
    rng = np.random.default_rng(5501)
    for index, blend in enumerate(material_gpu.MODES):
        if index:
            assert bpy.ops.material.paint_layer_add() == {'FINISHED'}
        layer = stack.active
        layer.color = rng.random(3)
        layer.height = rng.uniform(-1, 1)
        layer.metallic, layer.roughness, layer.opacity = rng.random(3)
        layer.lock_metallic = index == 0
        layer.clip = bool(index % 2)
        write_alpha(layer.coverage, rng.random((size, size)))
        assert bpy.ops.material.paint_layer_mask() == {'FINISHED'}
        write_alpha(layer.mask, rng.random((size, size)))
        layer.invert_mask = bool(index % 2)
        layer.color_settings.pattern = ('NONE', 'STRIPES', 'WEAVE', 'DOTS', 'CHECKER', 'NONE')[index]
        layer.height_settings.pattern_source = 'color'
        layer.height_settings.invert_pattern = True
        for role in cpu.CHANNELS:
            settings = getattr(layer, role + "_settings")
            settings.blend = blend
            settings.use_pattern_as_mask = index == 3
    return stack


def compare(stack):
    cache = cpu.Cache(cpu_bytes=0, gpu_bytes=64*1024**2)
    inputs = cpu._Inputs(stack, None, 1001, cache=cache, backend='AUTO')
    engine = inputs.gpu
    layers, images = cpu._extract(inputs, 'color', 1)
    assert not engine.eligible(layers[:4], images, (256, 256, 3))
    assert not engine.eligible(layers, images, (128, 128, 3))
    assert engine.eligible(layers, images, (256, 256, 3))
    peak = 0.
    for role in cpu.CHANNELS:
        for base in (None, .4):
            actual = cpu.evaluate(stack, role, base=base, cache=cache, backend='GPU')
            expected = cpu.evaluate(stack, role, base=base)
            assert cache.stats.dispatches == 4, cache.stats
            for rendered, reference in zip(actual, expected):
                peak = max(peak, np.max(np.abs(rendered-reference)))
                np.testing.assert_allclose(rendered, reference, rtol=0, atol=1e-5, err_msg=role)
    print("Maximum kernel error", peak)
    cpu.evaluate(stack, 'color', cache=cache, backend='GPU')
    assert cache.stats.uploaded == 0, cache.stats
    layer = stack.active
    values = np.empty(len(layer.coverage.pixels), np.float32)
    layer.coverage.pixels.foreach_get(values)
    values[3] = 1 - values[3]
    layer.coverage.pixels.foreach_set(values)
    layer.coverage.update()
    cpu.evaluate(stack, 'color', cache=cache, backend='GPU')
    assert cache.stats.uploads == 1, cache.stats
    print("One edited block", cache.stats, "retained", cache.gpu.used)
    material_recipe.bind_maps(bpy.context, stack, ('CURVATURE',))
    effect = v2.add_effect(layer, "Wear", map_role='CURVATURE', noise=.31)
    for width in (.042, 0.):
        effect.width = width
        for inverse in (False, True):
            effect.invert = inverse
            expected = cpu.effective_mask(stack, layer)
            actual = cpu.effective_mask(stack, layer, backend='GPU')
            np.testing.assert_allclose(actual, expected, rtol=0, atol=1e-5)
    cache.clear()


def faults(stack):
    reference = cpu.evaluate_all(stack)
    cache = cpu.Cache()
    original = material_gpu.Engine._dispatch
    with patch.object(material_gpu, "engine", return_value=None):
        on_cpu = cpu.evaluate(stack, 'height', backend='GPU')
    for actual, expected in zip(on_cpu, reference['height']):
        np.testing.assert_array_equal(actual, expected)

    def small_batches(engine, code, size, *args):
        if size[0] > 132:
            raise MemoryError("Simulated small device")
        return original(engine, code, size, *args)

    with patch.object(material_gpu.Engine, "_dispatch", small_batches):
        recovered = cpu.evaluate(stack, 'height', backend='GPU', cache=cache)
    assert cache.stats.retries > 0 and not cache.stats.fallbacks
    for actual, expected in zip(recovered, reference['height']):
        np.testing.assert_allclose(actual, expected, rtol=0, atol=1e-5)
    cache.clear()

    def lost(engine, *args):
        if engine.stats.dispatches >= 2:
            raise RuntimeError("Simulated device loss")
        return original(engine, *args)

    with patch.object(material_gpu.Engine, "_dispatch", lost):
        restored = cpu.evaluate_all(stack, backend='AUTO', cache=cache)
    assert cache.stats.dispatches == 2 and cache.stats.fallbacks == 1
    assert cache.last_fallback == "Simulated device loss" and cache.gpu.used == 0
    for role in reference:
        for actual, expected in zip(restored[role], reference[role]):
            np.testing.assert_array_equal(actual, expected)
    print("PASS unavailable device, smaller batches and complete CPU replay after simulated device loss")


def check():
    try:
        print(gpu.platform.backend_type_get(), gpu.platform.renderer_get(), gpu.platform.version_get())
        stack = fixture()
        compare(stack)
        faults(stack)
        print("PASS material compute", flush=True)
    except Exception:
        traceback.print_exc()
    finally:
        bpy.ops.wm.quit_blender()


bpy.app.timers.register(check, first_interval=1)
