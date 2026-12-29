# SPDX-FileCopyrightText: 2026 Blender Authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Interaction tests for the References editor, run by ui_simulate/run.py."""

import modules.ui_test_utils as ui


def shared_board():
    import bpy
    e, t, window = ui.test_window()
    area = ui.largest_area(window.screen)
    other = next(a for a in window.screen.areas if a.type == 'PROPERTIES')
    area.type = other.type = 'REFERENCES'
    yield

    region = next(r for r in area.regions if r.type == 'WINDOW')
    space = area.spaces.active
    second = other.spaces.active
    with bpy.context.temp_override(window=window, area=area, region=region):
        source = bpy.data.images.new("Reference", 64, 64)
        bpy.ops.references.add(session_uid=source.session_uid)
        second.board = space.board
        second.center = (100, 25)
        second.zoom = 2
        bpy.ops.ed.undo_push(message="Add reference")
    yield

    x, y = region.x + region.width // 2, region.y + region.height // 2
    yield from e.leftmouse.cursor_motion([(x, y), (x + 20, y + 10), (x + 60, y + 30)])
    t.assertEqual(tuple(second.board.images[0].position), (60, 30))
    yield e.ctrl.z()
    yield
    t.assertEqual(tuple(second.board.images[0].position), (0, 0))

    yield from e.middlemouse.cursor_motion([(x, y), (x + 30, y), (x + 60, y)])
    t.assertEqual(tuple(space.center), (-60, 0))
    yield e.home()
    yield
    t.assertEqual(tuple(space.center), (0, 0))
    t.assertEqual(tuple(second.center), (100, 25))
    t.assertEqual(second.zoom, 2)


