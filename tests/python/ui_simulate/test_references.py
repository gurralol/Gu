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
