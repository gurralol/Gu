# SPDX-License-Identifier: GPL-2.0-or-later
"""Direct CPU reference tests. Run with factory Blender or its bundled Python."""
from pathlib import Path
import sys
import types
import unittest

import numpy as np


if 'bpy' not in sys.modules and 'bl_operators' not in sys.modules:
    # Load pure operation modules in isolation from Blender's startup registration.
    package = sys.modules['bl_operators'] = types.ModuleType('bl_operators')
    package.__path__ = [str(Path(__file__).resolve().parents[4] / "scripts/startup/bl_operators")]

from bl_operators import material_sources as sources, material_examples
from bl_operators.material_nodes import Context, OPERATIONS, COMPONENTS


def apply(ctx, key, **values):
    op = OPERATIONS[key]
    params = {name: values.pop(name, p.default) for name, p in op.params.items()}
    inputs = {}
    for name, (kind, default) in op.inputs.items():
        value = values.pop(name, default)
        if value is None or isinstance(value, np.ndarray):
            inputs[name] = value
        else:
            inputs[name] = sources.constant(ctx, value)
    assert not values, values
    result = op.fn(ctx, inputs, params)
    assert set(result) == set(op.outputs)
    for name, kind in op.outputs.items():
        data = result[name]
        assert data.shape == (ctx.height, ctx.width, COMPONENTS[kind]), (key, name, data.shape)
        assert data.dtype == (np.uint32 if kind == 'ID' else np.float32), (key, name, data.dtype)
        assert np.isfinite(data).all()
    return result


def demo(family, ctx):
    output, *rows = material_examples.TINY[family]
    nodes = []
    for key, values, links in rows:
        images = {name: nodes[i][socket] for name, (i, socket) in links.items()}
        nodes.append(apply(ctx, key, **values, **images))
    return nodes[-1][output[0]]


class TestSources(unittest.TestCase):
    def setUp(self):
        self.ctx = Context(9, 5, size=1.8)

    def test_constants_maps_and_image(self):
        ctx = self.ctx
        np.testing.assert_array_equal(apply(ctx, 'CONSTANT', Value=-12.)['Value'], -12)
        image = apply(ctx, 'COLOR', R=2., G=-.25, A=.5)['Color']
        rich = Context(9, 5, maps={'AO': image}, source=image, image=image)
        for key in ('MESH_MAP', 'IMAGE', 'SOURCE'):
            with self.assertRaises(ValueError):
                apply(ctx, key)
            np.testing.assert_array_equal(apply(rich, key)['Color'], image)
        np.testing.assert_array_equal(apply(rich, 'MESH_MAP')['Value'], 2.)
        ids = np.array([[[1., 0., 0., 1.], [0., 1., 0., 1.]]], np.float32)
        resized = apply(Context(8, 2, maps={'OBJECT_ID': ids}), 'MESH_MAP', Role='OBJECT_ID')
        np.testing.assert_array_equal(resized['Value'][0, :, 0], [1]*4+[0]*4)
        np.testing.assert_array_equal(apply(Context(1, 1, image=ids), 'IMAGE')['Color'][0, 0],
                                      [.5, .5, 0., 1.])
        for value in (np.nan, np.inf, -np.inf):
            with self.assertRaisesRegex(ValueError, "finite"):
                apply(ctx, 'CONSTANT', Value=value)
        with self.assertRaisesRegex(ValueError, "finite"):
            apply(Context(1, 1, image=np.full((1, 1, 4), np.nan)), 'IMAGE')

    def test_centers(self):
        ctx = self.ctx
        positions = apply(ctx, 'COORDINATES')['Position']
        np.testing.assert_allclose(positions[-1, -1], [1.7, .9, 0.])
        np.testing.assert_allclose(apply(ctx, 'UV')['UV'][0, 0], [.5/9, .1, 0.])
        np.testing.assert_allclose(apply(ctx, 'COORDINATES', Space='PIXEL')['Position'][-1, -1], [8.5, 4.5, 0.])
        radial = demo('Math', ctx)
        self.assertEqual(radial[2, 4, 0], 1.)
        np.testing.assert_allclose(radial[:, 0], radial[:, -1], atol=1e-6)

    def test_math(self):
        ctx = self.ctx
        for op in ('DIVIDE', 'MODULO'):
            with self.assertRaisesRegex(ValueError, "nonzero"):
                apply(ctx, 'MATH', A=1., B=0., Operation=op)
        with self.assertRaises(ValueError):
            apply(ctx, 'MATH', A=-1., Operation='SQRT')
        with self.assertRaises(ValueError):
            apply(ctx, 'REMAP', FromMin=1.)
        np.testing.assert_array_equal(apply(ctx, 'MATH', A=-.25, Operation='FRACT')['Value'], .75)
        np.testing.assert_array_equal(apply(ctx, 'SWITCH', Switch=True)['Value'], 1.)
        np.testing.assert_array_equal(apply(ctx, 'COMPARE', A=.8)['Mask'], 1.)
        np.testing.assert_array_equal(apply(ctx, 'CLAMP', Value=-4.)['Value'], 0.)
        np.testing.assert_array_equal(apply(ctx, 'VECTOR_MATH', Operation='NORMALIZE')['Vector'], 0.)
        cross = apply(ctx, 'VECTOR_MATH', A=(1, 0, 0), B=(0, 1, 0), Operation='CROSS')
        np.testing.assert_array_equal(cross['Vector'][1, 0], [0., 0., 1.])


