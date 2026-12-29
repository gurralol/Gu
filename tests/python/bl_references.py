# SPDX-FileCopyrightText: 2026 Blender Authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Run with blender -b --factory-startup --python-exit-code 1 --python bl_references.py."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import bpy


def window_region(area):
    return next(region for region in area.regions if region.type == 'WINDOW')


def make_png(path, width, height):
    image = bpy.data.images.new(path.stem, width, height)
    image.generated_color = (0.25, 0.75, 0.5, 1)
    image.filepath_raw = str(path)
    image.file_format = 'PNG'
    image.save()
    bpy.data.images.remove(image)


class TestReferences(unittest.TestCase):
    def setUp(self):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        self.area = next(a for a in bpy.context.screen.areas if a.type == 'VIEW_3D')
        self.area.type = 'REFERENCES'
        self.space = self.area.spaces.active
        self.assertIsInstance(self.space, bpy.types.SpaceReferences)

    def test_layout_at_different_zooms(self):
        ops = bpy.ops.references
        space = self.space
        with bpy.context.temp_override(area=self.area, region=window_region(self.area)):
            ops.new()
            self.assertEqual((space.initial_width, space.pack_padding), (320, 8))
            space.initial_width = 120
            for zoom, dimensions in ((0.25, (16, 32)), (4, (128, 64))):
                space.zoom = zoom
                source = bpy.data.images.new("Reference", *dimensions)
                ops.add(session_uid=source.session_uid, location=(25, 50))
            images = space.board.images
            self.assertEqual([tuple(i.size) for i in images], [(120, 240), (120, 60)])
            for item in images:
                self.assertEqual(tuple(item.position), (25, 50))
                item.selected = True
            for padding in (0, 13):
                space.pack_padding = padding
                for zoom in (0.25, 4):
                    space.zoom = zoom
                    self.assertEqual(ops.pack(), {'FINISHED'})
                    a, b = images
                    gaps = [abs(a.position[k] - b.position[k]) - (a.size[k] + b.size[k]) / 2
                            for k in (0, 1)]
                    self.assertAlmostEqual(max(gaps), padding)

    def test_import_and_pack(self):
        with TemporaryDirectory() as directory:
            with bpy.context.temp_override(area=self.area, region=window_region(self.area)):
                paths = [Path(directory) / (str(i) + ".png") for i in range(4)]
                for path, (w, h) in zip(paths, [(16, 16), (32, 16), (16, 32), (32, 32)]):
                    make_png(path, w, h)
                original = bpy.data.images.load(str(paths[0]))
                material = bpy.data.materials.new("Material")
                texture = material.node_tree.nodes.new('ShaderNodeTexImage')
                texture.image = original

                ops = bpy.ops.references
                self.assertEqual(ops.add(directory=directory, files=[{"name": p.name} for p in paths]),
                                 {'FINISHED'})
                board = self.space.board
                self.assertEqual(len(board.images), 4)
                self.assertTrue(all(i.selected and i.image.packed_file for i in board.images))
                self.assertNotEqual(board.images[0].image, original)
                self.assertEqual(texture.image, original)
                self.assertIsNone(original.packed_file)
                self.assertAlmostEqual(board.images[1].size[0] / board.images[1].size[1], 2)
                self.assertEqual({i.size[0] for i in board.images}, {320})
                self.assertEqual(len({tuple(i.position) for i in board.images}), 4)

                board.images[1].rotation = 0.5
                for item in board.images:
                    item.position = (1, 2)
                board.images[0].selected = False
                sizes = [(tuple(i.size), i.rotation) for i in board.images]
                self.assertEqual(ops.pack(), {'FINISHED'})
                self.assertEqual(tuple(board.images[0].position), (1, 2))
                self.assertEqual(len({tuple(i.position) for i in board.images if i.selected}), 3)
                self.assertEqual([(tuple(i.size), i.rotation) for i in board.images], sizes)
                self.assertEqual(ops.add(filepath=str(paths[0]), link=True), {'FINISHED'})
                self.assertIsNone(board.images[-1].image.packed_file)
                self.assertEqual(sum(i.selected for i in board.images), 1)
                self.assertEqual(ops.delete(), {'FINISHED'})
                self.assertEqual(len(board.images), 4)
            saved = str(Path(directory) / "embedded.blend")
            bpy.ops.wm.save_as_mainfile(filepath=saved)
            paths[0].unlink()
            bpy.ops.wm.open_mainfile(filepath=saved, load_ui=False)
            board = bpy.data.reference_boards["Board"]
            self.assertEqual(tuple(board.images[0].image.size), (16, 16))

    def test_shared_placements(self):
        other = next(a for a in bpy.context.screen.areas if a.type == 'PROPERTIES')
        other.type = 'REFERENCES'
        source = bpy.data.images.new("Shared", 8, 8)
        material = bpy.data.materials.new("Reference")
        material.node_tree.nodes.new("ShaderNodeTexImage").image = source
        with bpy.context.temp_override(area=self.area, region=window_region(self.area)):
            for link in (True, True, False):
                bpy.ops.references.add(session_uid=source.session_uid, link=link)
        board = self.space.board
        other.spaces.active.board = board
        first, second, packed = board.images
        self.assertEqual(first.image, second.image)
        self.assertEqual(second.image, source)
        self.assertTrue(packed.image.packed_file)
        self.assertNotEqual(packed.image, source)
        self.assertEqual(other.spaces.active.board, board)

    def test_curves(self):
        ops = bpy.ops.references
        with bpy.context.temp_override(area=self.area, region=window_region(self.area)):
            src = bpy.data.images.new("Shared", 8, 8)
            for _ in range(2):
                ops.add(session_uid=src.session_uid, link=True)
            board = self.space.board
            ops.curves()
            board.adjustments.curves.curves[3].points.new(0.5, 0.25)
            self.space.edit_selection = True
            board.images[0].selected = True
            ops.curves()
            board.images[0].adjustments.curves.curves[0].points.new(0.5, 0.75)
            ops.curves(copy_to_selected=True)
            duplicate = board.copy()
            duplicate.adjustments.curves.curves[3].points[1].location = (0.5, 0.5)
            self.assertEqual(board.adjustments.curves.curves[3].points[1].location.y, 0.25)
            self.assertEqual(len(duplicate.images[0].adjustments.curves.curves[0].points), 3)
            ops.curves(clear=True)
            self.assertIsNone(board.images[0].adjustments.curves)
            self.space.board = duplicate
            duplicate.use_fake_user = True
        with TemporaryDirectory() as directory:
            path = str(Path(directory) / "curves.blend")
            bpy.ops.wm.save_as_mainfile(filepath=path)
            bpy.ops.wm.open_mainfile(filepath=path, load_ui=True)
            area = next(a for a in bpy.context.screen.areas if a.type == 'REFERENCES')
            with bpy.context.temp_override(area=area, region=window_region(area)):
                board = area.spaces.active.board
                self.assertEqual(len(board.adjustments.curves.curves[3].points), 3)
                for item in board.images:
                    self.assertEqual(len(item.adjustments.curves.curves[0].points), 3)
                ops.delete()
                self.assertEqual(len(board.images), 0)
                ops.reset_adjustments(all=True)
                self.assertIsNone(board.adjustments.curves)

    def test_presets(self):
        with bpy.context.temp_override(area=self.area, region=window_region(self.area)):
            src = bpy.data.images.new("Shared", 8, 8)
            for _ in range(3):
                bpy.ops.references.add(session_uid=src.session_uid, link=True)
            board = self.space.board
            first, second, third = board.images
            self.space.edit_selection = True
            first.selected = True
            board.adjustments.exposure = -1
            for preset, prop, expected in (
                    ('HIGH_CONTRAST', 'contrast', 0.4), ('SCULPT_STUDY', 'contrast', 0.2),
                    ('PLANE_STUDY', 'mode', 'POSTERIZE'), ('SILHOUETTE', 'mode', 'THRESHOLD'),
                    ('PRIMARY_FORMS', 'blur', 12), ('SHADOW_DETAIL', 'shadows', 0.6),
                    ('GRAYSCALE', 'grayscale', True), ('ORIGINAL', 'grayscale', False)):
                self.assertEqual(bpy.ops.references.preset(preset=preset), {'FINISHED'})
                for item in (first, third):
                    self.assertAlmostEqual(getattr(item.adjustments, prop), expected)
                    if preset != 'PRIMARY_FORMS':
                        self.assertEqual(item.adjustments.blur, 0)
                self.assertEqual(second.adjustments.contrast, 0)
                self.assertEqual(board.adjustments.exposure, -1)

    def test_read_only_board(self):
        with TemporaryDirectory() as directory:
            path = str(Path(directory) / "library.blend")
            with bpy.context.temp_override(area=self.area, region=window_region(self.area)):
                bpy.ops.references.new(name="Study")
                board = self.space.board
                bpy.data.libraries.write(path, {board}, fake_user=True)
                with bpy.data.libraries.load(path, link=True) as (_, data):
                    data.reference_boards = ["Study"]
                self.space.board = data.reference_boards[0]
                self.assertFalse(self.space.board.is_editable)
                for operator in ("grayscale", "reset_adjustments", "curves", "preset"):
                    self.assertFalse(getattr(bpy.ops.references, operator).poll())
                self.space.show_original = True
                self.assertTrue(self.space.show_original)

    def test_display_isolation(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "source.png"
            make_png(path, 16, 16)
            content = path.read_bytes()
            image = bpy.data.images.load(str(path))
            material = bpy.data.materials.new("Material")
            texture = material.node_tree.nodes.new("ShaderNodeTexImage")
            texture.image = image
            pixels = image.pixels[:]
            count = len(bpy.data.images)
            ops = bpy.ops.references
            with bpy.context.temp_override(area=self.area, region=window_region(self.area)):
                for _ in range(2):
                    ops.add(session_uid=image.session_uid, link=True)
                first, second = self.space.board.images
                first.adjustments.exposure = -1
                ops.preset(preset='PLANE_STUDY')
                self.space.edit_selection = True
                ops.preset(preset='PRIMARY_FORMS')
                ops.curves()
                second.adjustments.false_color = True
                ops.flip(axis='VERTICAL')
                self.assertFalse(first.adjustments.flip_vertical)
                self.assertTrue(second.adjustments.flip_vertical)
                self.assertEqual(first.adjustments.exposure, -1)
                self.assertEqual(second.adjustments.blur, 12)
                self.assertTrue(self.space.board.adjustments.grayscale)
                self.assertEqual(len(bpy.data.images), count)
                self.assertEqual(texture.image, image)
                self.assertEqual(image.pixels[:], pixels)
                self.assertFalse(image.is_dirty)
                self.assertIsNone(image.packed_file)
                self.assertEqual(content, path.read_bytes())

    def test_shared_board_comparison(self):
        other = next(a for a in bpy.context.screen.areas if a.type == 'PROPERTIES')
        other.type = 'REFERENCES'
        second = other.spaces.active
        with bpy.context.temp_override(area=self.area, region=window_region(self.area)):
            src = bpy.data.images.new("Shared", 8, 8)
            bpy.ops.references.add(session_uid=src.session_uid, link=True)
            second.board = self.space.board
            second.show_original = True
            self.space.show_original = True
            self.space.board.adjustments.exposure = 0.5
            self.assertFalse(self.space.show_original)
            self.assertTrue(second.show_original)
            bpy.ops.references.grayscale()
            self.assertTrue(second.board.adjustments.grayscale)
            self.assertTrue(second.show_original)
            self.assertFalse(self.space.show_original)
            bpy.data.images.remove(src, do_unlink=True)
            self.assertIsNone(self.space.board.images[0].image)
            bpy.ops.references.reset_adjustments(all=True)
            self.assertFalse(second.board.adjustments.grayscale)

    def test_scoped_adjustments(self):
        ops = bpy.ops.references
        with bpy.context.temp_override(area=self.area, region=window_region(self.area)):
            src = bpy.data.images.new("Shared", 8, 8)
            for _ in range(2):
                ops.add(session_uid=src.session_uid, link=True)
            board = self.space.board
            first, second = board.images
            first.adjustments.exposure = -1
            second.adjustments.brightness = 0.5
            self.space.edit_selection = True
            self.space.show_original = True
            self.assertEqual(ops.grayscale(), {'FINISHED'})
            self.assertTrue(board.adjustments.grayscale)
            self.assertFalse(self.space.show_original)
            self.assertFalse(first.adjustments.grayscale)
            ops.reset_adjustments(all=False)
            self.assertEqual(first.adjustments.exposure, -1)
            self.assertEqual(second.adjustments.brightness, 0)
            self.assertTrue(board.adjustments.grayscale)
            second.selected = False
            self.assertEqual(ops.reset_adjustments(all=False), {'CANCELLED'})
            self.space.edit_selection = False
            ops.reset_adjustments(all=False)
            self.assertFalse(board.adjustments.grayscale)
            self.assertEqual(first.adjustments.exposure, -1)
            ops.reset_adjustments(all=True)
            self.assertEqual(first.adjustments.exposure, 0)

    def test_adjustment_storage(self):
        with bpy.context.temp_override(area=self.area, region=window_region(self.area)):
            src = bpy.data.images.new("Shared", 8, 8)
            for _ in range(2):
                bpy.ops.references.add(session_uid=src.session_uid, link=True)
        board = self.space.board
        for settings in (board.adjustments, board.images[0].adjustments):
            self.assertTrue(settings.enabled)
            self.assertFalse(settings.grayscale)
            self.assertEqual((settings.gamma, settings.saturation, settings.midtones,
                              settings.white_point, settings.steps), (1, 1, 1, 1, 5))
        board.adjustments.grayscale = True
        board.images[0].adjustments.flip_vertical = True
        board.images[0].adjustments.flip = True
        board.images[0].adjustments.exposure = -1
        self.assertEqual(board.images[1].adjustments.exposure, 0)
        duplicate = board.copy()
        duplicate.images[0].adjustments.exposure = 2
        duplicate.adjustments.grayscale = False
        self.assertEqual(board.images[0].adjustments.exposure, -1)
        self.assertTrue(board.adjustments.grayscale)
        self.space.show_original = True
        self.space.board = duplicate
        self.assertFalse(self.space.show_original)
        self.space.board = board
        self.space.show_original = True
        with TemporaryDirectory() as directory:
            path = str(Path(directory) / "adjustments.blend")
            bpy.ops.wm.save_as_mainfile(filepath=path)
            bpy.ops.wm.open_mainfile(filepath=path, load_ui=True)
            space = next(a.spaces.active for a in bpy.context.screen.areas if a.type == 'REFERENCES')
            self.assertFalse(space.show_original)
            self.assertTrue(space.board.adjustments.grayscale)
            self.assertEqual(space.board.images[0].adjustments.exposure, -1)
            settings = space.board.images[0].adjustments
            self.assertTrue(settings.flip)
            self.assertTrue(settings.flip_vertical)
            settings.flip = False
            self.assertTrue(settings.flip_vertical)

    def test_save_active_editor(self):
        with bpy.context.temp_override(area=self.area, region=window_region(self.area)):
            bpy.ops.references.new(name="Anatomy")
            self.space.initial_width = 450
            self.space.pack_padding = 0
            self.space.zoom = 1.75
            self.space.center = (36, 18)
        with TemporaryDirectory() as directory:
            path = str(Path(directory) / 'editor.blend')
            bpy.ops.wm.save_as_mainfile(filepath=path)
            bpy.ops.wm.open_mainfile(filepath=path, load_ui=True)
            area = next(a for a in bpy.context.screen.areas if a.type == 'REFERENCES')
            self.assertEqual(area.spaces.active.board.name, "Anatomy")
            self.assertEqual(tuple(area.spaces.active.center), (36, 18))
            self.assertEqual(area.spaces.active.zoom, 1.75)
            self.assertEqual(area.spaces.active.initial_width, 450)
            self.assertEqual(area.spaces.active.pack_padding, 0)

    def test_boards_and_views(self):
        ops = bpy.ops.references
        other = next(a for a in bpy.context.screen.areas if a.type == 'PROPERTIES')
        other.type = 'REFERENCES'
        second = other.spaces.active
        with bpy.context.temp_override(area=self.area, region=window_region(self.area)):
            self.assertEqual(ops.new(name="Faces"), {'FINISHED'})
            first = self.space.board
            self.assertTrue(first.use_fake_user)
            source = bpy.data.images.new("Painting", 8, 8, alpha=True)
            source.pixels[:4] = (1, 0, 0, 1)
            source.update()
            self.assertEqual(ops.add(session_uid=source.session_uid), {'FINISHED'})
            frozen = first.images[0].image
            self.assertNotEqual(frozen, source)
            self.assertTrue(frozen.packed_file)
            self.assertTrue(source.is_dirty)
            self.assertEqual(ops.add(session_uid=source.session_uid, link=True), {'FINISHED'})
            source.pixels[:4] = (0, 1, 0, 1)
            source.update()
            self.assertEqual(first.images[1].image, source)
            self.assertEqual(tuple(frozen.pixels[:4]), (1, 0, 0, 1))
            self.assertEqual(tuple(first.images[1].image.pixels[:4]), (0, 1, 0, 1))
            second.board = first
            second.zoom = 2.5
            second.center = (42, -7)
            first.images[0].position = (19, 28)
            self.assertEqual(tuple(second.board.images[0].position), (19, 28))
            self.assertEqual(ops.view(action='ALL'), {'FINISHED'})
            self.assertEqual(second.zoom, 2.5)
            self.assertEqual(tuple(second.center), (42, -7))
            self.assertEqual(ops.new(name="Clothing"), {'FINISHED'})
            self.assertEqual(second.board, first)
            self.assertEqual(len(self.space.board.images), 0)

        self.space.board = None
        second.board = None
        self.area.type = 'VIEW_3D'
        other.type = 'PROPERTIES'
        bpy.data.orphans_purge(do_recursive=True)
        with TemporaryDirectory() as directory:
            path = str(Path(directory) / 'boards.blend')
            bpy.ops.wm.save_as_mainfile(filepath=path)
            bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
            boards = bpy.data.reference_boards
            self.assertEqual(set(boards.keys()), {'Faces', 'Clothing'})
            self.assertEqual(len(boards['Faces'].images), 2)
            item = boards['Faces'].images[0]
            self.assertEqual(tuple(item.position), (19, 28))
            self.assertEqual(tuple(item.image.pixels[:4]), (1, 0, 0, 1))
            self.assertEqual(boards['Faces'].images[1].image.name, "Painting")


if __name__ == "__main__":
    unittest.main(argv=[__file__])
