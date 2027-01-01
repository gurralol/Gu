# SPDX-License-Identifier: GPL-2.0-or-later
"""Material graph editing and evaluation contracts in a factory file."""
import unittest
import sys
import bpy
import numpy as np
from bl_operators import material_designer as md


def reference_fields(*args, **kwargs):
    from unittest.mock import patch
    with patch('bl_operators.material_graph.native_fields', return_value=None):
        return md.evaluate(*args, **kwargs)


class DesignerTest(unittest.TestCase):
    def setUp(self):
        self.tree = md.new()

    def tearDown(self):
        bpy.data.node_groups.remove(self.tree)

    def test_closed_float_interval(self):
        from bl_operators.material_parameters import checked
        node = md.add(self.tree, "COLOR", R=.12, G=.82)
        endpoint = md.expose(node, "R", name="Peak Roughness", minimum=.12, maximum=.82)
        self.assertAlmostEqual(checked(endpoint, .12), .12)
        self.assertAlmostEqual(checked(endpoint, .82), .82)
        for out in (.119, .821, float("nan")):
            with self.assertRaises(ValueError):
                checked(endpoint, out)

    def test_graph(self):
        t = self.tree
        md.activate(bpy.context, t)
        self.assertEqual(md.active(bpy.context), t)
        src = md.add(t, 'CONSTANT', Value=.3)
        sink = md.output(t, src, 0, 'Height')
        self.assertEqual(sink.channel, 'height')
        self.assertEqual(sink.inputs[0].links[0].from_node, src)
        self.assertAlmostEqual(src.p_Value, .3)
        self.assertTrue(t.use_fake_user)
        with self.assertRaises(KeyError):
            md.add(t, 'CONSTANT', Unknown=0.)
        self.assertEqual(len(t.nodes), 2)
        for key in md.OPERATIONS:
            md.add(t, key)


    def test_sockets(self):
        from bl_operators.material_graph import convert, connection
        t = self.tree
        colors = md.add(t, 'COLOR')
        value = md.add(t, 'CLAMP')
        md.link(t, colors, 0, value, 0)
        with self.assertRaisesRegex(ValueError, "Value needs Scalar"):
            connection(value.inputs[0])
        src = np.array([[[-1.], [2.]]], np.float32)
        np.testing.assert_array_equal(convert(src, 'SCALAR', 'MASK'), [[[0], [1]]])
        np.testing.assert_array_equal(convert(src, 'HEIGHT', 'COLOR'), [[[-1]*3+[1], [2]*3+[1]]])
        for a in md.COMPONENTS:
            for b in md.COMPONENTS:
                if a != b and (a in {'VECTOR', 'NORMAL', 'ID', 'MATERIAL', 'COLOR'} or
                               b in {'VECTOR', 'NORMAL', 'ID', 'MATERIAL'}):
                    with self.assertRaises(ValueError):
                        convert(src, a, b)
        md.output(t, colors, 0, 'color')
        self.assertEqual(md.outputs(t), {'color': 'COLOR'})


    def test_diamond(self):
        from bl_operators.material_stack_v2 import Request
        t = self.tree
        src = md.add(t, 'CONSTANT', Value=.4)
        one = md.add(t, 'MATH', Operation='MULTIPLY', B=2.)
        two = md.add(t, 'REMAP', ToMax=.5)
        end = md.add(t, 'MATH', Operation='ADD')
        for node in one, two:
            md.link(t, src, 0, node, 0)
        md.link(t, one, 0, end, 0)
        md.link(t, two, 0, end, 1)
        md.output(t, end, 0, 'height')
        unused = md.add(t, 'IMAGE')
        md.output(t, unused, 0, 'color')
        stats = {}
        values = md.evaluate(t, 31, 17, outputs='height', stats=stats)
        np.testing.assert_allclose(values['height'], .4*2 + .4*.5)
        self.assertEqual(stats[src.name], 1)
        self.assertNotIn(unused.name, stats)
        job = Request(t.session_uid, t.name, 0, 'height', 1001, 1, (2, 1, 7, 5), 'PREVIEW', 4)
        result = md.snapshot(t, job, 31, 17)
        self.assertEqual(result.channels['height'][0].shape, (4, 5, 1))
        self.assertIn(t.session_uid, result.dependencies)
        with self.assertRaisesRegex(ValueError, "Choose an image"):
            md.evaluate(t)
        md.link(t, end, 0, one, 0)
        with self.assertRaisesRegex(ValueError, "Cycle"):
            md.validate(t)

    def test_nested(self):
        parent = self.tree
        child = md.new()
        self.addCleanup(bpy.data.node_groups.remove, child)
        source = md.add(child, 'CONSTANT', Value=.7)
        md.output(child, source, 0, 'height')
        node = md.group(parent, child)
        md.output(parent, node, 'height', 'height')
        np.testing.assert_allclose(md.evaluate(parent)['height'], .7)
        group = md.group(child, parent)
        sink = next(n for n in child.nodes if n.bl_idname == md.OUTPUT)
        md.link(child, group, 0, sink, 0)
        with self.assertRaisesRegex(ValueError, "group cycle"):
            md.validate(parent)
        child.nodes.remove(group)


    def test_scale(self):
        from bl_operators.material_graph import resize
        t = self.tree
        src = md.add(t, 'COORDINATES')
        md.output(t, src, 0, 'position')
        pos = md.evaluate(t, 6, 3, size=3.)['position']
        np.testing.assert_allclose(pos[0, 0], (.25, .25, 0))
        np.testing.assert_allclose(pos[-1, -1], (2.75, 1.25, 0))
        t.sizing, t.width_px, t.height_px = 'ABSOLUTE', 1, 1
        np.testing.assert_allclose(md.evaluate(t, 7, 3, size=2.)['position'][1, 6], [1, 1, 0])
        t.sizing, t.scale = 'RELATIVE', -1
        np.testing.assert_allclose(md.evaluate(t, 4, 2, size=2., wrap=False)['position'][0, 0], [.5, .5, 0])
        arr = np.array([[[0.], [1.]]], np.float32)
        np.testing.assert_array_equal(resize(arr, 4, 1, True)[0, :, 0], [.25, .25, .75, .75])
        np.testing.assert_array_equal(resize(arr, 4, 1, True, True)[0, :, 0], [0, 0, 1, 1])
        for options in ({'width': 0}, {'height': -1}, {'size': 0}, {'budget': 1}):
            with self.assertRaises(ValueError):
                md.evaluate(t, **options)


    def test_native_program(self):
        import _bpy
        from unittest.mock import patch
        t = self.tree
        src = md.add(t, 'COORDINATES', Space='CENTERED')
        vector = md.add(t, 'VECTOR_MATH', Operation='NORMALIZE')
        md.link(t, src, 0, vector, 0)
        md.output(t, vector, 'Vector', 'axis')
        limits = md.add(t, 'REMAP', FromMin=.4, FromMax=.1, ToMin=.2, ToMax=.9)
        md.link(t, vector, 'Value', limits, 'Value')
        test = md.add(t, 'COMPARE', Operation='LESS', B=.4)
        md.link(t, limits, 0, test, 0)
        md.output(t, test, 0, 'mask')
        math = md.add(t, 'MATH', B=.37)
        md.link(t, limits, 0, math, 'A')
        md.output(t, math, 0, 'field')
        with patch.object(_bpy, '_material_program', wraps=_bpy._material_program) as run:
            for op in md.OPERATIONS['MATH'].params['Operation'].choices:
                math.p_Operation = op
                native = md.evaluate(t, 51, 37)
                reference = reference_fields(t, 51, 37)
                for key in native:
                    np.testing.assert_allclose(native[key], reference[key], atol=1e-6, err_msg=op)
            self.assertEqual(run.call_count, 15)
        from bl_operators.material_graph import Profile
        profiled = md.evaluate(t, 51, 37, profile=Profile())
        for key in native:
            np.testing.assert_array_equal(profiled[key], native[key])
        md.set_param(math, 'B', 0.)
        math.p_Operation = 'DIVIDE'
        with self.assertRaises(ValueError):
            md.evaluate(t)
        with self.assertRaises(ValueError):
            md.evaluate(t, 8, 8, budget=8*8*4)
        with self.assertRaises(ValueError):
            _bpy._material_program(4, 4, 4096, ((0, 0, 0, 0, 0., 0., 0., 0.),), ((0, 4),))

    def test_native_composition(self):
        import _bpy
        from unittest.mock import patch
        from bl_operators.material_graph import Profile
        t = self.tree
        src = md.add(t, 'SOURCE')
        split = md.add(t, 'SPLIT')
        md.link(t, src, 0, split, 0)
        flipped = md.add(t, 'COMBINE')
        for i, name in enumerate('BGRA'):
            md.link(t, split, name, flipped, i)
        mask = md.add(t, 'MASK_COMBINE', Opacity=.65)
        md.link(t, split, 'G', mask, 0)
        md.link(t, split, 'B', mask, 1)
        blend = md.add(t, 'BLEND', Opacity=.48)
        over = md.add(t, 'ALPHA', Opacity=.72)
        for node in (blend, over):
            md.link(t, src, 0, node, 'A')
            md.link(t, flipped, 0, node, 'B')
            md.link(t, mask, 0, node, 'Mask')
        md.output(t, blend, 0, 'color')
        md.output(t, over, 0, 'emission')
        md.output(t, mask, 0, 'opacity')
        data = np.random.default_rng(77).uniform(-.5, 1.5, (53, 65, 4)).astype('f')
        modes = md.OPERATIONS['MASK_COMBINE'].params['Mode'].choices
        for i, mode in enumerate(md.OPERATIONS['BLEND'].params['Mode'].choices):
            blend.p_Mode = mode
            mask.p_Mode = modes[i % len(modes)]
            ref = reference_fields(t, 65, 53, source=data)
            with patch.object(_bpy, '_material_program', wraps=_bpy._material_program) as run:
                actual = md.evaluate(t, 65, 53, source=data)
                self.assertEqual(run.call_count, 1)
            preview = md.evaluate(t, 65, 53, source=data, profile=Profile())
            for key in ref:
                np.testing.assert_allclose(actual[key], ref[key], atol=1e-6, rtol=0, err_msg=mode)
                np.testing.assert_array_equal(preview[key], actual[key])

    def test_native_bundles(self):
        import _bpy
        from unittest.mock import patch
        from bl_operators.material_graph import Profile
        t = self.tree
        a, b = [md.add(t, 'BUNDLE') for _ in range(2)]
        base = md.add(t, 'COLOR', R=.65, A=.3)
        top = md.add(t, 'COLOR', G=.9, A=.9)
        mask = md.add(t, 'NOISE')
        for node, color, height in ((a, base, -.25), (b, top, .2)):
            md.link(t, color, 0, node, 'Color')
            md.link(t, md.add(t, 'CONSTANT', Value=height), 0, node, 'Height')
        md.link(t, mask, 0, b, 'Roughness')
        md.link(t, base, 0, a, 'Emission')
        mix = md.add(t, 'HEIGHT_BLEND', Influence=1.6, Bias=-.1)
        md.link(t, a, 0, mix, 'Base')
        md.link(t, b, 0, mix, 'Top')
        md.link(t, mask, 0, mix, 'Mask')
        override = md.add(t, 'OVERRIDE')
        md.link(t, mix, 0, override, 0)
        md.link(t, mask, 0, override, 'Metallic')
        weather = md.add(t, 'WEATHER', Strength=.73)
        md.link(t, override, 0, weather, 0)
        md.link(t, mask, 0, weather, 'Mask')
        pack = md.add(t, 'PACK_ORM')
        md.link(t, weather, 0, pack, 'Material')
        unpack = md.add(t, 'UNPACK')
        md.link(t, weather, 0, unpack, 'Material')
        md.output(t, weather, 0, 'surface')
        md.output(t, pack, 0, 'orm')
        md.output(t, unpack, 'Normal', 'normal')
        ref = reference_fields(t, 51, 37)
        with patch.object(_bpy, '_material_program', wraps=_bpy._material_program) as run:
            actual = md.evaluate(t, 51, 37)
            self.assertEqual(run.call_count, 1)
        preview = md.evaluate(t, 51, 37, profile=Profile())
        for data in (actual, preview):
            self.assertEqual(data['surface'].keys(), ref['surface'].keys())
            for key, value in ref['surface'].items():
                np.testing.assert_allclose(data['surface'][key], value, atol=1e-6, rtol=0)
            for key in ('orm', 'normal'):
                np.testing.assert_allclose(data[key], ref[key], atol=1e-6, rtol=0)

    def test_native_motifs(self):
        from unittest.mock import patch
        from bl_operators.material_motifs import PROFILES
        import _bpy
        t = self.tree
        src = md.add(t, 'CONSTANT', Value=.12)
        for i, key in enumerate(PROFILES):
            direction = ('HORIZONTAL', 'VERTICAL', 'RISING', 'FALLING')[i % 4]
            node = md.add(t, 'MOTIF', Profile=key, Columns=5, Rows=7, Direction=direction,
                          Bend=.17, Twist=-.24, Stagger=.37)
            md.link(t, src, 0, node, 0)
            md.output(t, node, 0, key)
        with patch.object(_bpy, '_material_program', wraps=_bpy._material_program) as run:
            native = md.evaluate(t, 51, 37)
            reference = reference_fields(t, 51, 37)
            errors = {key: float(np.max(np.abs(native[key] - reference[key]))) for key in native}
            self.assertLessEqual(max(errors.values()), 1e-5, sorted(errors.items(), key=lambda p: -p[1])[:10])
            self.assertEqual(run.call_count, 1)

    def test_native_distribution(self):
        from unittest.mock import patch
        import _bpy
        t = self.tree
        src = md.add(t, 'SOURCE')
        split = md.add(t, 'SPLIT')
        md.link(t, src, 0, split, 0)
        cases = [('BRICK', {}), ('TILE_SAMPLER', {}), ('SPLATTER', dict(Shape='SCALE')),
                 ('WEAVE', dict(Twill=3)), ('TILE_GENERATOR', dict(Shape='HEXAGON')),
                 ('TILE_GENERATOR', dict(Shape='CAPSULE')), ('SPLATTER', dict(Shape='ELLIPSE'))]
        for i, (op, params) in enumerate(cases):
            node = md.add(t, op, Columns=5, Rows=7, Scale=1.48, Rotation=13., Scatter=.42, **params)
            md.link(t, split, 0, node, 'Density')
            md.link(t, split, 1, node, 'Mask')
            if op == 'TILE_SAMPLER':
                md.link(t, split, 2, node, 'Pattern')
            for port in node.outputs:
                md.output(t, node, port.name, op + str(i) + port.name)
        pixels = np.random.default_rng(814).random((53, 75, 4), dtype='f')
        with patch.object(_bpy, '_material_program', wraps=_bpy._material_program) as run:
            for wrap in (True, False):
                native = md.evaluate(t, 75, 53, wrap=wrap, source=pixels)
                reference = reference_fields(t, 75, 53, wrap=wrap, source=pixels)
                for key in native:
                    if key.endswith('ID'):
                        np.testing.assert_array_equal(native[key], reference[key], err_msg=key)
                    else:
                        np.testing.assert_allclose(native[key], reference[key], atol=1e-5, rtol=0, err_msg=key)
            self.assertEqual(run.call_count, 18)

    def test_native_shapes(self):
        from unittest.mock import patch
        import _bpy
        t = self.tree
        shapes = []
        for shape in ('RECTANGLE', 'ELLIPSE', 'POLYGON', 'STAR', 'CAPSULE'):
            node = md.add(t, 'SHAPE', Shape=shape, Width=.61, Height=.32, Rotation=17.,
                          CenterX=.92, CenterY=.04, Radius=.08, Sides=7)
            for port in node.outputs:
                md.output(t, node, port.name, shape + port.name)
            shapes.append(node)
        for op in ('UNION', 'INTERSECTION', 'DIFFERENCE'):
            node = md.add(t, 'SDF', Operation=op)
            md.link(t, shapes[1], 1, node, 0)
            md.link(t, shapes[3], 1, node, 1)
            for port in node.outputs:
                md.output(t, node, port.name, op + port.name)
        with patch.object(_bpy, '_material_program', wraps=_bpy._material_program) as run:
            for wrap in (True, False):
                native = md.evaluate(t, 51, 37, wrap=wrap)
                reference = reference_fields(t, 51, 37, wrap=wrap)
                for key in native:
                    np.testing.assert_allclose(native[key], reference[key], atol=1e-5, rtol=0, err_msg=key)
            self.assertEqual(run.call_count, 2)

    def test_native_histogram(self):
        from unittest.mock import patch
        import _bpy
        t = self.tree
        src = md.add(t, 'SOURCE')
        split = md.add(t, 'SPLIT')
        md.link(t, src, 0, split, 0)
        for mode, bins in (('EQUALIZE', 1024), ('NORMALIZE', 17), ('ORIGINAL', 2)):
            node = md.add(t, 'HISTOGRAM', Mode=mode, Bins=bins)
            md.link(t, split, 0, node, 0)
            for port in node.outputs:
                md.output(t, node, port.name, mode + port.name)
        pixels = np.random.default_rng(815).random((67, 45, 4), dtype='f') * 5 - 2
        with patch.object(_bpy, '_material_program', wraps=_bpy._material_program) as run:
            for image in (pixels, np.full_like(pixels, 2)):
                native = md.evaluate(t, 45, 67, source=image)
                reference = reference_fields(t, 45, 67, source=image)
                for key in native:
                    np.testing.assert_array_equal(native[key], reference[key], err_msg=key)
            self.assertEqual(run.call_count, 10)

    def test_native_islands(self):
        from unittest.mock import patch
        import _bpy
        t = self.tree
        src = md.add(t, 'SOURCE')
        split = md.add(t, 'SPLIT')
        md.link(t, src, 0, split, 0)
        labels = md.add(t, 'COMPONENTS', Connectivity='FOUR', Repeat=True)
        md.link(t, split, 0, labels, 0)
        cases = [('ISLAND_RANDOM', dict(Seed=519)), ('ISLAND_COLOR', {}), ('ISLAND_COLOR', dict(Seed=613))]
        for repeat in (True, False):
            cases.extend([('ISLAND_CENTROID', dict(Repeat=repeat)), ('ISLAND_BOUNDS', dict(Repeat=repeat)),
                          ('ISLAND_GRADIENT', dict(Repeat=repeat, Variation=.74, Angle=-71.))])
        for i, (op, params) in enumerate(cases):
            node = md.add(t, op, **params)
            md.link(t, labels, 0, node, 'ID')
            if i == 1:
                md.link(t, src, 0, node, 'Color')
            for port in node.outputs:
                md.output(t, node, port.name, op + str(i) + port.name)
        pixels = np.random.default_rng(814).random((33, 75, 4), dtype='f')
        pixels[:, 0] = 1
        pixels[-1, -1] = 1
        with patch.object(_bpy, '_material_program', wraps=_bpy._material_program) as run:
            for image in (pixels, np.zeros_like(pixels)):
                native = md.evaluate(t, 75, 33, source=image)
                reference = reference_fields(t, 75, 33, source=image)
                for key in native:
                    np.testing.assert_allclose(native[key], reference[key], atol=1e-6, rtol=0, err_msg=key)
            self.assertEqual(run.call_count, 24)
        from bl_operators.material_graph import _OP
        from bl_operators.material_filters_nodes import _random
        ids = np.array([0, 16777216, 16777217, 0xffffffff], np.uint32).reshape(1, 4, 1)
        code = ((_OP['CONSTANT'], -1, -1, -1, 7, 0, 0, 0),
                (_OP['ISLAND_RANDOM'], 0, -1, -1, 0, 0, 0, 0))
        result, = _bpy._material_program(4, 1, 4096, code, ((1, 1),), (ids,))
        np.testing.assert_array_equal(np.frombuffer(result, np.float32), _random(ids, 7).ravel())

    def test_native_labels(self):
        from unittest.mock import patch
        import _bpy
        t = self.tree
        src = md.add(t, 'SOURCE')
        split = md.add(t, 'SPLIT')
        md.link(t, src, 0, split, 0)
        for connectivity in ('FOUR', 'EIGHT'):
            for wrap in (True, False):
                for op in ('COMPONENTS', 'FLOOD_FILL'):
                    params = dict(Connectivity=connectivity, Repeat=wrap)
                    if op == 'FLOOD_FILL':
                        params.update(SeedX=1., SeedY=1.)
                    node = md.add(t, op, **params)
                    md.link(t, split, 0, node, 0)
                    for port in node.outputs:
                        md.output(t, node, port.name, op + connectivity + str(wrap) + port.name)
        pixels = np.random.default_rng(814).random((33, 257, 4), dtype='f')
        pixels[:, 0] = 1
        pixels[-1, -1] = 1
        with patch.object(_bpy, '_material_program', wraps=_bpy._material_program) as run:
            for image in (pixels, np.zeros_like(pixels)):
                native = md.evaluate(t, 257, 33, source=image)
                reference = reference_fields(t, 257, 33, source=image)
                for key in native:
                    self.assertEqual(native[key].dtype, reference[key].dtype)
                    np.testing.assert_array_equal(native[key], reference[key], err_msg=key)
            self.assertEqual(run.call_count, 20)

    def test_native_distance(self):
        from unittest.mock import patch
        import _bpy
        t = self.tree
        src = md.add(t, 'SOURCE')
        split = md.add(t, 'SPLIT')
        md.link(t, src, 0, split, 0)
        cases = [('DISTANCE', dict(Mode=mode)) for mode in ('SIGNED', 'INSIDE', 'OUTSIDE')]
        cases += [('BEVEL', dict(Width=.12, Units='METERS')), ('DILATE', dict(Width=2.)),
                  ('ERODE', dict(Width=1.)), ('OUTLINE', dict(Width=1.42))]
        for i, (op, params) in enumerate(cases):
            node = md.add(t, op, **params)
            md.link(t, split, 0, node, 0)
            md.output(t, node, 0, 'distance' + str(i))
        image = np.zeros((17, 33, 4), dtype='f')
        with patch.object(_bpy, '_material_program', wraps=_bpy._material_program) as run:
            for pixels in (image, 1-image, np.random.default_rng(815).random(image.shape, dtype='f')):
                if pixels is image:
                    pixels[0, 0] = 1
                    pixels[3:9, 14:31] = 1
                for wrap in (True, False):
                    native = md.evaluate(t, 33, 17, wrap=wrap, source=pixels)
                    reference = reference_fields(t, 33, 17, wrap=wrap, source=pixels)
                    for key in native:
                        np.testing.assert_allclose(native[key], reference[key], atol=1e-6, rtol=0, err_msg=key)
            self.assertEqual(run.call_count, 54)

    def test_native_warp(self):
        from unittest.mock import patch
        import _bpy
        t = self.tree
        src = md.add(t, 'SOURCE')
        split = md.add(t, 'SPLIT')
        md.link(t, src, 0, split, 0)
        uv = md.add(t, 'COORDINATES', Space='CENTERED')
        for op, params in [('WARP', dict(Strength=-4.5)), ('DIRECTIONAL_WARP', dict(Angle=26.)),
                           ('SWIRL', dict(CenterX=.4, Radius=.83)), ('DISPLACE', dict(Strength=-1.)),
                           ('VECTOR_WARP', dict(Strength=16384.))]:
            for suffix in ('', '_COLOR'):
                node = md.add(t, op+suffix, **params)
                md.link(t, src if suffix else split, 0, node, 0)
                if op in {'WARP', 'DIRECTIONAL_WARP'}:
                    md.link(t, split, 2, node, 1)
                elif op != 'SWIRL':
                    md.link(t, uv, 0, node, 1)
                md.output(t, node, 0, op+suffix)
        pixels = np.random.default_rng(815).random((17, 33, 4), dtype='f')
        with patch.object(_bpy, '_material_program', wraps=_bpy._material_program) as run:
            for wrap in (True, False):
                native = md.evaluate(t, 33, 17, wrap=wrap, source=pixels)
                reference = reference_fields(t, 33, 17, wrap=wrap, source=pixels)
                for key in native:
                    np.testing.assert_allclose(native[key], reference[key], atol=1e-5, rtol=0, err_msg=key)
            self.assertEqual(run.call_count, 26)

    def test_native_neighborhood(self):
        from unittest.mock import patch
        import _bpy
        t = self.tree
        src = md.add(t, 'SOURCE')
        split = md.add(t, 'SPLIT')
        md.link(t, src, 0, split, 0)
        cases = [('GAUSSIAN_BLUR', dict(Radius=0)), ('GAUSSIAN_BLUR', dict(Radius=13)),
                 ('SHARPEN', dict(Strength=2.3)), ('HIGH_PASS', dict(Radius=4)),
                 ('DIRECTIONAL_BLUR', dict(Angle=28.)),
                 *[('SLOPE_BLUR', dict(Mode=mode)) for mode in ('MEAN', 'MIN', 'MAX')]]
        for i, (op, params) in enumerate(cases):
            for suffix in ('', '_COLOR'):
                node = md.add(t, op+suffix, **params)
                md.link(t, src if suffix else split, 0, node, 0)
                if op == 'SLOPE_BLUR':
                    md.link(t, split, 2, node, 'Slope')
                md.output(t, node, 0, 'filter' + str(i) + suffix)
        cavity = md.add(t, 'CAVITY', Units='METERS', Strength=.4)
        md.link(t, split, 0, cavity, 0)
        md.output(t, cavity, 0, 'cavity')
        pixels = np.random.default_rng(815).random((17, 33, 4), dtype='f')
        with patch.object(_bpy, '_material_program', wraps=_bpy._material_program) as run:
            for wrap in (True, False):
                native = md.evaluate(t, 33, 17, wrap=wrap, source=pixels)
                reference = reference_fields(t, 33, 17, wrap=wrap, source=pixels)
                for key in native:
                    np.testing.assert_allclose(native[key], reference[key], atol=1e-5, rtol=0, err_msg=key)
            self.assertEqual(run.call_count, 38)

    def test_native_derivatives(self):
        from unittest.mock import patch
        import _bpy
        t = self.tree
        src = md.add(t, 'NOISE', Scale=7, Seed=815)
        for op, params in [('EDGE_DETECT', {}), ('RELIEF', dict(Angle=48.)),
                           ('HEIGHT_AO', dict(Radius=13, Units='METERS'))]:
            node = md.add(t, op, Strength=1.5, **params)
            md.link(t, src, 0, node, 0)
            md.output(t, node, 0, op)
        for fmt in ('OPENGL', 'DIRECTX'):
            n = md.add(t, 'HEIGHT_NORMAL', Strength=.35, Units='METERS', Format=fmt)
            md.link(t, src, 0, n, 0)
            md.output(t, n, 0, 'height' + fmt)
            c = md.add(t, 'CURVATURE', Format=fmt)
            md.link(t, n, 0, c, 0)
            md.output(t, c, 0, 'curvature' + fmt)
            mix = md.add(t, 'NORMAL_BLEND', Format=fmt, Strength=.71)
            md.link(t, n, 0, mix, 'Base')
            md.link(t, n, 0, mix, 'Detail')
            md.link(t, src, 0, mix, 'Mask')
            md.output(t, mix, 0, 'blend' + fmt)
        with patch.object(_bpy, '_material_program', wraps=_bpy._material_program) as run:
            for wrap in (True, False):
                native = md.evaluate(t, 37, 23, wrap=wrap)
                reference = reference_fields(t, 37, 23, wrap=wrap)
                for key in native:
                    np.testing.assert_allclose(native[key], reference[key], atol=1e-5, rtol=0, err_msg=key)
            self.assertEqual(run.call_count, 20)

    def test_native_transforms(self):
        from unittest.mock import patch
        import _bpy
        t = self.tree
        src = md.add(t, 'SOURCE')
        transforms = [('MIRROR', dict(Axis='Y')), ('MIRROR', dict(Axis='BOTH')),
                      ('REPEAT', dict(Columns=3, Rows=7)), ('REPEAT', dict(Filter='NEAREST')),
                      ('CROP', dict(Left=.31, Top=.63)), ('POLAR', dict(Radius=.7)),
                      ('POLAR', dict(Mode='UNWRAP', Radius=.83)),
                      ('TRANSFORM', dict(Rotation=47., ScaleX=-1.2, OffsetX=.72, Shear=.3)),
                      ('TRANSFORM', dict(Filter='NEAREST', ScaleY=.86, OffsetY=-.12))]
        for i, (op, params) in enumerate(transforms):
            node = md.add(t, op, **params)
            md.link(t, src, 0, node, 0)
            md.output(t, node, 0, 'test' + str(i))
        pixels = np.random.default_rng(128).random((27, 38, 4), dtype='f')
        with patch.object(_bpy, '_material_program', wraps=_bpy._material_program) as run:
            for wrap in (True, False):
                native = md.evaluate(t, 38, 27, wrap=wrap, source=pixels)
                reference = reference_fields(t, 38, 27, wrap=wrap, source=pixels)
                for key in native:
                    np.testing.assert_allclose(native[key], reference[key], atol=1e-5, rtol=0, err_msg=key)
            self.assertEqual(run.call_count, 2 * (1 + len(transforms)))

    def test_native_painterly(self):
        from unittest.mock import patch
        import _bpy
        t = self.tree
        src = md.add(t, 'SOURCE')
        ops = ('PAINT_TONES', 'PAINT_MARKS', 'PAINT_DETAIL', 'PAINT_PALETTE',
               'PAINT_FINISH', 'PAINT_FIBERS', 'PAINT_LIGHT')
        for op in ops:
            node = md.add(t, op)
            md.link(t, src, 0, node, 0)
            if op in {'PAINT_DETAIL', 'PAINT_LIGHT'}:
                md.link(t, src, 0, node, 1)
            md.output(t, node, 0, op)
        with patch.object(_bpy, '_material_program', wraps=_bpy._material_program) as run:
            for w, h in ((1, 21), (83, 47), (37, 115)):
                pixels = np.random.default_rng(w).random((h, w, 4), dtype='f')
                pixels[::3, ::5, 3] = 0
                native = md.evaluate(t, w, h, source=pixels, seed=h)
                reference = reference_fields(t, w, h, source=pixels, seed=h)
                for key in native:
                    np.testing.assert_array_equal(native[key][..., 3], pixels[..., 3])
                    np.testing.assert_allclose(native[key], reference[key], atol=1e-5, rtol=0, err_msg=key)
            self.assertEqual(run.call_count, 3 * (1 + len(ops)))

    def test_native_inputs(self):
        from unittest.mock import patch
        import _bpy
        t = self.tree
        image = bpy.data.images.new("Reference", 9, 7, alpha=True, float_buffer=True)
        self.addCleanup(bpy.data.images.remove, image)
        pixels = np.random.default_rng(815).random((7, 9, 4), dtype='f')
        image.pixels[:] = pixels.ravel()
        md.output(t, md.add(t, 'IMAGE', image=image), 0, 'texture')
        md.output(t, md.add(t, 'SOURCE'), 0, 'source')
        ids = md.add(t, 'MESH_MAP', Role='OBJECT_ID')
        md.output(t, ids, 'Value', 'ids')
        mask = md.add(t, 'MESH_MAP', Role='SCULPT_MASK')
        md.output(t, mask, 'Color', 'map')
        levels = md.add(t, 'LEVELS', Gamma=.6)
        md.link(t, mask, 'Value', levels, 0)
        md.output(t, levels, 0, 'mask')
        kwargs = dict(source=pixels[:, ::-1], maps={'OBJECT_ID': pixels, 'SCULPT_MASK': pixels})
        with patch.object(_bpy, '_material_program', wraps=_bpy._material_program) as run:
            for wrap in (True, False):
                native = md.evaluate(t, 35, 23, wrap=wrap, **kwargs)
                reference = reference_fields(t, 35, 23, wrap=wrap, **kwargs)
                for key in native:
                    np.testing.assert_allclose(native[key], reference[key], atol=1e-6, rtol=0, err_msg=key)
                np.testing.assert_array_equal(native['ids'], reference['ids'])
            self.assertEqual(run.call_count, 2)
        with self.assertRaises(ValueError):
            md.evaluate(t, source=pixels)
        with self.assertRaises(ValueError):
            md.evaluate(t, source=pixels[..., :3], outputs='source')
        pixels[0, 0, 0] = np.nan
        with self.assertRaises(ValueError):
            md.evaluate(t, source=pixels, outputs='source')

    def test_native_tone(self):
        from unittest.mock import patch
        import _bpy
        t = self.tree
        node = md.add(t, 'FRACTAL')
        for op, options in [('LEVELS', dict(InBlack=.1, Gamma=.82, OutBlack=-.1, OutWhite=1.3)),
                            ('CURVES', dict(Quarter=.7, Midpoint=.45, White=1.1)),
                            ('RANGE_SELECT', dict(Width=.4)), ('SCAN', dict(Width=.85, Invert=True)),
                            ('GRADIENT_MAP', dict(Smooth=True, Midpoint=.3, Low=(.9, .15, .12, .5))),
                            ('COLOR_ADJUST', dict(Exposure=.5, Hue=80., Saturation=.7, Contrast=1.4)),
                            ('PALETTE', dict(Count=4))]:
            nxt = md.add(t, op, **options)
            md.link(t, node, 0, nxt, 0)
            md.output(t, nxt, 0, op)
            node = nxt
        with patch.object(_bpy, '_material_program', wraps=_bpy._material_program) as run:
            native = md.evaluate(t, 120, 63)
            reference = reference_fields(t, 120, 63)
            for key in native:
                np.testing.assert_allclose(native[key], reference[key], atol=1e-5, rtol=0, err_msg=key)
            self.assertEqual(run.call_count, 1)

    def test_native_noise_collisions(self):
        # Shared seeds, cache slots and lattice scales must be distinguished.
        t = self.tree
        for index, (seed, scale) in enumerate(((77, 3), (77, 9), (109, 9), (77, 3))):
            node = md.add(t, 'FRACTAL', Scale=scale, Seed=seed)
            md.output(t, node, 0, 'noise' + str(index))
        actual = md.evaluate(t, 151, 71)
        expected = reference_fields(t, 151, 71)
        for key in actual:
            np.testing.assert_allclose(actual[key], expected[key], rtol=0, atol=1e-6)
        np.testing.assert_array_equal(actual['noise0'], actual['noise3'])

    def test_native_noise(self):
        from unittest.mock import patch
        import _bpy
        t = self.tree
        for op in ('NOISE', 'FRACTAL', 'CLOUDS', 'GRUNGE', 'CELLS', 'PATTERN', 'DIRECTIONAL'):
            node = md.add(t, op, Scale=7, Seed=815)
            md.output(t, node, 0, op)
            if op == 'CELLS':
                md.output(t, node, 1, 'edge')
                md.output(t, node, 2, 'id')
            if op == 'PATTERN':
                pattern = node
        with patch.object(_bpy, '_material_program', wraps=_bpy._material_program) as run:
            for index, direction in enumerate(('HORIZONTAL', 'VERTICAL', 'RISING', 'FALLING')):
                node.p_Direction = direction
                pattern.p_Pattern = ('STRIPES', 'DOTS', 'CHECKER', 'WEAVE')[index]
                seed = 2147483640 + index
                native = md.evaluate(t, 137, 79, seed=seed)
                reference = reference_fields(t, 137, 79, seed=seed)
                for key in native:
                    self.assertEqual(native[key].dtype, reference[key].dtype)
                    np.testing.assert_allclose(native[key], reference[key], atol=1e-5, rtol=0, err_msg=key)
            self.assertEqual(run.call_count, 4)

    def test_seed_inheritance(self):
        from unittest.mock import patch
        from dataclasses import replace
        from bl_operators.material_nodes import OPERATIONS
        # Probe the context at the CPU operation boundary independently of any noise algorithm.
        def probe(ctx, data, settings):
            return {'Value': np.random.default_rng(ctx.seed).random((ctx.height, ctx.width, 1), dtype=np.float32)}
        child = md.new()
        self.addCleanup(bpy.data.node_groups.remove, child)
        child.seed = 13
        md.output(child, md.add(child, 'CONSTANT'), 'Value', 'height')
        parent = self.tree
        parent.seed = 41
        md.output(parent, md.group(parent, child), 0, 'height')
        with patch.dict(OPERATIONS, CONSTANT=replace(OPERATIONS['CONSTANT'], fn=probe)):
            first = md.evaluate(parent)['height']
            np.testing.assert_array_equal(first, md.evaluate(child, seed=54)['height'])
            self.assertFalse(np.array_equal(first, md.evaluate(parent, seed=0)['height']))
            np.testing.assert_array_equal(first, md.evaluate(parent)['height'])


    def test_controls(self):
        t = self.tree
        src = md.add(t, 'CONSTANT', Value=.3)
        p = md.expose(src, 'Value', name='Mix', minimum=0, maximum=1, unit='factor')
        remap = md.add(t, 'REMAP')
        q = md.expose(remap, 'ToMax', name='Contrast', condition=p, equals=1.)
        md.link(t, src, 0, remap, 0)
        md.output(t, remap, 0, 'roughness')
        saved = {p.uid: .6, q.uid: .5}
        p.name = 'Mix Level'
        p.order, q.order = q.order, p.order
        self.assertEqual(md.parameters(t)[0], q)
        self.assertFalse(md.controls.visible(t, q))
        self.assertTrue(md.controls.visible(t, q, {p.uid: 1.}))
        clone = t.copy()
        self.addCleanup(bpy.data.node_groups.remove, clone)
        md.set_overrides(clone, saved)
        np.testing.assert_allclose(md.evaluate(clone)['roughness'], .3)
        self.assertAlmostEqual(p.value, .3)
        with self.assertRaises(ValueError):
            md.evaluate(t, overrides={p.uid: 2})
        key = q.uid
        remap.controls.remove(0)
        self.assertEqual(md.migrate(t, saved), ({p.uid: .6}, {key}))
        parent = md.new()
        self.addCleanup(bpy.data.node_groups.remove, parent)
        node = md.group(parent, t)
        md.output(parent, node, 0, 'roughness')
        md.set_local(node, p.uid, .75)
        np.testing.assert_allclose(md.evaluate(parent)['roughness'], .75)
        local = md.expose(node, p.uid)
        np.testing.assert_allclose(md.evaluate(parent, overrides={local.uid: .8})['roughness'], .8)
        self.assertAlmostEqual(p.value, .3)


    def test_profile(self):
        from bl_operators.material_graph import Profile, Cancelled
        t = self.tree
        src = md.add(t, 'CONSTANT')
        remap = md.add(t, 'REMAP')
        md.link(t, src, 0, remap, 0)
        md.output(t, remap, 0, 'height')
        profile = Profile()
        stats = {}
        from unittest.mock import patch
        import _bpy
        with patch.object(_bpy, '_material_program', wraps=_bpy._material_program) as run:
            result = md.evaluate(t, cancel=lambda: False)
            self.assertEqual(run.call_count, 2)
            run.reset_mock()
            with self.assertRaises(Cancelled):
                md.evaluate(t, cancel=iter([False, True]).__next__)
            self.assertEqual(run.call_count, 1)
            run.reset_mock()
            profiled = md.evaluate(t, profile=profile, stats=stats, cancel=lambda: False)
            np.testing.assert_array_equal(result['height'], profiled['height'])
            self.assertEqual(len(stats), 2)
            self.assertEqual(run.call_count, 2)
            md.evaluate(t, profile=profile, stats=stats)
            self.assertEqual(run.call_count, 2)
        self.assertTrue(all(hit for _, hit in profile.timings.values()))
        remap.p_ToMin = .45
        actual = md.evaluate(t, profile=profile)
        self.assertFalse(profile.timings[remap.name][1])
        np.testing.assert_array_equal(actual['height'], md.evaluate(t)['height'])
        with self.assertRaises(Cancelled):
            md.evaluate(t, cancel=iter([False, True]).__next__)


if __name__ == "__main__":
    unittest.main(argv=["designer"], exit=False).result.wasSuccessful() or sys.exit(1)
