# SPDX-License-Identifier: GPL-2.0-or-later
"""Factory Blender regression tests for editable surface tools."""

import sys
import unittest

import bpy
import numpy as np
from bl_operators import material_surface_mesh as surf, paint_stack


def setup(multi=False, tiles=''):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    mesh = bpy.data.meshes.new("Panels")
    mesh.from_pydata([(x, y, 0.) for y in range(2) for x in range(5)], [],
                     [(x, x+1, x+6, x+5) for x in range(4)])
    obj = bpy.data.objects.new("Rivet Strip", mesh)
    bpy.context.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    uv = mesh.uv_layers.new()
    for loop in mesh.loops:
        x, y = mesh.vertices[loop.vertex_index].co[:2]
        uv.uv[loop.index].vector = x*.25, y
    for i in range(1+multi):
        mat = bpy.data.materials.new(f"Paint {i}")
        mesh.materials.append(mat)
        obj.active_material_index = i
        mat.paint_stack.resolution = 64
        mat.paint_stack.tile_list = tiles
        assert bpy.ops.material.paint_stack_setup(editable=True) == {'FINISHED'}
    if multi:
        for i in (2, 3):
            mesh.polygons[i].material_index = 1
    obj.active_material_index = 0
    mesh.update()
    bpy.context.view_layer.update()
    return obj


def alpha(obj, slot=0, tile=1001):
    stack = obj.material_slots[slot].material.paint_stack
    return surf.pixels(paint_stack.layer_canvas(stack.active), tile)[..., 3]


class Fill(unittest.TestCase):
    def test_painted_mask_fill(self):
        from bl_operators import material_eval
        obj = setup()
        stack = obj.active_material.paint_stack
        layer = stack.active
        layer.fill = True
        coverage = layer.coverage
        for _ in range(2):
            self.assertEqual(bpy.ops.material.paint_effect(kind='PAINT'), {'FINISHED'})
        first = layer.effects[0].frozen
        for action, face, expected in [('SUBTRACT', 0, [0, 1, 1, 1]), ('ADD', 0, [1, 1, 1, 1]),
                                       ('REPLACE', 2, [0, 0, 1, 0])]:
            self.assertEqual(surf.fill(obj, obj.data, face, None, action=action), 1024)
            np.testing.assert_array_equal(alpha(obj)[32], np.repeat(expected, 16))
            np.testing.assert_array_equal(material_eval.effective_mask(stack, layer), alpha(obj))
            self.assertEqual(layer.coverage, coverage)
            self.assertEqual(layer.effects[0].frozen, first)
            self.assertEqual(surf.pixels(first, 1001)[..., 3].min(), 1.)

    def test_color_fill(self):
        obj = setup()
        bpy.ops.paint.texture_paint_toggle()
        bpy.ops.material.paint_layer_add(kind='PAINT')
        layer = obj.active_material.paint_stack.active
        brush = bpy.context.tool_settings.image_paint.brush
        brush.use_unified_color = False
        brush.color = (1, 0, 0)
        surf.fill(obj, obj.data, 0, None)
        brush.color = (0, 0, 1)
        surf.fill(obj, obj.data, 1, None)
        self.assertEqual(layer.coverage.colorspace_settings.name, 'sRGB')
        colors = surf.pixels(layer.coverage, 1001)
        np.testing.assert_array_equal(colors[32, 8], (1, 0, 0, 1))
        np.testing.assert_array_equal(colors[32, 24], (0, 0, 1, 1))
        self.assertFalse(colors[:, 32:].any())

    def test_fill(self):
        obj = setup()
        mesh = obj.data
        self.assertEqual(surf.fill(obj, mesh, 0, None), 1024)
        surf.fill(obj, mesh, 1, None)
        np.testing.assert_array_equal(alpha(obj)[32], [1]*32+[0]*32)
        surf.fill(obj, mesh, 1, None, action='SUBTRACT')
        np.testing.assert_array_equal(alpha(obj)[32], [1]*16+[0]*48)
        surf.fill(obj, mesh, 2, None, action='REPLACE')
        np.testing.assert_array_equal(alpha(obj)[32], [0]*32+[1]*16+[0]*16)
        mesh.polygons[2].hide = True
        surf.fill(obj, mesh, 0, None, mode='ELEMENT')
        np.testing.assert_array_equal(alpha(obj)[32], [1]*48+[0]*16)
        with self.assertRaisesRegex(ValueError, "visible"):
            surf.fill(obj, mesh, 2, None)
        surf.fill(obj, mesh, 0, None, mode='MATERIAL')
        self.assertEqual(alpha(obj).min(), 1.)

    def test_island_and_mask(self):
        obj = setup()
        mesh = obj.data
        uv = mesh.uv_layers.active
        for loop in list(mesh.loops)[8:]:
            coord = uv.uv[loop.index].vector
            coord.x = 1.5-coord.x
        self.assertEqual(surf.fill(obj, mesh, 0, None, mode='ISLAND'), 2048)
        self.assertEqual(alpha(obj)[:, 32:].max(), 0.)
        paint_stack.add_mask(obj.active_material.paint_stack.active)
        surf.fill(obj, mesh, 2, None, mode='ISLAND', action='REPLACE')
        np.testing.assert_array_equal(alpha(obj)[32], [0]*32+[1]*32)

    def test_multiset(self):
        obj = setup(True)
        layer = obj.material_slots[1].material.paint_stack.active
        layer.locked = True
        with self.assertRaisesRegex(ValueError, "Unlock"):
            surf.fill(obj, obj.data, 1, None, mode='ELEMENT', sets=True)
        self.assertEqual(alpha(obj).max(), 0.)
        layer.locked = False
        self.assertEqual(surf.fill(obj, obj.data, 1, None, mode='ELEMENT', sets=True), 4096)
        np.testing.assert_array_equal(alpha(obj)[0], [1]*32+[0]*32)
        np.testing.assert_array_equal(alpha(obj, 1)[0], [0]*32+[1]*32)

    def test_baked_id(self):
        obj = setup()
        stack = obj.active_material.paint_stack
        with self.assertRaisesRegex(ValueError, "Bake"):
            surf.fill(obj, obj.data, 0, (.1, .2), mode='ID')
        entry = stack.maps.add()
        entry.name = 'MATERIAL_ID'
        entry.stale = False
        entry.image = paint_stack.new_canvas(stack, "IDs", floating=True)
        data = np.ones((64, 64, 4), np.float32)
        data[::2, :, 0] = 27.
        entry.image.pixels.foreach_set(data.ravel())
        surf.fill(obj, obj.data, 0, (.1, .01), mode='ID')
        np.testing.assert_array_equal(alpha(obj)[:, 0], [1, 0]*32)


