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


def test_crease_masks():
    """Unfold a recessed floor, wall and rim. No bake setup or preset is needed."""
    from pathlib import Path
    import tempfile
    from bl_operators import material_anchors, material_bake, material_view, paint_maps
    bpy.ops.wm.read_factory_settings()
    ctx = bpy.context
    obj = ctx.object
    mat = obj.active_material
    mesh = bpy.data.meshes.new("Recess")
    obj.data = mesh
    mesh.materials.append(mat)
    verts = [(x, y, z) for y, z in ((0, 0), (64, 0), (64, 32), (96, 32)) for x in (0, 128)]
    faces = [(i, i+1, i+3, i+2) for i in (0, 2, 4)]
    mesh.from_pydata(verts, [], faces)
    uv = mesh.uv_layers.new()
    for loop in mesh.loops:
        x, y, z = verts[loop.vertex_index]
        uv.uv[loop.index].vector = x/128, (y+z)/128
    mesh.update()
    ctx.view_layer.update()
    stack = mat.paint_stack
    stack.resolution = 128
    assert bpy.ops.material.paint_stack_setup(editable=True) == {'FINISHED'}
    layer = stack.active
    layer.fill = True
    layer.color_settings.pattern = 'GRAIN'
    layer.height_settings.pattern_source = 'color'
    layer.height = .2
    settings = ctx.scene.material_bake
    settings.radius = 24
    settings.curvature_source = 'NORMAL'
    assert not stack.maps
    uv.name = "Renamed"
    assert not bpy.ops.material.paint_generator.poll()
    assert not stack.maps and not layer.effects
    uv.name = stack.uv_map
    assert bpy.ops.material.paint_generator(generator='RECESS') == {'FINISHED'}
    assert settings.radius == 24 and settings.curvature_source == 'NORMAL'
    effect = layer.effects[0]
    assert effect.crease_radius == 6 and list(stack.maps.keys()) == ['CAVITY']
    raw = paint_maps.map_values(stack, 'CAVITY')
    # A white island beside a gutter should stay white under bilinear filtering.
    island = np.zeros((16, 16, 4), np.float32)
    island[3:12, 3:12] = 1
    for channel in ('bake:CAVITY', 'crease:test', 'effect:test', 'MASK'):
        pixels = material_view.viewport_pixels(island, channel, [island[..., 3] > 0])
        assert pixels[2:13, 2:13].min() == 1
        assert not island[2].any()
    small = signal(stack)
    assert small[63].min() == 1 and small[66].min() == 1
    assert not small[:58].any() and not small[70:].any()
    effect.crease_radius = 64
    wide_wall = signal(stack)
    np.testing.assert_allclose(wide_wall[64:96], wide_wall[32:64][::-1], atol=1e-6)
    assert wide_wall[95].min() == 1 and not wide_wall[96:].any()
    effect.crease_radius = 14
    wide = signal(stack)
    assert wide[74].min() == 1 and not wide[78:].any()
    view = material_view.preview(stack, 'crease:' + effect.uid, 1001)
    assert view[74, 64, 0] > 0 and not raw[74, 64, 0]
    np.testing.assert_array_equal(view, material_view.preview(stack, 'crease:' + effect.uid, 1001))
    effect.threshold, effect.width = 0, 1
    material_anchors.flush()
    node = next(n for n in mat.node_tree.nodes if n.get('paint_role') == 'effect_texture')
    np.testing.assert_allclose(ev._read(node.image, 128, 1001)[..., 3], signal(stack), atol=1e-6)
    for role in ('color', 'height'):
        alpha = ev.evaluate(stack, role)[1]
        assert not alpha[:50].any() and not alpha[78:].any() and alpha[63].min() > .99
    # Local radii never change the shared map or another effect.
    np.testing.assert_array_equal(raw, paint_maps.map_values(stack, 'CAVITY'))
    assert bpy.ops.material.paint_effect_edit(uid=effect.uid, action='COPY') == {'FINISHED'}
    first, second = layer.effects
    second.crease_radius = 2
    assert first.crease_radius == 14 and not signal(stack)[66:].any()
    assert bpy.ops.material.paint_effect_edit(uid=second.uid, action='RESET') == {'FINISHED'}
    assert layer.effects[1].crease_radius == 6 and layer.effects[0].crease_radius == 14
    for sign in (-1, 1):
        for i in range(4, 8):
            mesh.vertices[i].co.z = sign * 32
        mesh.update()
        ctx.view_layer.update()
        material_anchors.flush()
        # A geometry edit reverses the concavity. Both radii follow the mesh.
        assert bool(signal(stack)[63].max()) == (sign == 1)
        assert bool(paint_maps.map_values(stack, 'CAVITY')[63, 64, 0]) == (sign == 1)
    layer.effects.clear()
    assert bpy.ops.material.paint_generator(generator='EDGE_BREAK') == {'FINISHED'}
    effect = layer.effects[0]
    effect.crease_radius = 12
    noisy = signal(stack)
    effect.noise = 0
    clean = signal(stack)
    assert np.any(clean != noisy) and np.ptp(clean, axis=1).max() < 1e-5
    effect.size, effect.seed = .02, 392
    np.testing.assert_array_equal(clean, signal(stack))
    for amount in (0., .32, 1.):
        effect.noise, effect.width, effect.threshold = amount, 1, 0
        mask = signal(stack)
        assert not mask[:84].any() and not mask[108:].any()
        effect.invert = True
        np.testing.assert_allclose(signal(stack), 1-mask, atol=1e-6)
        effect.invert = False
    effect.noise = 0
    effect.threshold = .57
    effect.width = .09
    # Manual baking takes precedence until the artist switches to a local radius.
    for name in material_bake.MAPS:
        setattr(settings, material_bake.switch(name), name == 'CURVATURE')
    settings.curvature_source = 'GEOMETRY'
    settings.radius = 3
    assert material_bake.bake(ctx)['maps'] == 1
    manual = stack.maps['CURVATURE'].image
    original_bake = paint_maps.map_values(stack, 'CURVATURE')
    assert not signal(stack)[:93].any()
    stack.maps['CURVATURE'].stale = True
    gen.bind(ctx, stack, ('CURVATURE',))
    np.testing.assert_array_equal(clean, signal(stack))
    assert stack.maps['CURVATURE'].image == manual and stack.maps['CURVATURE'].stale
    stack.maps['CURVATURE'].stale = False
    effect.use_baked_map = False
    np.testing.assert_array_equal(clean, signal(stack))
    assert stack.maps['CURVATURE'].image == manual
    with tempfile.TemporaryDirectory() as directory:
        path = str(Path(directory) / "radius.blend")
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
        stack = bpy.context.object.active_material.paint_stack
        np.testing.assert_array_equal(clean, signal(stack))
        assert not stack.active.effects[0].use_baked_map
        assert stack.active.effects[0].crease_radius == 12
        ctx.scene.material_bake.radius = 64
        assert bpy.ops.material.recipe_rebake() == {'FINISHED'}
        np.testing.assert_array_equal(paint_maps.map_values(stack, 'CURVATURE'), original_bake)
        assert ctx.scene.material_bake.radius == 64
    print("PASS automatic crease maps, local radius, linked Height, flat protection, manual source and reopen")


if __name__ == '__main__':
    test_crease_masks()
