# SPDX-License-Identifier: GPL-2.0-or-later
"""Run in factory Blender, offline, with --python-exit-code 1."""
import unittest

import bpy
import numpy as np
from bl_operators import material_bake as bake
from bl_operators import material_recipe


def select(obj):
    bpy.ops.object.select_all(action='DESELECT')
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.context.view_layer.update()


def mesh(name, verts, faces, uvs=None):
    data = bpy.data.meshes.new(name)
    data.from_pydata(verts, [], faces)
    data.update()
    if uvs:
        layer = data.uv_layers.new()
        layer.uv.foreach_set("vector", np.asarray(uvs, np.float32).ravel())
    obj = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(obj)
    return obj


def plane(name, height=0.):
    return mesh(name, [(-1, -1, height), (1, -1, height), (1, 1, height), (-1, 1, height)],
                [(0, 1, 2, 3)], [(0, 0), (1, 0), (1, 1), (0, 1)])


class BakeTest(unittest.TestCase):
    def setUp(self):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        self.context = bpy.context
        self.low = plane("Panel_low")
        select(self.low)
        self.mat = material_recipe.apply_base(self.context, resolution=32)
        self.stack = self.mat.paint_stack
        self.options = self.context.scene.material_bake

    def choose(self, *names):
        for role in bake.MAPS:
            setattr(self.options, bake.switch(role), role in names)

    def test_preflight(self):
        settings = self.options
        self.choose('NORMAL', 'AO')
        self.assertEqual({'FINISHED'}, bpy.ops.material.check_bake())
        self.assertEqual(bake.estimate(bake.prepare(self.context, settings), bake.roles(settings)), 32*32*2*16)
        settings.resolution = 64
        self.assertEqual({'CANCELLED'}, bpy.ops.material.check_bake())
        settings.resolution = 0
        settings.high = plane("Source")
        settings.cage = mesh("Cage", [(0, 0, 0), (1, 0, 0), (0, 1, 0)], [(0, 1, 2)])
        with self.assertRaisesRegex(ValueError, "cage topology"):
            bake.prepare(self.context, settings)
        settings.cage = None
        self.low.data.vertices[1].co = self.low.data.vertices[0].co
        self.low.data.update()
        with self.assertRaisesRegex(ValueError, "degenerate"):
            bake.prepare(self.context, settings)
        self.low.data.uv_layers.remove(self.low.data.uv_layers.active)
        self.assertEqual({'CANCELLED'}, bpy.ops.material.check_bake())
        self.assertFalse(self.stack.maps)

    def test_overlaps_and_winding(self):
        verts = [(0, 0, 0), (1, 0, 0), (0, 1, 0), (1, 1, 0)]
        a = mesh("Inconsistent", verts, [(0, 1, 2), (1, 2, 3)])
        with self.assertRaisesRegex(ValueError, "inconsistent"):
            bake.check_mesh(a.data, a.name)
        b = mesh("Overlap", verts, [(0, 1, 2), (2, 1, 3)], [(0, 0), (1, 0), (0, 1)] * 2)
        with self.assertRaisesRegex(ValueError, "overlap"):
            bake.check_mesh(b.data, b.name, slots={0})
        bake.check_mesh(b.data, b.name, slots={0}, allow_overlap=True)

    def test_pairs(self):
        options = self.options
        options.match = 'NAME'
        high = plane("Panel_high", .02)
        ignored = plane("Other_high", .01)
        group = bpy.data.collections.new("Source meshes")
        group.objects.link(high)
        group.objects.link(ignored)
        options.sources = group
        options.occluders = bpy.data.collections.new("AO only")
        options.occluders.objects.link(ignored)
        t, = bake.prepare(self.context, options)
        pair, = bake.sources(t, options)
        self.assertEqual(pair.obj, high)
        self.assertEqual(list(bake.instances(options.occluders))[0].obj, ignored)
        other = plane("Panel_high")
        group.objects.link(other)
        with self.assertRaisesRegex(ValueError, "multiple matches"):
            bake.prepare(self.context, options)
        group.objects.unlink(other)
        options.low_suffix = "_low"
        options.high_suffix = "_unavailable"
        with self.assertRaisesRegex(ValueError, "no match"):
            bake.prepare(self.context, options)
        options.high_suffix = "_high"
        empty = bpy.data.objects.new("Translated", None)
        empty.instance_type = 'COLLECTION'
        empty.instance_collection = group
        empty.location.x = 4
        group.instance_offset.x = 1
        parent = bpy.data.collections.new("Instances")
        self.context.scene.collection.children.link(parent)
        parent.objects.link(empty)
        self.context.view_layer.update()
        options.sources = parent
        source, = bake.sources(t, options)
        self.assertEqual(source.matrix.translation.x, 3)

    def image(self, role):
        image = self.stack.maps[role].image
        self.assertTrue(image.packed_file)
        values = np.empty(len(image.pixels), np.float32)
        image.pixels.foreach_get(values)
        return values.reshape(image.size[1], image.size[0], 4)

    def test_projection(self):
        bpy.ops.mesh.primitive_cube_add(size=2)
        high = self.context.object
        high.location.z = -.96
        high.scale.x = high.scale.y = 1.03
        bevel = high.modifiers.new("Rounded", 'BEVEL')
        bevel.width = .15
        bevel.segments = 4
        select(self.low)
        high.select_set(True)
        self.options.use_selected = True
        self.choose('TANGENT_NORMAL')
        self.options.front = .001
        result = bake.bake(self.context)
        self.assertGreater(result['misses'], 300)
        self.assertEqual(self.image("RAY_ERRORS")[16, 16, 0], 1)
        self.options.extrusion = .12
        self.options.rear = .18
        self.assertEqual(bake.bake(self.context)['misses'], 0)
        normal = self.image('TANGENT_NORMAL')
        np.testing.assert_allclose(normal[16, 16], [.5, .5, 1, 1], atol=1e-5)
        self.assertGreater(normal[16, -1, 0], .6)
        for loop in self.low.data.uv_layers.active.uv:
            loop.vector.x = 1 - loop.vector.x
        self.low.data.update()
        self.options.cage = plane("Cage", .2)
        self.assertEqual(bake.bake(self.context)['misses'], 0)
        mirrored = self.image('TANGENT_NORMAL')
        np.testing.assert_allclose(mirrored[..., 0], 1-normal[:, ::-1, 0], atol=1e-4)
        self.stack.normal_convention = 'DIRECTX'
        bake.bake(self.context)
        np.testing.assert_allclose(self.image('TANGENT_NORMAL')[..., 1], 1-mirrored[..., 1], atol=1e-4)
        high.select_set(False)
        wrong = plane("Backface", .05)
        wrong.data.flip_normals()
        wrong.select_set(True)
        self.assertEqual(bake.bake(self.context)['wrong'], 32**2)

    def test_generator_defaults(self):
        self.options.match = 'NAME'
        self.assertEqual(bake.bake_roles(self.context, ['NORMAL'])['maps'], 1)
        self.assertEqual(bake.bake_roles(self.context, ['NORMAL'])['maps'], 0)
        self.assertEqual(self.options.match, 'NAME')

    def test_channels(self):
        from math import pi
        self.low.rotation_euler.x = pi/2
        self.low.scale[:] = (3, 2, .5)
        self.low.pass_index = 52
        self.mat.pass_index = 631
        field = self.low.data.attributes.new("Ink", 'INT', 'POINT')
        field.data.foreach_set("value", np.array([3, 6, 9, 3], np.int32))
        self.options.attribute = "Ink"
        self.choose('MATERIAL_ID', 'OBJECT_ID', 'POSITION', 'NORMAL', 'WORLD_NORMAL', 'COVERAGE', 'ATTRIBUTE')
        bake.bake(self.context)
        np.testing.assert_array_equal(self.image('MATERIAL_ID')[..., 0], 631)
        np.testing.assert_array_equal(self.image('OBJECT_ID')[..., 2], 52)
        np.testing.assert_array_equal(self.image('COVERAGE'), 1)
        self.assertEqual(set(np.unique(self.image('ATTRIBUTE')[..., 0])), {3, 6, 9})
        np.testing.assert_allclose(self.image('NORMAL')[7, 7], [.5, .5, 1, 1], atol=1e-5)
        np.testing.assert_allclose(self.image('WORLD_NORMAL')[2, 8], [.5, 0, .5, 1], atol=1e-5)
        np.testing.assert_allclose(self.image('POSITION')[0, 0, [0, 1]], [.5/32]*2, atol=1e-5)
        self.options.attribute = "Absent"
        with self.assertRaisesRegex(ValueError, "attribute"):
            bake.bake(self.context)
        self.assertEqual(self.image("MATERIAL_ID")[0, 0, 1], 631)

    def test_rays(self):
        self.choose('AO', 'BENT_NORMAL', 'THICKNESS')
        self.options.samples = 32
        bake.bake(self.context)
        np.testing.assert_array_equal(self.image('AO'), 1)
        np.testing.assert_array_equal(self.image('THICKNESS'), 0)
        np.testing.assert_allclose(self.image('BENT_NORMAL')[16, 16], [.5, .5, 1, 1])
        wall = mesh("Corner", [(0, -2, 0), (0, 2, 0), (0, 2, 1), (0, -2, 1)], [(0, 1, 2, 3)])
        self.options.occluders = bpy.data.collections.new("Occlusion")
        self.options.occluders.objects.link(wall)
        self.options.self_occlusion = False
        bake.bake(self.context)
        first = self.image('AO')
        self.assertLess(first[16, 16, 0], .8)
        self.assertGreater(self.image('BENT_NORMAL')[16, 16, 0], .55)
        bake.bake(self.context)
        np.testing.assert_array_equal(self.image('AO'), first)
        self.options.distance = .01
        bake.bake(self.context)
        np.testing.assert_array_equal(self.image('AO'), 1)
        slab = plane("Bottom", -.375)
        slab.data.flip_normals()
        slab.select_set(True)
        bpy.ops.object.join()
        self.options.overlap = True
        self.options.distance = .4
        self.choose('THICKNESS')
        bake.bake(self.context)
        np.testing.assert_allclose(self.image('THICKNESS')[..., 0], .375, atol=1e-5)
        self.options.distance = .25
        bake.bake(self.context)
        np.testing.assert_array_equal(self.image('THICKNESS'), 0)

    def test_relief(self):
        self.choose('HEIGHT', 'DISPLACEMENT', 'CURVATURE', 'CAVITY')
        self.options.high = plane('Offset', .035)
        bake.bake(self.context)
        np.testing.assert_allclose(self.image('HEIGHT')[..., 0], .035, atol=1e-6)
        np.testing.assert_allclose(self.image('DISPLACEMENT')[..., 2], .035, atol=1e-6)
        np.testing.assert_array_equal(self.image('CURVATURE')[..., 0], .5)
        self.options.high.location.z = -.05
        bake.bake(self.context)
        np.testing.assert_allclose(self.image('HEIGHT')[..., 0], -.015, atol=1e-6)

    def test_curvature(self):
        vertices = [(x, y, -abs(x)) for y in (-1, 1) for x in (-1, 0, 1)]
        low = mesh("Fold", vertices, [(0, 1, 4, 3), (1, 2, 5, 4)],
                   [(0, 0), (.5, 0), (.5, 1), (0, 1), (.5, 0), (1, 0), (1, 1), (.5, 1)])
        select(low)
        self.stack = material_recipe.apply_base(self.context, resolution=32).paint_stack
        self.choose('CURVATURE', 'CAVITY', 'NORMAL')
        bake.bake(self.context)
        crease = self.image('CURVATURE')
        self.assertGreater(crease[16, 15, 0], .75)
        self.assertEqual(crease[16, 4, 0], .5)
        self.options.curvature_source = 'NORMAL'
        self.choose('CURVATURE')
        bake.bake(self.context)
        self.assertGreater(self.image('CURVATURE')[16, 16, 0], .7)
        for face in low.data.polygons:
            face.use_smooth = True
        low.data.update()
        self.choose('CURVATURE', 'NORMAL')
        bake.bake(self.context)
        self.assertGreater(self.image('CURVATURE')[16, 16, 0], .5)
        self.options.curvature_source = 'GEOMETRY'
        self.options.radius_space = 'OBJECT'
        self.options.radius = .2
        for data in low.data.uv_layers.active.uv:
            data.vector.x *= .75
        for i in range(4, 8):
            low.data.uv_layers.active.uv[i].vector.x += .25
        for v in low.data.vertices:
            v.co.z *= -1
        low.data.update()
        self.choose('CAVITY', 'CURVATURE')
        bake.bake(self.context)
        cavity = self.image('CAVITY')
        self.assertGreater(cavity[16, 11, 0], .3)
        self.assertGreater(cavity[16, 20, 0], .3)
        self.assertFalse(cavity[:, 12:20, 3].any())

    def test_recess_wall_falloff(self):
        """A long wall must have the same crease profile across its entire width."""
        self.choose('CURVATURE', 'CAVITY')
        self.options.curvature_source = 'GEOMETRY'
        self.options.radius_space = 'TEXEL'
        self.options.radius = 6
        for split, skew in ((False, False), (True, False), (False, True)):
            with self.subTest(split=split, skew=skew):
                # Unfold the floor, wall and rim at one texel per unit. The split
                # wall also has coplanar edges two texels from either crease.
                profile = [(0, 0, 0), (32, 32, 0)]
                if split:
                    profile.extend([(34, 32, 2), (46, 32, 14)])
                profile.extend([(48, 32, 16), (56, 40, 16)])
                faces = []
                for segment in range(len(profile)-1):
                    i = 2*segment
                    if split:
                        faces.extend([(i, i+1, i+2), (i+2, i+1, i+3)])
                    else:
                        faces.append((i, i+1, i+3, i+2))
                # A disconnected sheet just above the floor is inside the
                # radius of the lower crease, but must stay flat.
                i = 2*len(profile)
                profile.extend([(58, 24, 1), (64, 30, 1)])
                faces.append((i, i+1, i+3, i+2))
                vertices = [(x, y, z) for _, y, z in profile for x in (0, 64)]
                uvs = [(j % 2, profile[j//2][0]/64) for face in faces for j in face]
                if skew:
                    uvs = [(.125 + x*.75 if y == .75 else x, y) for x, y in uvs]
                select(mesh("Recess", vertices, faces, uvs))
                self.stack = material_recipe.apply_base(self.context, resolution=64).paint_stack
                bake.bake(self.context)
                cavity = self.image('CAVITY')[..., 0]
                curvature = self.image('CURVATURE')[..., 0]
                if skew:
                    # The trapezoid's two triangles have different UV area ratios.
                    cavity, curvature = cavity[:, 9:55], curvature[:, 9:55]
                # 3.5 texels from either edge, on both sides of the diagonal.
                self.assertGreater(cavity[35].min(), .2)
                self.assertLess(curvature[35].max(), .4)
                self.assertGreater(curvature[44].min(), .6)
                np.testing.assert_allclose(np.ptp(curvature[32:48], axis=1), 0, atol=1e-5)
                np.testing.assert_allclose(np.ptp(cavity[32:48], axis=1), 0, atol=1e-5)
                for flat in (slice(38, 42), slice(58, 64)):
                    np.testing.assert_array_equal(curvature[flat], .5)
                    np.testing.assert_array_equal(cavity[flat], 0)

    def test_rim_junction(self):
        from bl_operators.material_bake_surface import Creases
        # A horizontal convex rim meets a vertical inward crease on the wall.
        vertices = [(0, 0, 0), (8, 0, 0), (8, 0, -8), (0, 0, -8),
                    (0, -8, 0), (8, -8, 0), (0, 8, 0), (0, 8, -8)]
        faces = [(0, 1, 2, 3), (0, 4, 5, 1), (0, 3, 7, 6)]
        obj = mesh("Corner", vertices, faces)
        tris = np.array([t.vertices[:] for t in obj.data.loop_triangles])
        creases = Creases(obj.data, np.array(vertices, float), tris)
        points = np.array([[.05, 0, -1], [4, 0, -1], [.05, 0, -5]])
        field = creases.sample(creases.region[0], points, 3)
        self.assertGreater(field[0, 0], 0)
        self.assertAlmostEqual(field[0, 0], field[1, 0])
        self.assertGreater(field[0, 1], 0)
        self.assertAlmostEqual(field[0, 1], field[2, 1])

    def test_cavity_past_rim_midpoint(self):
        # UV distance equals object distance. The outside lip is closer than
        # the floor crease for the upper half of the 16-texel wall.
        profile = [(0, 0), (32, 0), (32, 16), (48, 16)]
        vertices = [(x, y, z) for y, z in profile for x in (0, 64)]
        faces = [(i, i+1, i+3, i+2) for i in (0, 2, 4)]
        uv = [(i % 2, sum(profile[i//2])/64) for face in faces for i in face]
        select(mesh("Low Rim", vertices, faces, uv))
        self.stack = material_recipe.apply_base(self.context, resolution=64).paint_stack
        self.choose('CURVATURE', 'CAVITY')
        self.options.radius = 24
        bake.bake(self.context)
        cavity = self.image('CAVITY')[..., 0]
        self.assertGreater(cavity[47].min(), .2)
        np.testing.assert_allclose(cavity[32:48], cavity[16:32][::-1], atol=1e-6)
        np.testing.assert_array_equal(cavity[48:], 0)
        self.assertGreater(self.image('CURVATURE')[47, :, 0].min(), .8)

    def test_rebake_per_map(self):
        from bl_operators import paint_maps
        self.choose('CAVITY')
        self.options.radius = 64
        bake.bake(self.context)
        self.choose('CURVATURE')
        self.options.radius = 11
        bake.bake(self.context)
        expected = {e.name: e.signature for e in self.stack.maps}
        self.options.radius = 2
        self.choose('AO')
        self.assertEqual(bpy.ops.material.recipe_rebake(), {'FINISHED'})
        self.assertEqual(self.options.radius, 2)
        self.assertEqual({e.name: e.signature for e in self.stack.maps}, expected)
        paint_maps.validate_maps(self.context)
        self.assertFalse(any(e.stale for e in self.stack.maps))

    def test_projected_crease_endpoint(self):
        # A wall spans only the left half of the source plane's far edge.
        vertices = [(x, y, .01) for y in (-1, 1) for x in (-1, 0, 1)]
        vertices.extend([(-1, 1, 1), (0, 1, 1)])
        self.options.high = mesh("Half Wall", vertices, [(0, 1, 4, 3), (1, 2, 5, 4), (3, 4, 7, 6)])
        self.options.radius_space = 'OBJECT'
        self.options.radius = .25  # Four texels.
        self.choose('CAVITY')
        self.assertEqual(bake.bake(self.context)['misses'], 0)
        edge = self.image('CAVITY')[-1, :, 0]
        # Continue across the coplanar face, fading around the finite endpoint.
        self.assertGreater(edge[15], edge[17])
        self.assertGreater(edge[17], edge[19])
        self.assertGreater(edge[19], 0)
        np.testing.assert_array_equal(edge[20:], 0)

    def test_sculpt_inputs(self):
        from bl_operators import paint_maps
        data = self.low.data
        bpy.ops.ed.undo_push(message="Before Sculpt")
        self.assertEqual(bpy.ops.sculpt.sculptmode_toggle(), {'FINISHED'})
        self.assertEqual(bpy.ops.sculpt.layer_edit(action='ADD'), {'FINISHED'})
        bpy.ops.paint.mask_flood_fill(mode='VALUE', value=.25)
        bpy.ops.sculpt.layer_edit(action='MASK')
        bpy.ops.sculpt.sculptmode_toggle()
        layers = data["_bp_sculpt_layers"]
        item = layers["layer_1"]
        self.options.sculpt_layer = item['name']
        color = data.color_attributes.new("Pigment", 'FLOAT_COLOR', 'POINT')
        data.color_attributes.active_color = color
        for value in color.data:
            value.color = (.13, .25, .6, 1)
        for v in data.vertices:
            v.co.z = .125
        data.update()
        self.choose('SCULPT_MASK', 'SCULPT_COLOR', 'SCULPT_RELIEF')
        bake.bake(self.context)
        np.testing.assert_allclose(self.image('SCULPT_MASK')[..., 0], item['mask'][0])
        np.testing.assert_allclose(self.image('SCULPT_COLOR')[7, 7], [.13, .25, .6, 1], atol=1e-5)
        np.testing.assert_allclose(self.image('SCULPT_RELIEF')[..., 0], .125)
        paint_maps.validate_maps(self.context)
        self.assertFalse(any(m.stale for m in self.stack.maps))
        item['mask'][0] = 1 - item['mask'][0]
        data.update()
        self.context.view_layer.update()
        paint_maps.validate_maps(self.context)
        self.assertTrue(self.stack.maps['SCULPT_MASK'].stale)
        self.assertFalse(self.stack.maps['SCULPT_COLOR'].stale)
        paint_maps.sculpt_bake(data, {0}, self.stack, 'RELIEF')
        self.assertEqual(paint_maps.sculpt_refresh(data, {0}, self.stack, False), 0)
        data.vertices[0].co.z += .1
        data.update()
        self.assertEqual(paint_maps.sculpt_refresh(data, {0}, self.stack, True), 1)
        self.assertEqual(paint_maps.sculpt_refresh(data, {0}, self.stack, False), 0)
        self.low.modifiers.new("Topology", 'TRIANGULATE')
        with self.assertRaisesRegex(ValueError, "matching Mesh"):
            bake.bake(self.context)

    def test_stale(self):
        from bl_operators import paint_maps
        self.choose('NORMAL')
        self.options.high = plane('High', .015)
        bake.bake(self.context)
        entry = self.stack.maps['NORMAL']
        first = entry.image
        self.assertFalse(material_recipe.bind_maps(self.context, self.stack, ['NORMAL']))
        self.assertEqual(entry.image, first)
        for changed in ('transform', 'modifier', 'topology', 'source'):
            if changed == 'transform':
                self.options.high.location.z = .001
            elif changed == 'modifier':
                self.options.high.modifiers.new("Displace", 'DISPLACE').strength = .01
            elif changed == 'topology':
                self.low.modifiers.new("Triangulate", 'TRIANGULATE')
            else:
                self.options.high = plane("New source", .015)
            self.context.view_layer.update()
            paint_maps.validate_maps(self.context)
            self.assertTrue(entry.stale, changed)
            bake.bake(self.context)
            self.assertFalse(entry.stale)

    def test_sparse_tiles(self):
        from bl_operators.material_bake_tiles import dilate, halo
        obj = plane("Crossing")
        for loop in obj.data.uv_layers.active.uv:
            loop.vector = (.33 + loop.vector.x, .33 + loop.vector.y)
        obj.data.update()
        mat = bpy.data.materials.new("Crossing")
        obj.data.materials.append(mat)
        select(obj)
        stack = mat.paint_stack
        stack.resolution = 32
        stack.tile_list = '1001,1002,1011'
        self.assertEqual({'FINISHED'}, bpy.ops.material.paint_stack_setup(editable=True))
        mat.pass_index = 443
        self.low.select_set(True)
        self.options.scope = 'SELECTED'
        self.options.supersample = '2'
        self.options.padding = 2
        self.choose('MATERIAL_ID', 'NORMAL', 'POSITION', 'COVERAGE')
        self.assertEqual(bake.bake(self.context)['maps'], 16)
        self.assertEqual(len(self.stack.maps), 4)
        self.stack = stack
        self.assertNotIn('COVERAGE.1012', stack.maps)
        self.assertTrue(self.image("COVERAGE.1011")[0, 20, 3])
        self.assertTrue(self.image("COVERAGE.1002")[20, 0, 3])
        self.assertEqual(self.image("COVERAGE")[20, 10, 3], .5)
        self.assertEqual(self.image("MATERIAL_ID")[20, 10, 0], 443)
        self.assertEqual(self.image("MATERIAL_ID")[20, 9, 0], 443)
        self.assertEqual(self.image("MATERIAL_ID")[20, 9, 3], 0)
        positions = self.image("POSITION.1002")[20, 0, 0] - self.image("POSITION")[20, -1, 0]
        self.assertAlmostEqual(positions, 1/32, places=5)
        self.options.scope = 'ACTIVE'
        self.options.tiles = '1012'
        with self.assertRaisesRegex(ValueError, "distinct tiles"):
            bake.bake(self.context)
        self.options.tiles = '1011'
        self.assertEqual(bake.bake(self.context)['skipped'], 4)
        left = np.zeros((8, 8, 4), np.float32)
        right = left.copy()
        left[:, -1] = (1, 0, 0, 1)
        right[:, 3] = (0, 1, 0, 1)
        result = dilate({1001: left, 1002: right}, 1002, 2)
        np.testing.assert_array_equal(result[3, 0], (1, 0, 0, 0))
        np.testing.assert_array_equal(result[3, 2], (0, 1, 0, 0))
        self.assertFalse(halo({1010: left, 1011: right}, 1011, 1)[:, 0].any())

    def test_incremental(self):
        self.choose('NORMAL', 'AO', 'OBJECT_ID')
        self.assertEqual(bake.bake(self.context)['maps'], 3)
        before = {m.name: m.image.session_uid for m in self.stack.maps}
        self.assertEqual(bake.bake(self.context)['skipped'], 3)
        self.options.samples += 1
        self.assertEqual(bake.bake(self.context)['maps'], 1)
        changed = [m.name for m in self.stack.maps if m.image.session_uid != before[m.name]]
        self.assertEqual(changed, ['AO'])
        self.low.pass_index = 32
        self.assertEqual(bake.bake(self.context)['maps'], 1)
        self.options.incremental = False
        self.assertEqual(bake.bake(self.context)['maps'], 3)

    def test_atomic(self):
        from unittest.mock import patch
        from bl_operators import material_bake_queue as queue, paint_stack
        self.stack = material_recipe.apply_steel(self.context, resolution=32).paint_stack
        paint_stack.add_mask(self.stack.active)
        mask = self.stack.active.mask
        mask.pixels[3] = 0
        mask.update()
        anchor = self.stack.layers[-1].effects[0].anchor_uid
        other = plane("Second")
        select(other)
        second = material_recipe.apply_base(self.context, resolution=32).paint_stack
        self.low.select_set(True)
        self.options.scope = 'SELECTED'
        self.choose('CURVATURE', 'AO')
        bake.bake(self.context)
        before = [(m.name, m.image, m.signature) for s in (self.stack, second) for m in s.maps]
        images = set(bpy.data.images)

        def verify():
            self.assertEqual(images, set(bpy.data.images))
            self.assertEqual(before, [(m.name, m.image, m.signature) for s in (self.stack, second) for m in s.maps])
            self.assertEqual(self.stack.layers[-1].effects[0].anchor_uid, anchor)
            self.assertEqual(self.stack.active.mask, mask)
            self.assertEqual(mask.pixels[3], 0)

        self.options.samples += 3
        self.options.radius += 1
        timeline = []
        with self.assertRaises(queue.Cancelled):
            bake.bake(self.context, progress=lambda amount, label: timeline.append(amount),
                      cancel=lambda: bool(timeline and timeline[-1] >= .5))
        self.assertEqual(timeline[-1], .5)
        verify()
        assign = queue._assign

        def fail_second(item, image, key):
            if item.id_data == second.id_data:
                raise RuntimeError("Simulated interruption")
            assign(item, image, key)

        with patch.object(queue, '_assign', fail_second), self.assertRaisesRegex(RuntimeError, "interruption"):
            bake.bake(self.context)
        verify()
        self.assertEqual(bake.bake(self.context)['maps'], 4)
        self.assertEqual(self.stack.active.mask, mask)
        self.assertEqual(self.stack.layers[-1].effects[0].anchor_uid, anchor)

    def test_preset_background(self):
        import tempfile
        from pathlib import Path
        self.choose('MATERIAL_ID', 'NORMAL', 'AO')
        self.mat.pass_index = 53
        settings = self.options
        settings.samples = 11
        settings.supersample = '2'
        settings.padding = 2
        preset = bpy.ops.material.bake_preset
        self.assertEqual(preset(action='SAVE', name="Study"), {'FINISHED'})
        self.assertEqual(preset(action='SAVE', name="Study"), {'CANCELLED'})
        settings.samples = 3
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / "source.blend")
            bpy.ops.wm.save_as_mainfile(filepath=path)
            settings.samples = 11
            self.assertEqual(bpy.ops.material.bake_setup(), {'FINISHED'})
            before = {m.name: self.image(m.name) for m in self.stack.maps}
            bpy.ops.wm.read_factory_settings(use_empty=True)
            bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
            self.stack = bpy.context.object.active_material.paint_stack
            self.assertFalse(self.stack.maps)
            self.assertEqual(preset(action='APPLY'), {'FINISHED'})
            self.assertEqual(bpy.context.scene.material_bake.samples, 11)
            self.assertEqual(bpy.ops.material.bake_setup(), {'FINISHED'})
            for name, pixels in before.items():
                np.testing.assert_array_equal(self.image(name), pixels)
            self.assertEqual(preset(action='REMOVE'), {'FINISHED'})


if __name__ == "__main__":
    if not unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(BakeTest)).wasSuccessful():
        raise AssertionError("Material bake test failed")
