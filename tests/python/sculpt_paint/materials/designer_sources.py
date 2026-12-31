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
        if isinstance(value, np.ndarray):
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
    def test_examples(self):
        import bpy
        for family, spec in material_examples.TINY.items():
            graph = material_examples.tiny(family)
            try:
                self.assertEqual(len(graph.nodes), len(spec))
                self.assertEqual(len(graph.links), 1+sum(len(row[2]) for row in spec[1:]))
                self.assertTrue(all(link.is_valid for link in graph.links))
            finally:
                bpy.data.node_groups.remove(graph)


if __name__ == '__main__':
    if not unittest.main(argv=[__file__], exit=False).result.wasSuccessful():
        raise AssertionError("Material Designer source tests failed")
