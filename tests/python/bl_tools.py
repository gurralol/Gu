# SPDX-License-Identifier: GPL-2.0-or-later

"""Exercise the scene tool stack without invoking character generation."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import bpy
from bl_ui.space_tools import anatomy_status


class TestTools(unittest.TestCase):
    def setUp(self):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        self.scene = bpy.context.scene
        self.area = next(a for a in bpy.context.screen.areas if a.type == 'VIEW_3D')
        self.area.type = 'TOOLS'
        self.assertIsInstance(self.area.spaces.active, bpy.types.SpaceTools)

    def mesh(self, name, collection):
        obj = bpy.data.objects.new(name, bpy.data.meshes.new(name))
        collection.objects.link(obj)
        return obj

    def add(self, kind='CHARACTER'):
        self.assertEqual(bpy.ops.scene.blendphys_tool_add(kind=kind), {'FINISHED'})
        return self.scene.blendphys_tools[-1]

    def edit(self, index, action, result='FINISHED'):
        self.assertEqual(bpy.ops.scene.blendphys_tool_edit(index=index, action=action), {result})

    def test_stack(self):
        tools = self.scene.blendphys_tools
        self.assertEqual(len(tools), 0)
        first = self.add()
        first.name = "Mira"
        first.character.voxel_size = 0.125
        first.character.auto_prepare = False
        body = self.mesh("Body", self.scene.collection)
        first.character.body = body
        self.add().name = "Jonas"
        self.edit(0, 'DUPLICATE')
        self.assertEqual([item.name for item in tools], ["Mira", "Mira.001", "Jonas"])
        self.assertEqual(tools[1].character.body, body)
        self.assertFalse(tools[1].character.auto_prepare)
        self.assertEqual(tools[1].character.voxel_size, 0.125)
        tools[1].character.voxel_size = 0.25
        tools[1].character.body = None
        self.assertEqual(tools[0].character.voxel_size, 0.125)
        self.assertEqual(tools[0].character.body, body)
        self.edit(0, 'UP', 'CANCELLED')
        self.edit(2, 'DOWN', 'CANCELLED')
        self.edit(-1, 'REMOVE', 'CANCELLED')
        self.edit(2, 'UP')
        self.edit(0, 'DOWN')
        self.assertEqual([item.name for item in tools], ["Jonas", "Mira", "Mira.001"])
        self.edit(1, 'REMOVE')
        self.assertIn(body.name, self.scene.objects)
        self.assertFalse(body.modifiers)
        self.assertIsNone(self.scene.blendphys_character)
        self.assertFalse(bpy.data.scenes.new("Other").blendphys_tools)

    def test_garment_setup(self):
        body = self.mesh("Body", self.scene.collection)
        tools = self.scene.blendphys_tools
        shirt = self.add('GARMENT')
        self.assertIsNone(shirt.garment.character)
        self.assertEqual(shirt.garment.fabric, 'COTTON')
        shirt.name = "Shirt"
        mira = self.add()
        mira.name = "Mira"
        mira.character.body = body
        mira.uid = ""  # Character created before garment references existed.
        self.assertEqual(bpy.ops.scene.garment_character(garment=0, character=1), {'FINISHED'})
        self.assertTrue(tools[1].uid)
        self.assertEqual(bpy.ops.scene.garment_character(garment=0, character=0), {'CANCELLED'})
        self.edit(0, 'DUPLICATE')
        tools[1].name = "Trousers"
        tools[1].garment.fabric = 'DENIM'
        tools[1].expanded = False
        self.edit(2, 'UP')
        tools[1].name = "Renamed"
        self.edit(1, 'DUPLICATE')
        self.assertEqual(len({t.uid for t in tools}), 4)
        with TemporaryDirectory() as folder:
            path = str(Path(folder) / "Garments.blend")
            bpy.ops.wm.save_as_mainfile(filepath=path)
            bpy.ops.wm.open_mainfile(filepath=path, load_ui=True)
        tools = bpy.context.scene.blendphys_tools
        self.assertEqual([t.name for t in tools], ["Shirt", "Renamed", "Renamed.001", "Trousers"])
        self.assertEqual(tools[0].garment.fabric, 'COTTON')
        self.assertEqual(tools[3].garment.fabric, 'DENIM')
        self.assertFalse(tools[3].expanded)
        for i in (0, 3):
            self.assertEqual(tools[i].garment.character, tools[1])
        self.edit(0, 'REMOVE')
        self.assertEqual(tools[2].garment.character, tools[0])
        self.edit(0, 'REMOVE')
        self.assertIsNone(tools[1].garment.character)
        self.assertEqual(tools[1].garment.fabric, 'DENIM')
        self.assertEqual(list(bpy.context.scene.objects), [bpy.data.objects["Body"]])
        self.assertFalse(bpy.data.objects["Body"].modifiers)

    def garment_action(self, tool, action, index=-1):
        with bpy.context.temp_override(area=self.area):
            result = bpy.ops.scene.garment_edit(tool_uid=tool.uid, action=action, index=index)
        self.assertEqual(result, {'FINISHED'})

    def test_sew_patterns(self):
        import bmesh

        tool = self.add('GARMENT')
        g = tool.garment
        for _ in range(2):
            self.garment_action(tool, 'ADD')
        a, b = [p.obj for p in g.patterns]
        self.garment_action(tool, 'EDIT', 0)
        mesh = bmesh.from_edit_mesh(a.data)
        mesh.verts.ensure_lookup_table()
        mesh.verts[0].co.x += .01
        bmesh.update_edit_mesh(a.data)
        self.garment_action(tool, 'FINISH')
        self.assertAlmostEqual(a.data.vertices[0].co.x, -.3)
        self.garment_action(tool, 'EDIT')
        for obj, count in ((a, 2), (b, 1), (b, 2)):
            mesh = bmesh.from_edit_mesh(obj.data)
            for edge in mesh.edges:
                if edge.is_boundary and all(v.index <= count for v in edge.verts):
                    edge.select_set(True)
            bmesh.update_edit_mesh(obj.data)
            if count == 1:
                with self.assertRaisesRegex(RuntimeError, "Match edge counts"):
                    self.garment_action(tool, 'SEW')
                self.assertFalse(g.seams)
        self.garment_action(tool, 'SEW')
        self.assertEqual(list(g.seams[0].pairs()), [(0, 0), (1, 1), (2, 2)])
        self.garment_action(tool, 'REVERSE', 0)
        self.assertEqual(list(g.seams[0].pairs()), [(0, 2), (1, 1), (2, 0)])
        self.edit(0, 'DUPLICATE')
        duplicate = self.scene.blendphys_tools[1]
        other = duplicate.garment
        self.assertNotEqual(other.patterns[0].obj.data, a.data)
        self.assertEqual(other.seams[0].first, other.patterns[0].obj)
        self.garment_action(duplicate, 'REMOVE', 0)
        self.assertFalse(other.seams)
        self.assertEqual(len(g.seams), 1)
        self.garment_action(tool, 'UNLINK', 0)
        self.assertFalse(g.seams)
        self.assertIn(a.name, self.scene.objects)

    def test_shirt_fitting(self):
        from math import cos, sin, tau

        body = self.mesh("Form", self.scene.collection)
        rings = ((.1, .17, .12), (.45, .208, .129), (.58, .16, .099), (.75, .174, .107),
                 (.85, .207, .12), (.94, .21, .107), (.99, .201, .089), (1.02, .16, .078),
                 (1.04, .07, .07), (1.12, .063, .065), (1.16, .06, .06))
        verts, faces = [], []
        for j, (z, x, y) in enumerate(rings):
            for i in range(32):
                verts.append((x * cos(tau * i / 32), y * sin(tau * i / 32), z))
                if j:
                    k, n = 32 * j + i, 32 * j + (i + 1) % 32
                    faces.append((k - 32, n - 32, n, k))
        faces.extend((tuple(reversed(range(32))), tuple(range(len(verts) - 32, len(verts)))))
        body.data.from_pydata(verts, [], faces)
        self.add().character.body = body
        tool = self.add('GARMENT')
        bpy.ops.scene.garment_character(garment=1, character=0)
        g = tool.garment
        g.shoulder_height = .91
        self.garment_action(tool, 'SHIRT')
        self.assertEqual(len(g.seams), 4)
        a, b = [p.obj for p in g.patterns]
        flat = [v.co.copy() for v in a.data.vertices]
        self.garment_action(tool, 'ARRANGE')
        self.assertLess(a.location.y, -.129)
        self.assertGreater(b.location.y, .129)
        self.garment_action(tool, 'SIMULATE')
        self.assertTrue(a.hide_get())
        self.assertFalse(body.modifiers)
        self.assertEqual(g.result.modifiers[0].type, 'CLOTH')
        stitches = [e.vertices[:] for e in g.result.data.edges if e.is_loose]
        self.assertEqual(len(stitches), 42)
        for frame in (25, 40):
            self.scene.frame_set(frame)
            mesh = g.result.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
            co = [v.co.copy() for v in mesh.vertices]
            self.assertLess(max((co[i] - co[j]).length for i, j in stitches), .005)
            self.assertTrue(all(.25 < v.z < 1.2 for v in co))
            self.assertGreater(max(v.z for v in co), 1.0)
        with TemporaryDirectory() as folder:
            path = str(Path(folder) / "Fitting.blend")
            bpy.ops.wm.save_as_mainfile(filepath=path)
            bpy.ops.wm.open_mainfile(filepath=path, load_ui=True)
        self.scene = bpy.context.scene
        self.area = next(a for a in bpy.context.screen.areas if a.type == 'TOOLS')
        tool = self.scene.blendphys_tools[1]
        g = tool.garment
        self.assertIsNotNone(g.result)
        self.garment_action(tool, 'RESET')
        self.assertEqual(len(self.scene.physics_groups), 1)
        self.assertEqual(len(self.scene.objects), 3)
        a = g.patterns[0].obj
        self.assertFalse(a.hide_get())
        self.assertEqual(flat, [v.co for v in a.data.vertices])
        self.assertEqual(len(g.seams), 4)
        a.data.vertices.add(1)
        with self.assertRaisesRegex(RuntimeError, "topology changed"):
            self.garment_action(tool, 'SIMULATE')
        self.assertEqual(len(self.scene.objects), 3)

    def test_pattern_editor(self):
        from bl_operators import pattern_design as design
        from bl_ui import space_pattern as editor

        tool = self.add('GARMENT')
        self.garment_action(tool, 'SLEEVED')
        g = tool.garment
        front, back, right, left = [p.obj for p in g.patterns]
        self.assertEqual(len(g.seams), 10)
        self.assertEqual(right.data, left.data)
        self.assertLess(left.scale.x, 0)
        bpy.context.view_layer.update()
        for seam in g.seams:
            a, b = design.seam_lengths(seam)
            self.assertAlmostEqual(a, b, places=5)
        self.area.type = 'PATTERN'
        self.assertIsInstance(self.area.spaces.active, bpy.types.SpacePattern)
        self.area.spaces.active.zoom = 1.25
        self.area.spaces.active.offset = (23, -12)
        with bpy.context.temp_override(area=self.area):
            self.assertEqual(editor.current(bpy.context), tool)
            self.assertEqual(editor.active_piece(bpy.context, g).obj, front)
            editor.select(bpy.context, right)
            self.assertEqual(bpy.context.active_object, right)
            bpy.ops.pattern.piece(action='SIZE', width=.24, length=.52)
            self.assertAlmostEqual(design.dimensions(left)[0], .24)
            bpy.ops.pattern.piece(action='UNLINK')
            self.assertNotEqual(right.data, left.data)
            bpy.ops.pattern.piece(action='SIZE', width=.26, length=.57)
            self.assertAlmostEqual(design.dimensions(left)[0], .24)
            self.assertAlmostEqual(design.dimensions(right)[0], .26)
            bpy.ops.pattern.piece(action='MIRROR')
            self.assertEqual(bpy.context.active_object.data, right.data)
            self.assertLess(bpy.context.active_object.scale.x, 0)
            editor.select(bpy.context, front)
        mark = design.marks(front.data)[0]
        before = front.data.vertices[mark['path'][3]].co.copy()
        point = before.copy()
        point.x += .03
        editor.apply_move(front, None, point, (0, 0))
        self.assertNotEqual(before, front.data.vertices[mark['path'][3]].co)
        a, b = design.seam_lengths(g.seams[7])
        self.assertGreater(abs(a - b), .00001)
        with TemporaryDirectory() as folder:
            path = str(Path(folder) / "Design.blend")
            bpy.ops.wm.save_as_mainfile(filepath=path)
            bpy.ops.wm.open_mainfile(filepath=path, load_ui=True)
        area = next(a for a in bpy.context.screen.areas if a.type == 'PATTERN')
        self.assertEqual(area.spaces.active.zoom, 1.25)
        self.assertEqual(tuple(area.spaces.active.offset), (23, -12))
        g = bpy.context.scene.blendphys_tools[0].garment
        self.assertEqual(g.patterns[2].obj.data, g.patterns[4].obj.data)
        self.assertEqual(len(design.marks(g.patterns[0].obj.data)), 5)

    def test_internal_shaping(self):
        from bl_operators import pattern_design as design
        from bl_operators.garment import cloth_geometry

        tool = self.add('GARMENT')
        self.garment_action(tool, 'SLEEVED')
        g = tool.garment
        panels = [p.obj for p in g.patterns]
        front, back = panels[:2]
        original = [v.co.copy() for v in back.data.vertices]
        coords, faces, darts = design.shape_panel(front)
        self.assertEqual(len(darts), 20)
        self.assertTrue(all(i != j for i, j in darts))
        design.add_mark(back, 'CUT', 2 * 21 + 4, 10 * 21 + 4)
        design.add_mark(back, 'FOLD', 2 * 21 + 8, 12 * 21 + 8)
        shaped, faces, _ = design.shape_panel(back)
        self.assertEqual(len(shaped), len(original) + 7)
        self.assertEqual(len(faces), len(back.data.polygons))
        self.assertGreater(max(abs(v.y) for v in shaped), .01)
        self.assertEqual([v.co for v in back.data.vertices], original)
        coords, stitches, faces = cloth_geometry(panels, g)
        self.assertEqual(len(coords), 1351)
        self.assertEqual(len(stitches), 120)
        self.assertLess(max(max(f) for f in faces), len(coords))
        self.assertLess(max(max(pair) for pair in stitches), len(coords))
        with self.assertRaisesRegex(ValueError, "overlapping"):
            design.add_mark(back, 'DART', 2 * 21 + 8, 12 * 21 + 8)
        back.data.vertices.add(1)
        with self.assertRaisesRegex(ValueError, "Topology changed"):
            design.shape_panel(back)

    def test_tailoring(self):
        from bl_operators import garment

        tool = self.add('GARMENT')
        g = tool.garment
        g.columns, g.rows = 10, 12
        self.garment_action(tool, 'ADD')
        g.columns = 14
        self.garment_action(tool, 'ADD')
        a, b = [p.obj for p in g.patterns]
        g.gather = True
        seam = garment.pair_edges(g, "Gather", a, b, list(range(11)), list(range(15)))
        self.assertEqual(len(list(seam.pairs())), 15)
        self.assertEqual(len(set(i for i, j in seam.pairs())), 11)
        seam.allowance = .01
        seam.style = 'DOUBLE'
        coords, stitches, faces = garment.cloth_geometry([a, b], g)
        self.assertEqual(len(stitches), 30)
        self.assertEqual(len(coords), 26 * 14)
        self.assertEqual(len(faces), 24 * 13)
        self.assertEqual(len(a.data.vertices), 11 * 13)
        seam.style = 'PLAIN'
        seam.closure = 'BUTTONS'
        seam.spacing = 4
        self.assertEqual(len(list(seam.pairs())), 4)
        seam.closure = 'SNAPS'
        seam.closed = 0
        self.assertFalse(list(seam.pairs()))
        self.edit(0, 'DUPLICATE')
        other = self.scene.blendphys_tools[1].garment
        self.assertAlmostEqual(other.seams[0].allowance, .01)
        self.assertEqual(other.seams[0].closure, 'SNAPS')

    def test_garment_finish(self):
        from bl_operators import garment_finish, pattern_design

        bpy.ops.mesh.primitive_uv_sphere_add(segments=16, ring_count=12, radius=.16, location=(0, 0, .8))
        body = bpy.context.object
        self.add().character.body = body
        t = self.add('GARMENT')
        bpy.ops.scene.garment_character(garment=1, character=0)
        g = t.garment
        g.columns, g.rows, g.frames = 8, 10, 2
        g.hem = g.stitching = g.follow_deformation = True
        g.thickness = .002
        g.resolution = 64
        self.garment_action(t, 'SHIRT')
        self.garment_action(t, 'ARRANGE')
        groups = len(bpy.data.node_groups)
        self.garment_action(t, 'SIMULATE')

        def uvs():
            return [point.vector[:] for point in g.result.data.uv_layers["Pattern"].uv]

        original = uvs()
        self.assertTrue(all(0 < x < 1 and 0 < y < 1 for x, y in original))
        self.assertTrue(all(any(edge.value for edge in g.result.data.attributes[attr].data)
                            for attr in ("garment_seam", "garment_hem")))
        self.assertEqual([m.type for m in g.form.modifiers], ['NODES', 'COLLISION'])
        self.garment_action(t, 'FINISHING')
        self.assertEqual([m.type for m in g.result.modifiers], ['CLOTH', 'SOLIDIFY', 'NODES'])
        self.assertEqual(len(bpy.data.node_groups), groups + 2)
        graph = bpy.context.evaluated_depsgraph_get()
        count = len(g.result.evaluated_get(graph).data.vertices)
        self.assertGreater(count, len(g.result.data.vertices) * 2)
        self.scene.frame_set(4)
        self.assertEqual(count, len(g.result.evaluated_get(graph).data.vertices))
        garment_finish.setup_paint(bpy.context, g)
        mat = g.material
        stack = mat.native_paint
        layer = next(e for e in stack.entries if e.kind == 'LAYER')
        self.assertEqual(bpy.ops.paint.native_layer(action='MASK', uid=layer.uid), {'FINISHED'})
        with TemporaryDirectory() as temp:
            path = Path(temp) / "maps"
            self.assertEqual(bpy.ops.paint.native_export(directory=str(path)), {'FINISHED'})
            self.assertTrue((path / "normal.exr").exists())
        self.garment_action(t, 'RESET')
        self.assertEqual(len(bpy.data.node_groups), groups)
        piece = g.patterns[0].obj
        width, height = pattern_design.dimensions(piece)
        pattern_design.resize(piece, width * 1.03, height)
        self.garment_action(t, 'SIMULATE')
        self.assertEqual(uvs(), original)
        self.assertEqual(g.result.active_material, mat)
        g.hem = g.stitching = False
        g.thickness = 0
        self.garment_action(t, 'FINISHING')
        self.assertEqual([m.type for m in g.result.modifiers], ['CLOTH'])
        self.garment_action(t, 'RESET')

    def test_outfit_closures(self):
        bpy.ops.mesh.primitive_uv_sphere_add(segments=16, ring_count=12, radius=.16, location=(0, 0, .8))
        body = bpy.context.object
        self.add().character.body = body
        for i, starter in enumerate(('TROUSERS', 'SHIRT', 'JACKET'), 1):
            t = self.add('GARMENT')
            bpy.ops.scene.garment_character(garment=i, character=0)
            g = t.garment
            g.in_outfit = True
            g.columns, g.rows, g.frames = 8, 10, 2
            self.garment_action(t, starter)
            g.layer = i - 1
            g.fabric = 'JERSEY' if i == 2 else 'WOOL'
            self.garment_action(t, 'ARRANGE')
        self.garment_action(t, 'OUTFIT')
        tools = self.scene.blendphys_tools
        self.assertEqual(len(self.scene.physics_groups), 2)
        for i in range(1, 4):
            garment = tools[i].garment
            self.assertEqual(garment.form, g.form)
            self.assertEqual(garment.result.modifiers[0].settings.fabric_layer, i - 1)
        pants = tools[1].garment.result.modifiers[0].settings
        self.assertEqual(pants.vertex_group_mass, "Waistband")
        self.assertEqual(pants.vertex_group_shrink, "Elastic")
        self.assertGreater(g.result.modifiers[0].settings.bending_stiffness,
                           tools[2].garment.result.modifiers[0].settings.bending_stiffness)

        def count():
            return sum(e.is_loose for e in g.result.data.edges)
        closed = count()
        for amount in (0, .5, 1):
            result = bpy.ops.scene.garment_edit(tool_uid=t.uid, action='FASTEN',
                                                index=len(g.seams) - 1, amount=amount)
            self.assertEqual(result, {'FINISHED'})
            self.assertEqual(count(), closed - 11 + round(11 * amount))
        self.garment_action(tools[1], 'RESET')
        self.assertEqual(len(self.scene.physics_groups), 1)
        self.assertTrue(all(not t.garment.result for t in tools))
        self.assertFalse(body.modifiers)

    def test_anatomy_inputs(self):
        context = bpy.context
        settings = self.add().character
        self.assertEqual(anatomy_status(context, settings)[0], 'INFO')
        body = self.mesh("Outer", self.scene.collection)
        settings.body = body
        skeleton = bpy.data.collections.new("Skeleton")
        muscles = bpy.data.collections.new("Muscles")
        self.scene.collection.children.link(skeleton)
        self.scene.collection.children.link(muscles)
        settings.skeleton = skeleton
        settings.muscles = muscles
        bone = self.mesh("Bone", skeleton)
        muscle = self.mesh("Muscle", muscles)
        context.view_layer.update()
        self.assertEqual(anatomy_status(context, settings)[0], 'ERROR')
        bone.modifiers.new("Collision", 'COLLISION')
        muscle.data.from_pydata(
            [(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)], [], [(0, 1, 2)],
        )
        muscle.data.attributes.new(".blendphys_tet_center", 'INT', 'FACE').data[0].value = 3
        soft = muscle.modifiers.new("Muscle", 'TETRAHEDRAL_SOFT_BODY')
        soft.use_collision = True
        self.assertEqual(anatomy_status(context, settings)[0], 'CHECKMARK')
        soft.use_collision = False
        self.assertEqual(anatomy_status(context, settings)[0], 'ERROR')
        self.assertFalse(body.blendphys_setup.generated)
        self.assertIsNone(body.blendphys_setup.skeleton)

    def test_save_reload(self):
        body = self.mesh("Body", self.scene.collection)
        first = self.add()
        first.name = "Test Character"
        first.character.body = body
        first.character.bridge_distance = 0.25
        first.character.show_fascia = True
        self.add().expanded = False
        self.area.type = 'OUTLINER'
        self.area.type = 'TOOLS'
        with TemporaryDirectory() as folder:
            path = str(Path(folder) / "Tools.blend")
            bpy.ops.wm.save_as_mainfile(filepath=path)
            bpy.ops.wm.open_mainfile(filepath=path, load_ui=True)
        self.assertIn('TOOLS', [a.type for a in bpy.context.screen.areas])
        first, second = bpy.context.scene.blendphys_tools
        self.assertEqual(first.name, "Test Character")
        self.assertEqual(first.character.body, bpy.data.objects["Body"])
        self.assertEqual(first.character.bridge_distance, 0.25)
        self.assertTrue(first.character.show_fascia)
        self.assertFalse(second.expanded)


if __name__ == "__main__":
    unittest.main(argv=[__file__])
