# SPDX-License-Identifier: GPL-2.0-or-later
"""Native generator input, isolation and output checks in Blender."""
import bpy
import numpy as np
from bl_operators import material_eval as ev, material_recipe as recipe, material_generators as gen
from bl_operators import material_stack_v2 as v2


def signal(stack):
    return ev.effective_mask(stack, stack.active)


def test_interface():
    recipe.apply_base(bpy.context, resolution=64)
    mat = gen.make(bpy.context, "generator", "offline-generator-001")
    stack = mat.paint_stack
    layer = stack.active
    assert gen.roles('generator', 'EDGE') == ('CURVATURE',)
    assert gen.GENERATORS['EDGE'].outputs == ('mask',)
    before = signal(stack)
    assert before.max() > .5 and before.min() == 0
    layer.effects[0].invert = True
    flipped = signal(stack)
    assert np.any(flipped != before)
    layer.effects[0].invert = False
    layer.fill = False
    layer.coverage.pixels[3] = 1
    assert np.array_equal(before, signal(stack)) and not ev.evaluate(stack, 'metallic')[1].any()
    stack.maps['CURVATURE'].stale = True
    assert 'rebake' in next(v2.issues(stack))
    gen.bind(bpy.context, stack, ('CURVATURE',))
    assert layer.coverage.pixels[3] == 1 and not list(v2.issues(stack))
    assert np.array_equal(before, signal(stack))
    print("PASS mask input binding, stale diagnostics and paint isolation")


if __name__ == '__main__':
    test_interface()


def test_primitives():
    from mathutils import Matrix
    from bl_operators.material_eval import _Inputs
    stack = bpy.context.object.active_material.paint_stack
    gen.bind(bpy.context, stack, ('NORMAL', 'POSITION', 'CAVITY'))
    layer = stack.active
    effect = layer.effects[0]
    samples = gen.Samples(_Inputs(stack, bpy.context.object, 1001), effect)
    for i in range(1, 7):
        name = f"offline-generator-{i:03d}"
        effect.generator = gen.PRESETS[name]
        ref = signal(stack)
        assert np.isfinite(ref).all() and ref.min() >= 0 and ref.max() <= 1
        np.testing.assert_array_equal(ref, signal(stack))
    normals = np.array([[[0., 0., 1.], [1., 0., 0.]]], np.float32)
    np.testing.assert_array_equal(gen.directional(normals, (0, 0, 1)), [[1, 0]])
    np.testing.assert_array_equal(gen.directional(normals, (1, 0, 0), Matrix.Diagonal((-2., 1., 4., 1.))), [[0, -1]])
    assert gen.slope(samples).max() == 1 and gen.elevation(samples).max() > .99
    samples.fields['MATERIAL_ID'] = np.array([[[4.], [5.]]], np.float32)
    effect.selection = 5
    np.testing.assert_array_equal(gen.selection(samples), [[0, 1]])
    samples.fields['THICKNESS'] = np.array([[[.1], [.2]]], np.float32)
    np.testing.assert_allclose(gen.GENERATORS['THICKNESS'].sample(samples), [[.1, .2]])
    print('PASS analytic slope, position, exact material ID, thickness and seeded primitives')


if __name__ == '__main__':
    test_primitives()


def test_wear():
    from bl_operators.material_eval import _Inputs
    stack = gen.make(bpy.context, 'smart', 'offline-smart-002', insert=False, resolution=128).paint_stack
    assert len(stack.layers) == 4 and len(stack.groups) == 1
    assert len(set(gen.roles('smart', 'offline-smart-002'))) == 2
    inputs = _Inputs(stack, bpy.context.object, 1001)
    g = gen.Samples(inputs, stack.active.effects[0])
    g.fields['CURVATURE'] = np.full((128,128,4), .1, np.float32)
    inside = gen.chips(g)
    g.fields['CURVATURE'][:, :, 0] = .9
    outside = gen.chips(g)
    assert np.all(outside > inside)
    dirt = ev.effective_mask(stack, stack.layers[2])
    series = []
    for amount in (0., .45, 1.):
        stack.active.effects[0].strength = amount
        recipe.sync_effects(stack.active)
        series.append(signal(stack))
        import sys
        if '--' in sys.argv:
            from pathlib import Path
            rgba = np.ones((128,128,4), np.float32)
            rgba[..., :3] = ev.evaluate(stack, 'color')[0]
            image = bpy.data.images.new("Brass", 128, 128, float_buffer=True)
            image.pixels.foreach_set(rgba.ravel())
            image.update()
            image.save_render(str(Path(sys.argv[-1]) / f"brass-{amount}.png"))
            bpy.data.images.remove(image)
    assert series[2].max() > .5 and series[0].max() == 0
    np.testing.assert_allclose(series[1], series[2]*.45, atol=1e-6)
    np.testing.assert_array_equal(dirt, ev.effective_mask(stack, stack.layers[2]))
    assert np.max(gen.scratches(g)) > .6
    print('PASS independent oxide, edge wear, cavity and scratch controls')


if __name__ == '__main__':
    test_wear()


def test_gravity():
    from math import pi
    obj = bpy.context.object
    stack = gen.make(bpy.context, 'smart', 'offline-smart-004', insert=False, resolution=64).paint_stack
    for name in ('DUST', 'SNOW', 'RUNOFF', 'MUD', 'MOSS'):
        effect = stack.active.effects[0]
        effect.generator = name
        effect.threshold = gen.GENERATORS[name].threshold
        before = signal(stack)
        obj.rotation_euler.x = pi/2
        bpy.context.view_layer.update()
        assert np.max(np.abs(signal(stack) - before)) > .01, name
        effect.world = False
        np.testing.assert_allclose(before, signal(stack), atol=1e-5)
        effect.world = True
        obj.rotation_euler.x = 0
        bpy.context.view_layer.update()
    assert not stack.maps.get('AO')
    gen.bind(bpy.context, stack, ('AO',))
    assert np.isfinite(signal(stack)).all()
    print('PASS five world-relative masks, object lock, optional occlusion')


if __name__ == '__main__':
    test_gravity()


def test_catalog():
    source = bpy.context.scene.surface_pattern
    source.kind, source.seed, source.size, source.angle = 'PORES', 97, .21, .5
    stack = bpy.context.object.active_material.paint_stack
    stack.active.effects.clear()
    effect = gen.from_surface(stack.active, source)
    previous = signal(stack)
    source.seed = 281
    np.testing.assert_array_equal(signal(stack), previous)
    assert effect.seed == 97
    effect.angle = .35
    assert np.abs(signal(stack) - previous).max() > .1
    for name in ('PORES', 'RIDGES', 'VEINS', 'SKIN', 'WEAVE', 'WOOD'):
        effect.generator = name
        assert np.ptp(signal(stack)) > .1, name
    for i in range(1, 7):
        stack = gen.make(bpy.context, 'smart', f"offline-smart-{i:03d}", insert=False, resolution=64).paint_stack
        assert not list(v2.issues(stack))
        assert np.ptp(ev.evaluate(stack, 'color')[0]) > .05
        stack = gen.make(bpy.context, 'mask', f"offline-mask-{i:03d}").paint_stack
        assert np.isfinite(signal(stack)).all()
    print("PASS six smart materials, six masks and independent surface parameters")


if __name__ == '__main__':
    test_catalog()
