# SPDX-License-Identifier: GPL-2.0-or-later
"""Undo follows a recorded canvas only in editors that were following it before the step."""
import bpy


def canvas():
    stack = bpy.context.object.active_material.native_paint
    return stack.entries[stack.active_uid].image


assert bpy.ops.paint.native_layer(action='START', resolution=64) == {'FINISHED'}
assert bpy.ops.paint.native_record(action='ARM') == {'FINISHED'}
other = bpy.data.images.new("Unrelated", width=64, height=64)
other.use_fake_user = True
editors = []
for area in list(bpy.context.screen.areas)[:3]:
    area.type = 'IMAGE_EDITOR'
    space = area.spaces.active
    space.image = canvas()
    space.mode = 'PAINT'
    editors.append(space)
follow, pinned, separate = editors
pinned.use_image_pin = True
original = canvas().name
bpy.ops.ed.undo_push(message="Original")
sample = dict(name="Dab", mouse=(.5, .5), mouse_event=(.5, .5), is_start=True,
              location=(0, 0, 0), x_tilt=0, y_tilt=0, time=0, size=6, pressure=1)
assert bpy.ops.paint.native_record(stroke=[sample]) == {'FINISHED'}
edited = canvas().name
assert edited != original
separate.image = other
bpy.ops.ed.undo_push(message="Recorded")
for operation, name in ((bpy.ops.ed.undo, original), (bpy.ops.ed.redo, edited),
                        (bpy.ops.ed.undo, original)):
    assert operation() == {'FINISHED'}
    assert follow.image == canvas() and follow.image.name == name
    assert pinned.image.name == original
    assert separate.image.name == 'Unrelated'
print("PASS canvas follows undo and redo with pinned and unrelated editors unchanged")