def handle(surface, x, y):
    from mathutils import Vector
    return surface.anchor(surface.bvh.find_nearest(Vector((x, y, 0.))))


class Paths(unittest.TestCase):
    def test_stitch_and_deform(self):
        from bl_operators import material_surface_paths as paths, material_surface_source as source
        obj = setup()
        surface = surf.Surface(obj, obj.data)
        pts = [handle(surface, x, y) for x, y in ((.1, .2), (1.5, .2), (2., .8), (3.8, .8))]
        pts[1]['tangent'] = handle(surface, 1.65, .35)
        opt = bpy.context.scene.material_surface
        opt.tool = 'STITCHES'
        opt.width, opt.spacing, opt.twist, opt.taper = .32, .46, .17, .2
        options = source.settings(opt)
        marks = list(paths.stitches(surface, pts, options))
        self.assertGreater(len(marks), 7)
        self.assertLess(marks[0][-1], marks[len(marks)//2][-1])
        layer = source.create(obj, surface, pts, options, 'STITCHES')
        original = alpha(obj)
        self.assertTrue(original.max() > .5)
        source.rebuild(obj, layer)
        np.testing.assert_array_equal(original, alpha(obj))
        opt.closed = True
        self.assertEqual(bpy.ops.material.surface_settings(), {'FINISHED'})
        self.assertFalse(np.array_equal(original, alpha(obj)))
        opt.closed = False
        bpy.ops.material.surface_settings(load=True)
        self.assertTrue(opt.closed)
        obj.data.vertices[3].co.z = obj.data.vertices[8].co.z = .5
        obj.data.update()
        bpy.context.view_layer.update()
        moved = list(paths.stitches(surf.Surface(obj, obj.data), pts, options))
        self.assertGreater(max(p[0][2] for p in moved), .3)
        self.assertGreater(max(abs(p[3][0]) for p in moved), .2)
        source.rebuild(obj, layer)
        with self.assertRaisesRegex(ValueError, "three points"):
            source.create(obj, surface, pts[:1], options, 'STITCHES')


    def test_ribbon(self):
        import tempfile
        from pathlib import Path
        from bl_operators import material_surface_source as source
        obj = setup()
        uv = obj.data.uv_layers.active
        for loop in list(obj.data.loops)[8:]:
            coord = uv.uv[loop.index].vector
            coord.x = 1.5-coord.x
        surface = surf.Surface(obj, obj.data)
        pts = [handle(surface, x, y) for x, y in ((.5, .5), (2.5, .5), (2.5, .84), (2.05, .88))]
        opt = bpy.context.scene.material_surface
        opt.tool, opt.width, opt.cap = 'RIBBON', .28, 'FLAT'
        layer = source.create(obj, surface, pts, source.settings(opt), 'RIBBON')
        a = alpha(obj)
        self.assertGreater(a[32, 31], .9)
        self.assertGreater(a[32, -1], .9)
        self.assertGreater(a[32, 55], .9)
        self.assertEqual(a[32, 7], 0.)
        for cap in ('SQUARE', 'ROUND'):
            opt.cap = cap
            self.assertEqual(bpy.ops.material.surface_settings(), {'FINISHED'})
            self.assertGreater(alpha(obj)[32, 7], .9)
        opt.stripe, opt.profile = True, 'PULSE'
        bpy.ops.material.surface_settings()
        striped = alpha(obj)
        opt.phase = .5
        bpy.ops.material.surface_settings()
        expected = alpha(obj)
        self.assertGreater(np.abs(expected-striped).max(), .5)
        with tempfile.TemporaryDirectory() as folder:
            filename = str(Path(folder)/"Ribbon.blend")
            bpy.ops.wm.save_as_mainfile(filepath=filename)
            bpy.ops.wm.open_mainfile(filepath=filename)
            obj = bpy.context.object
            stack = obj.active_material.paint_stack
            self.assertEqual(len(stack.layers), 2)
            source.rebuild(obj, stack.active)
            np.testing.assert_array_equal(expected, alpha(obj))


class Projection(unittest.TestCase):
    def decal(self):
        from bl_operators import material_surface_source as source
        image = bpy.data.images.new("Ink", 16, 16, alpha=True, float_buffer=True)
        image.pixels.foreach_set(np.tile(np.array([.78, .31, .07, .8], np.float32), 256))
        image.pack()
        opt = bpy.context.scene.material_surface
        opt.tool, opt.image = 'DECAL', image
        opt.width, opt.opacity, opt.depth = 1.8, .65, .25
        return image, source.settings(opt)

    def test_tiles(self):
        from bl_operators import material_surface_source as source, material_eval
        obj = setup(tiles='1001,1002')
        for loop in obj.data.loops:
            obj.data.uv_layers.active.uv[loop.index].vector.x *= 2
        image, options = self.decal()
        surface = surf.Surface(obj, obj.data)
        layer = source.create(obj, surface, [handle(surface, 2., .5)], options, 'DECAL', image=image)
        for tile in (1001, 1002):
            self.assertGreater(alpha(obj, tile=tile).max(), .75)
            _, weight = material_eval.evaluate(layer.id_data.paint_stack, 'color', tile=tile)
            self.assertAlmostEqual(weight.max(), .52, places=2)
            self.assertAlmostEqual(surf.pixels(layer.pigment, tile)[..., 0].max(), .78, places=5)
        self.assertTrue(layer.lock_height)
        self.assertFalse(layer.lock_color)
        options['use_color'] = False
        with self.assertRaisesRegex(ValueError, "channel"):
            source.create(obj, surface, [], options, 'DECAL', image=image)

    def test_helmet(self):
        from mathutils import Vector
        from bl_operators import material_surface_source as source, material_surface_projection as proj
        obj = setup()
        bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=12)
        helm = bpy.context.object
        helm.data.materials.append(obj.active_material)
        stack = obj.active_material.paint_stack
        stack.source_object = helm
        image, options = self.decal()
        options['width'], options['depth'], options['angle'] = 1.55, 3., 1.5
        surface = surf.Surface(helm, helm.data)
        handle = surface.anchor(surface.bvh.ray_cast(Vector((.18, .07, 2.)), Vector((0., 0., -1.))))
        args = (surface, stack, 1001, [handle])
        options['_pixels'] = proj.linear(image)
        wrapped = proj.paint_decal(*args, options)['coverage']
        planar = proj.paint_decal(*args, dict(options, wrap=False))['coverage']
        shallow = proj.paint_decal(*args, dict(options, depth=.1))['coverage']
        self.assertGreater(wrapped.sum(), shallow.sum())
        self.assertGreater(planar.sum(), wrapped.sum())

    def test_thin_wall(self):
        from bl_operators import material_surface_source as source
        obj = setup()
        # Fold the second half around the center so the reverse face lies behind the front.
        for v in obj.data.vertices:
            if v.co.x > 2:
                v.co.x = 4-v.co.x
                v.co.z = -.02
        obj.data.update()
        surface = surf.Surface(obj, obj.data)
        image, options = self.decal()
        options['width'] = 1.25
        layer = source.create(obj, surface, [handle(surface, 1., .5)], options, 'DECAL', image=image)
        self.assertEqual(alpha(obj)[:, 32:].max(), 0.)
        options['angle'] = 3.141593
        source.create(obj, surface, [handle(surface, 1., .5)], options, 'DECAL', layer, image=image)
        self.assertGreater(alpha(obj)[:, 32:].max(), .5)
        options['depth'] = .005
        source.create(obj, surface, [handle(surface, 1., .5)], options, 'DECAL', layer, image=image)
        self.assertEqual(alpha(obj)[:, 32:].max(), 0.)


    def test_project(self):
        from bl_operators import material_surface_projection as proj, material_surface_source as source
        obj = setup()
        surface = surf.Surface(obj, obj.data)
        image = bpy.data.images.new("Swatches", 2, 1, alpha=True)
        image.pixels[:] = (.5, .25, 0., 1., 1., .07, .01, 1.)
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as folder:
            image.filepath_raw = str(Path(folder)/"swatches.png")
            image.file_format = 'PNG'
            image.save()
            image = bpy.data.images.load(image.filepath_raw, check_existing=False)
            image.pack()
        data = proj.linear(image)
        self.assertAlmostEqual(data[0, 0, 0], .216, delta=.003)
        opt = bpy.context.scene.material_surface
        opt.tool, opt.image = 'PROJECTION', image
        args = source.settings(opt)
        view = dict(size=(400, 200), center=(.5, .5),
                    matrix=[[.5, 0, 0, -1.], [0, 2., 0, -1.], [0, 0, -1., 0], [0, 0, 0, 1.]])
        layer = source.create(obj, surface, [view], args, 'PROJECTION', image=image)
        pixels = surf.pixels(layer.pigment, 1001)
        self.assertAlmostEqual(pixels[20, 18, 0], .216, delta=.003)
        self.assertAlmostEqual(pixels[20, 44, 0], 1., delta=.003)
        args.update(flip_x=True, flip_y=True)
        source.create(obj, surface, [view], args, 'PROJECTION', layer, image=image)
        np.testing.assert_allclose(surf.pixels(layer.pigment, 1001), pixels[::-1, ::-1], atol=1e-6)
        args.update(stencil=True, rotation=1.57079633)
        source.create(obj, surface, [view], args, 'PROJECTION', layer, image=image)
        self.assertIsNone(layer.pigment)
        self.assertGreater(alpha(obj)[4, 32], alpha(obj)[61, 32])
        args.update(invert=True)
        source.create(obj, surface, [view], args, 'PROJECTION', layer, image=image)
        self.assertLess(alpha(obj)[4, 32], alpha(obj)[61, 32])


class Clone(unittest.TestCase):
    def test_aligned_snapshot_mirrored_uv(self):
        from bl_operators import material_channels, material_eval, material_flatten
        from bl_operators import material_surface_source as source
        obj = setup()
        for loop in list(obj.data.loops)[8:]:
            coord = obj.data.uv_layers.active.uv[loop.index].vector
            coord.x = 1.5-coord.x
        stack = obj.active_material.paint_stack
        primary = stack.active
        primary.fill = True
        primary.name = "Engraving"
        primary.roughness, primary.metallic, primary.height = .2, .8, -.35
        primary.color = (.14, .3, .7)
        item = material_channels.add_output(primary, 'normal')
        item.vector = (.6, 0., .8)
        surface = surf.Surface(obj, obj.data)
        pts = [handle(surface, x, .5) for x in (.5, 2.5, 3.5)]
        options = dict(width=.4, opacity=1., source_layer='Engraving')
        clone = source.create(obj, surface, pts, options, 'CLONE')
        primary = stack.layers[0]
        self.assertTrue(clone.raster)
        self.assertGreater(alpha(obj)[32, 54], .9)
        self.assertGreater(alpha(obj)[32, 42], .9)
        self.assertAlmostEqual(alpha(obj)[32, 20], 0.)
        stored = material_flatten.stored(clone)
        np.testing.assert_allclose(surf.pixels(stored['color'], 1001)[32, 54, :3], primary.color)
        for key in ('height', 'roughness', 'metallic'):
            self.assertAlmostEqual(surf.pixels(stored[key], 1001)[32, 54, 0], getattr(primary, key), places=5)
        self.assertTrue(clone['gu_clone_color'].packed_file)
        result = material_eval.evaluate(stack, 'height')[0]
        self.assertAlmostEqual(result[32, 54, 0], -.35, places=5)
        normal = surf.pixels(clone.material_outputs['normal'].image, 1001)
        np.testing.assert_allclose(normal[32, 54, :3], [.2, .5, .9], atol=1e-5)
        original = surf.pixels(stored['color'], 1001)
        primary.color = (1., 0., 0.)
        source.rebuild(obj, clone)
        np.testing.assert_array_equal(original, surf.pixels(material_flatten.stored(clone)['color'], 1001))
        with self.assertRaisesRegex(ValueError, "source layer"):
            source.create(obj, surface, pts, dict(options, source_layer="Absent"), 'CLONE')


class Stamps(unittest.TestCase):
    def test_multi_channel(self):
        from bl_operators import material_surface_source as source, material_surface_stamps as stamps
        obj = setup()
        surface = surf.Surface(obj, obj.data)
        stack = obj.active_material.paint_stack
        mark = handle(surface, 24.5/16, 32.5/64)
        opt = bpy.context.scene.material_surface
        opt.tool, opt.width = 'STAMP', .91
        options = source.settings(opt)
        for key, *_ in stamps.STAMPS:
            fields = stamps.paint(surface, stack, 1001, [mark], dict(options, mark=key))
            self.assertGreater(fields['coverage'].sum(), 2.)
            self.assertGreater(np.ptp(fields['height']), .04)
            self.assertGreater(fields['roughness'].max(), .1)
            self.assertGreater(fields['color'].max(), .1)
            normal = fields['normal']*2-1
            np.testing.assert_allclose(np.linalg.norm(normal, axis=-1), 1., atol=1e-5)
        full = stamps.paint(surface, stack, 1001, [mark], options)
        weak = stamps.paint(surface, stack, 1001, [dict(mark, pressure=.25)], options)
        np.testing.assert_allclose(weak['height'], full['height']*.25)
        np.testing.assert_array_equal(weak['coverage'], full['coverage'])
        rotated = stamps.paint(surface, stack, 1001, [mark], dict(options, rotation=np.pi*.5))
        self.assertGreater(np.abs(rotated['normal']-full['normal']).max(), .12)
        # A quarter turn maps (dx, dy) to (−dy, dx) at the same local mark location.
        a = full['normal'][32, 29] * 2 - 1
        b = rotated['normal'][52, 24] * 2 - 1
        self.assertGreater(np.abs(a[:2]).max(), .01)
        np.testing.assert_allclose(b, (-a[1], a[0], a[2]), atol=1e-5)
        layer = source.create(obj, surface, [mark], options, 'STAMP')
        self.assertTrue(layer.material_outputs['normal'].image.packed_file)


class Trails(unittest.TestCase):
    def test_simulation(self):
        from bl_operators import material_surface_source as source, material_surface_trails as trails
        obj = setup()
        obj.data.polygons[2].hide = True
        surface = surf.Surface(obj, obj.data)
        pts = [handle(surface, 1.43, .5)]
        opt = bpy.context.scene.material_surface
        opt.tool, opt.travel, opt.field = 'TRAILS', 1., (1., 0., 0.)
        stack = obj.active_material.paint_stack
        for key, *_ in trails.KINDS:
            opt.trail = key
            opts = source.settings(opt)
            samples = trails.integrate(surface, pts, opts)
            repeat = trails.integrate(surface, pts, opts)
            self.assertTrue(all(np.array_equal(a, b) for a, b in zip(samples, repeat, strict=True)))
            self.assertLessEqual(max(line[:, 0].max() for line in samples), 2.)
            self.assertLessEqual(max(len(line) for line in samples), opt.steps+1)
            data = trails.paint(surface, stack, 1001, pts, opts)['coverage']
            variant = trails.paint(surface, stack, 1001, pts, dict(opts, seed=163))['coverage']
            self.assertFalse(np.array_equal(data, variant))
            self.assertEqual(data[:, 32:].max(), 0.)
        with self.assertRaisesRegex(ValueError, "8,192"):
            trails.integrate(surface, pts*2, dict(opts, particles=48, steps=128))
        layer = source.create(obj, surface, pts, opts, 'TRAILS')
        original = alpha(obj)
        opt.seed = 364
        source.rebuild(obj, layer)
        np.testing.assert_array_equal(original, alpha(obj))


if __name__ == '__main__':
    if not unittest.main(argv=[__file__], exit=False).result.wasSuccessful():
        raise AssertionError("Surface tool checks failed")