def handles_and_drop():
    import bpy
    from tempfile import TemporaryDirectory
    from pathlib import Path

    e, t, window = ui.test_window()
    area = ui.largest_area(window.screen)
    area.type = 'REFERENCES'
    yield
    region = next(r for r in area.regions if r.type == 'WINDOW')
    space = area.spaces.active
    x, y = region.x + region.width // 2, region.y + region.height // 2
    e.cursor_position_set(x, y, move=True)
    yield
    with bpy.context.temp_override(window=window, area=area, region=region):
        source = bpy.data.images.new("Square", 64, 64)
        bpy.ops.references.existing(image=source.name)
    yield

    item = space.board.images[0]
    width = item.size[0]
    r = round(width / 2)
    yield from e.leftmouse.cursor_motion([(x + r, y + r), (x + r // 2, y + r // 2)])
    t.assertAlmostEqual(item.size[0], width / 2, delta=2)
    top = round(item.size[1] / 2 + 24 * bpy.context.preferences.system.ui_scale)
    yield from e.leftmouse.cursor_motion([(x, y + top), (x + top, y + top)])
    t.assertAlmostEqual(item.rotation, -0.7854, delta=0.03)

    # Simulated presses bypass double-click detection. Check the binding and invoke its action.
    keymap = bpy.context.window_manager.keyconfigs.active.keymaps['References']
    t.assertTrue(any(k.type == 'LEFTMOUSE' and k.value == 'DOUBLE_CLICK' and
                     k.idname == 'references.view' and k.properties.action == 'IMAGE'
                     for k in keymap.keymap_items))
    e.cursor_position_set(x, y, move=True)
    yield
    with bpy.context.temp_override(window=window, area=area, region=region):
        t.assertEqual(bpy.ops.references.view('INVOKE_DEFAULT', action='IMAGE'), {'FINISHED'})
        t.assertGreater(space.zoom, 1)
        with TemporaryDirectory() as directory:
            files = [{"name": "first.png"}, {"name": "second.png"}]
            for file in files:
                source.filepath_raw = str(Path(directory) / file["name"])
                source.file_format = 'PNG'
                source.save()
            bpy.ops.wm.drop_import_file(directory=directory, files=files)
            t.assertEqual(len(space.board.images), 3)
            t.assertTrue(all(i.image.packed_file for i in space.board.images))


def flip_selection():
    import bpy

    e, t, window = ui.test_window()
    area = ui.largest_area(window.screen)
    area.type = 'REFERENCES'
    yield
    region = next(r for r in area.regions if r.type == 'WINDOW')
    space = area.spaces.active
    e.cursor_position_set(*ui.get_area_center(area), move=True)
    yield
    with bpy.context.temp_override(window=window, area=area, region=region):
        source = bpy.data.images.new("Shared", 64, 32)
        for index in range(3):
            bpy.ops.references.add(session_uid=source.session_uid, link=True)
            item = space.board.images[-1]
            item.position = (index * 100, 0)
            item.rotation = index * 0.25
        space.edit_selection = False
        space.show_original = True
        bpy.ops.ed.undo_push(message="Add references")
    yield

    def flips():
        return [(i.adjustments.flip, i.adjustments.flip_vertical) for i in space.board.images]

    def layout():
        return [(tuple(i.position), tuple(i.size), i.rotation) for i in space.board.images]

    before = layout()
    yield e.h()
    yield
    t.assertFalse(space.show_original)
    t.assertEqual(flips(), [(False, False), (False, False), (True, False)])
    space.board.images[0].selected = True
    yield e.v()
    yield
    t.assertEqual(flips(), [(False, True), (False, False), (True, True)])
    yield e.h()
    yield
    t.assertEqual(flips(), [(True, True), (False, False), (False, True)])
    t.assertEqual(layout(), before)
    t.assertFalse(space.board.adjustments.flip)
    t.assertFalse(space.board.adjustments.flip_vertical)
    yield e.ctrl.z()
    yield
    t.assertEqual(flips(), [(False, True), (False, False), (True, True)])
    yield e.v()
    yield
    t.assertEqual(flips(), [(False, False), (False, False), (True, False)])


def equalize_selection():
    import bpy

    e, t, window = ui.test_window()
    area = ui.largest_area(window.screen)
    area.type = 'REFERENCES'
    yield
    region = next(r for r in area.regions if r.type == 'WINDOW')
    space = area.spaces.active
    e.cursor_position_set(*ui.get_area_center(area), move=True)
    yield
    with bpy.context.temp_override(window=window, area=area, region=region):
        for index, (width, height) in enumerate(((80, 40), (40, 80), (60, 60))):
            source = bpy.data.images.new("Reference", width, height)
            bpy.ops.references.add(session_uid=source.session_uid)
            item = space.board.images[-1]
            item.size = (width, height)
            item.position = (index * 100, 0)
            item.rotation = index * 0.25
    yield
    yield e.ctrl.a()
    yield
    images = space.board.images
    t.assertTrue(all(i.selected for i in images))
    images[1].selected = False
    before = [(tuple(i.position), i.rotation) for i in images]
    yield e.w()
    yield
    t.assertEqual([tuple(i.size) for i in images], [(70, 35), (40, 80), (70, 70)])
    t.assertEqual([(tuple(i.position), i.rotation) for i in images], before)
    yield e.ctrl.a()
    yield e.shift.w()
    yield
    for image, ratio in zip(images, (2, 0.5, 1)):
        t.assertAlmostEqual(image.size[1], 185 / 3, places=4)
        t.assertAlmostEqual(image.size[0] / image.size[1], ratio)
    yield e.ctrl.z()
    yield
    t.assertEqual([tuple(i.size) for i in space.board.images], [(70, 35), (40, 80), (70, 70)])


def box_selection():
    import bpy
    from math import pi

    e, t, window = ui.test_window()
    area = ui.largest_area(window.screen)
    area.type = 'REFERENCES'
    yield
    region = next(r for r in area.regions if r.type == 'WINDOW')
    space = area.spaces.active
    x, y = region.x + region.width // 2, region.y + region.height // 2
    with bpy.context.temp_override(window=window, area=area, region=region):
        bpy.ops.references.new()
        space.center = (20, 10)
        space.zoom = 2
        space.initial_width = 40
        source = bpy.data.images.new("Square", 32, 32)
        for offset in (-60, 0, 60):
            bpy.ops.references.add(session_uid=source.session_uid, location=(20 + offset, 10))
        images = space.board.images
        images[1].rotation = pi / 4
    yield

    # Cross the first image and only the empty corner of the rotated middle image.
    yield from e.leftmouse.cursor_motion([(x - 190, y + 75), (x - 160, y + 60), (x - 35, y + 30)])
    t.assertEqual([i.selected for i in images], [True, False, False])
    yield from e.shift.leftmouse.cursor_motion([(x + 180, y - 70), (x + 150, y - 50), (x + 90, y)])
    t.assertEqual([i.selected for i in images], [True, False, True])
    yield e.p()
    yield
    a, _, b = images
    t.assertEqual(max(abs(a.position[k] - b.position[k]) for k in (0, 1)), 48)
    e.cursor_position_set(x - 190, y + 75, move=True)
    yield
    yield e.leftmouse()
    yield
    t.assertFalse(any(i.selected for i in images))
    yield e.n()
    yield
    t.assertTrue(space.show_region_ui)