class TestShapes(unittest.TestCase):
    def test_primitives(self):
        ctx = Context(99, 71)
        for shape in OPERATIONS['SHAPE'].params['Shape'].choices:
            result = apply(ctx, 'SHAPE', Shape=shape, Rotation=15., Radius=.1)
            self.assertLess(result['Distance'][35, 49, 0], 0.)
            self.assertEqual(result['Mask'][35, 49, 0], 1.)
            self.assertEqual(result['Mask'][0, 0, 0], 0.)
        dot = apply(ctx, 'SHAPE', Shape='ELLIPSE', CenterX=0.)['Mask']
        np.testing.assert_array_equal(dot[:, -1], dot[:, 0])
        radius = apply(ctx, 'SHAPE', Width=.65, Height=.65, Radius=.2)['Mask']
        self.assertEqual(radius[13, 18, 0], 0.)
        cut = demo('Shapes', ctx)
        self.assertEqual(cut[35, 49, 0], 0.)
        self.assertEqual(cut.max(), 1.)

    def test_edges(self):
        for size in (256, 4096):
            ctx = Context(size, size)
            for feather in (1., 5.):
                circle = apply(ctx, 'SHAPE', Width=.5+1/size, Feather=feather)
                edge = circle['Mask'][size//2, :, 0]
                self.assertAlmostEqual(edge[3*size//4], .5)
                self.assertEqual(np.count_nonzero((edge > 0) & (edge < 1)), 2*int(feather))
                del circle, edge
        with self.assertRaisesRegex(ValueError, "budget"):
            apply(Context(80, 80, budget=1024), 'SHAPE')

    def test_combine(self):
        ctx = Context(3, 3)
        for mode, answer in [('UNION', -.1), ('INTERSECTION', .3), ('DIFFERENCE', -.1)]:
            data = apply(ctx, 'SDF', A=-.1, B=.3, Operation=mode)
            np.testing.assert_allclose(data['Distance'], answer)


@unittest.skipUnless('bpy' in sys.modules, "Blender graph registration")
class TestRegistered(unittest.TestCase):
    def test_control_visibility(self):
        import bpy
        from bl_operators import material_designer as md
        graph = md.new()
        try:
            shape = md.add(graph, 'SHAPE', Radius=.125)
            for form, expected in {
                    'RECTANGLE': {'Radius'}, 'CAPSULE': set(), 'ELLIPSE': set(),
                    'POLYGON': {'Sides'}, 'STAR': {'Sides', 'Inner'}}.items():
                shape.p_Shape = form
                visible = {key for key in ('Sides', 'Inner', 'Radius') if md._show_parameter(shape, key)}
                self.assertEqual(visible, expected, form)
            shape.p_Shape = 'RECTANGLE'
            self.assertEqual(shape.p_Radius, .125)
            compare = md.add(graph, 'COMPARE')
            for operation in OPERATIONS['COMPARE'].params['Operation'].choices:
                compare.p_Operation = operation
                self.assertEqual(md._show_parameter(compare, 'Tolerance'), operation in {'EQUAL', 'NOT_EQUAL'})
        finally:
            bpy.data.node_groups.remove(graph)

    def test_examples(self):
        import bpy
        for family, spec in material_examples.TINY.items():
            graph = material_examples.tiny(family)
            try:
                self.assertEqual(len(graph.nodes), len(spec))
                self.assertEqual(len(graph.links), 1+sum(len(row[2]) for row in spec[1:]))
                self.assertTrue(all(link.is_valid for link in graph.links))
                from bl_operators import material_designer as md
                actual = md.evaluate(graph, 129, 83, seed=17)[spec[0][1]]
                np.testing.assert_allclose(actual, demo(family, Context(129, 83, seed=17)), atol=1e-5,
                                           err_msg=family)
            finally:
                bpy.data.node_groups.remove(graph)


class TestTransforms(unittest.TestCase):
    def setUp(self):
        self.ctx = Context(63, 23)
        self.image = np.random.default_rng(42).random((23, 63, 4), dtype=np.float32)

    def test_roundtrip(self):
        image = self.image
        for key in ('TRANSFORM', 'CROP'):
            result = apply(self.ctx, key, Color=image)['Color']
            np.testing.assert_allclose(result, image, atol=1e-5)
        for axis in ('X', 'Y', 'BOTH'):
            result = apply(self.ctx, 'MIRROR', Axis=axis, Color=image)
            restored = apply(self.ctx, 'MIRROR', Axis=axis, **result)
            np.testing.assert_array_equal(restored['Color'], image)
        split = apply(self.ctx, 'SPLIT', Color=image)
        np.testing.assert_array_equal(apply(self.ctx, 'COMBINE', **split)['Color'], image)
        rotated = apply(self.ctx, 'TRANSFORM', Color=image, Rotation=180.)
        np.testing.assert_allclose(rotated['Color'], image[::-1, ::-1], atol=1e-5)
        with self.assertRaises(ValueError):
            apply(self.ctx, 'TRANSFORM', ScaleX=0.)
        with self.assertRaises(ValueError):
            apply(self.ctx, 'CROP', Left=.75, Right=.6)

    def test_wrap(self):
        shifted = apply(self.ctx, 'TRANSFORM', Color=self.image, OffsetX=1/63)
        np.testing.assert_allclose(shifted['Color'], np.roll(self.image, 1, axis=1), atol=1e-5)
        shifted = apply(Context(63, 23, wrap=False), 'TRANSFORM', Color=self.image, OffsetX=1/63)
        np.testing.assert_allclose(shifted['Color'][:, 0], self.image[:, 0], atol=1e-5)
        result = demo('Transform', Context(125, 75))
        np.testing.assert_allclose(result, np.roll(result, 25, axis=1), atol=2e-5)

    def test_polar(self):
        ctx = Context(256, 256, wrap=False)
        ramp = np.zeros((256, 256, 4), np.float32)
        ramp[..., :2] = ctx.uv()
        polar = apply(ctx, 'POLAR', Mode='UNWRAP', Color=ramp)
        actual = apply(ctx, 'POLAR', Mode='WRAP', **polar)['Color']
        radius = np.linalg.norm(ctx.uv()-.5, axis=2)
        mask = (radius > .01) & (radius < .48)
        np.testing.assert_allclose(actual[mask], ramp[mask], atol=.007)

    def test_alpha(self):
        a, b = (1., 0., 0., .5), (0., 1., 0., .5)
        value = apply(self.ctx, 'ALPHA', A=a, B=b)['Color']
        np.testing.assert_allclose(value[0, 0], [1/3, 2/3, 0., .75])
        zero = (0., 0., 0., 0.)
        for mode in OPERATIONS['BLEND'].params['Mode'].choices:
            value = apply(self.ctx, 'BLEND', A=zero, B=b, Mode=mode)['Color']
            np.testing.assert_array_equal(value[0, 0], b)
            value = apply(self.ctx, 'BLEND', A=zero, B=zero, Mode=mode)['Color']
            np.testing.assert_array_equal(value, 0.)
        hdr = apply(self.ctx, 'BLEND', A=(2., 2., 2., 1.), B=(1., 1., 1., 1.), Mode='ADD')
        np.testing.assert_array_equal(hdr['Color'][0, 0], (3., 3., 3., 1.))


class TestNoise(unittest.TestCase):
    def test_seed_and_stripes(self):
        for op in ('NOISE', 'FRACTAL', 'CLOUDS', 'DIRECTIONAL', 'GRUNGE', 'CELLS', 'PATTERN'):
            a = apply(Context(113, 73), op, Seed=19)
            small = apply(Context(113, 73, budget=180000, seed=10), op, Seed=9)
            for key, data in a.items():
                np.testing.assert_array_equal(data, small[key])
            b = apply(Context(113, 73, seed=20), op)
            self.assertGreater(np.abs(a['Height']-b['Height']).mean(), .01, op)
        with self.assertRaisesRegex(ValueError, "budget"):
            apply(Context(256, 256, budget=2000), 'CELLS')

    def test_three_repeats(self):
        from bl_operators.material_noise import gradient, _cells
        coords = Context(128, 128).uv()
        u, v = coords[..., 0], coords[..., 1]
        for func in (lambda x, y: (gradient(x, y, 7, 7, 161),),
                     lambda x, y: _cells(x, y, 7, 161, .9)):
            reference = func(u, v)
            for j in range(-1, 2):
                for i in range(-1, 2):
                    for original, repeated in zip(reference, func(u+i, v+j)):
                        np.testing.assert_array_equal(original, repeated)
        for op in ('NOISE', 'FRACTAL', 'CLOUDS', 'DIRECTIONAL', 'GRUNGE'):
            field = apply(Context(256, 256, seed=17), op)['Height']
            seam = np.abs(field[:, 0]-field[:, -1]).mean()
            interior = np.abs(np.diff(field, axis=1)).mean()
            self.assertLess(seam, 2.5*interior, op)
        cell = apply(Context(32, 32), 'CELLS', Scale=4, Jitter=0.)
        np.testing.assert_array_equal(np.unique(cell['ID']), np.arange(1, 17))
        self.assertAlmostEqual(cell['Height'][4, 4, 0], np.hypot(.0625, .0625), places=5)

    @unittest.skipUnless('bpy' in sys.modules, "Paint layer adapter")
    def test_existing_motifs(self):
        from bl_operators.paint_stack import pattern_pixels
        for kind in ('STRIPES', 'WEAVE', 'DOTS', 'CHECKER'):
            settings = types.SimpleNamespace(pattern=kind, scale=7)
            expected = pattern_pixels(settings, (slice(0, 64), slice(0, 64)), 64, 1, 1001)
            actual = apply(Context(64, 64), 'PATTERN', Pattern=kind, Scale=7)['Height']
            np.testing.assert_allclose(actual, np.broadcast_to(expected, actual.shape), atol=1e-6)


class TestDistribution(unittest.TestCase):
    def test_cells(self):
        ctx = Context(96, 72)
        for key in ('BRICK', 'TILE_GENERATOR', 'WEAVE', 'SPLATTER'):
            result = apply(ctx, key, Columns=3, Rows=4)
            self.assertEqual(len(np.unique(result['ID'][result['ID'] > 0])), 12, key)
            empty = apply(ctx, key, Density=0.)
            np.testing.assert_array_equal(empty['ID'], 0)
            np.testing.assert_array_equal(empty['Height'], 0.)
        with self.assertRaisesRegex(ValueError, "Connect"):
            apply(ctx, 'TILE_SAMPLER')
        self.assertGreater(demo('Distribution', ctx).max(), .9)
        density = np.ones((72, 96, 1), np.float32)
        density[:, :48] = 0
        mask = np.ones_like(density)
        mask[:36] = 0
        data = apply(ctx, 'TILE_GENERATOR', Density=density, Mask=mask, Rows=2, Columns=2)
        np.testing.assert_array_equal(np.unique(data['ID']), [0, 4])
        brick = apply(ctx, 'BRICK', Columns=4, Rows=4)
        np.testing.assert_array_equal(brick['ID'][27, (0, 95), 0], [8, 8])
        clipped = apply(Context(96, 72, wrap=False), 'BRICK', Columns=4, Rows=4)
        self.assertEqual(clipped['ID'][27, 0, 0], 0)
        overlap = apply(ctx, 'TILE_GENERATOR', Columns=4, Rows=4, Shape='SCALE', Scale=1.38)
        # Sampling through the wrap should find the same foreground scale on both sides.
        self.assertEqual(overlap['ID'][0, 12, 0], 1)
        self.assertEqual(overlap['ID'][-1, 12, 0], 1)

    def test_overlap(self):
        from bl_operators.material_distribution import _grid
        ctx = Context(173, 113, seed=18)
        params = {name: p.default for name, p in OPERATIONS['SPLATTER'].params.items()}
        params.update(Scale=2., ScaleJitter=.15, Columns=5, Rows=7)
        data = {name: sources.constant(ctx, 1.) for name in ('Mask', 'Density')}
        for mode in ('RANDOM', 'ROW'):
            params['Order'] = mode
            a = _grid(ctx, data, params, 'SPLATTER')
            b = _grid(ctx, data, params, 'SPLATTER', reverse=True)
            small = _grid(Context(173, 113, seed=18, budget=400000), data, params, 'SPLATTER')
            for key, field in a.items():
                np.testing.assert_array_equal(field, b[key])
                np.testing.assert_array_equal(field, small[key])
        with self.assertRaisesRegex(ValueError, "budget"):
            apply(Context(128, 128, budget=1024), 'BRICK')


class TestTone(unittest.TestCase):
    def setUp(self):
        self.ctx = Context(5, 1)
        self.value = np.array([-.5, 0, .5, 1., 2.], np.float32).reshape(1, 5, 1)

    def test_histogram(self):
        ctx = self.ctx
        for mode in ('ORIGINAL', 'NORMALIZE', 'EQUALIZE'):
            flat = apply(ctx, 'HISTOGRAM', Value=2., Mode=mode)
            np.testing.assert_array_equal(flat['Value'], 2.)
            self.assertEqual(flat['Histogram'].max(), 1.)
        data = apply(ctx, 'HISTOGRAM', Value=self.value, Bins=64)
        np.testing.assert_array_equal(data['Value'].ravel(), [0., .25, .5, .75, 1.])
        field = np.random.default_rng(42).random((300, 204, 1), dtype=np.float32)
        normal = apply(Context(204, 300), 'HISTOGRAM', Value=field)
        small = apply(Context(204, 300, budget=600000), 'HISTOGRAM', Value=field)
        for key in normal:
            np.testing.assert_array_equal(normal[key], small[key])
        with self.assertRaisesRegex(ValueError, "full image"):
            apply(Context(512, 512, budget=1024), 'HISTOGRAM')

    def test_tone(self):
        for mode in ('SMOOTH', 'LINEAR'):
            value = apply(self.ctx, 'CURVES', Value=self.value, Interpolation=mode)
            np.testing.assert_array_equal(value['Value'], self.value)
        for op, kwargs, expected in (
                ('LEVELS', dict(Gamma=2., OutWhite=2.), [0., 0., np.sqrt(2.), 2., 2.]),
                ('SCAN', dict(Width=0.), [0., 0., 1., 1., 1.]),
                ('RANGE_SELECT', dict(Width=0., Low=0., High=1.), [0., 1., 1., 1., 0.])):
            result = apply(self.ctx, op, Value=self.value, **kwargs)
            np.testing.assert_allclose(result['Value'].ravel(), expected)
        with self.assertRaises(ValueError):
            apply(self.ctx, 'LEVELS', InBlack=1.)
        with self.assertRaises(ValueError):
            apply(self.ctx, 'RANGE_SELECT', Low=.9)

    def test_color(self):
        value = apply(self.ctx, 'GRADIENT_MAP', Value=self.value, Mid=(.1, .2, .4, .75), High=(3., 1., 1., .5))
        np.testing.assert_allclose(value['Color'][0, 2], [.1, .2, .4, .75])
        changed = apply(self.ctx, 'COLOR_ADJUST', **value, Exposure=1.)
        np.testing.assert_array_equal(changed['Color'][0, -1], [6., 2., 2., .5])
        palette = apply(self.ctx, 'PALETTE', **value, Count=2)
        np.testing.assert_array_equal(palette['Color'][0, 2], [0., 0., 0., .75])
        np.testing.assert_array_equal(palette['Color'][0, -1], [1., 1., 1., .5])
        np.testing.assert_array_equal(value['Color'][0, -1], [3., 1., 1., .5])
        gray = apply(self.ctx, 'COLOR_ADJUST', **value, Saturation=0.)['Color']
        np.testing.assert_allclose(gray[..., 0], gray[..., 1], atol=1e-6)


if __name__ == '__main__':
    if not unittest.main(argv=[__file__], exit=False).result.wasSuccessful():
        raise AssertionError("Material Designer source tests failed")
