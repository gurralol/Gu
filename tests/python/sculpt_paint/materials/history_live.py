# SPDX-License-Identifier: GPL-2.0-or-later
"""Foreground recording in the optional workspace. Pass --enable-event-simulate -- output_dir."""
from pathlib import Path
import sys
import bpy
from bl_operators import material_history as h

sys.path.insert(0, str(Path(__file__).parent))
from workspace_live import later, shot


def stack():
    return bpy.context.object.active_material.paint_stack


def start():
    for value in ('PRESS', 'RELEASE'):
        bpy.context.window.event_simulate(type='ESC', value=value)
    later(enter)


def enter():
    stack().resolution = 128
    bpy.ops.material.paint_stack_setup(editable=True)
    bpy.ops.material.paint_workspace()
    later(toggle, 1.15)


def toggle():
    stack().active.locked = True
    assert bpy.ops.material.paint_record() == {'CANCELLED'}
    stack().active.locked = False
    bpy.ops.ed.undo_push(message="Paint")
    assert bpy.ops.material.paint_record() == {'FINISHED'}
    assert h.source(stack().active) == 'Recorded'
    later(undo)


def undo():
    shot('record')
    assert bpy.ops.ed.undo() == {'FINISHED'}
    later(large)


def large():
    assert h.source(stack().active) == 'Raster only'
    bpy.context.preferences.view.ui_scale = 1.25
    assert bpy.ops.material.paint_record() == {'FINISHED'}
    later(finish, .95)


def finish():
    shot("record-large")
    assert h.source(stack().active) == 'Recorded'
    gesture('IMAGE_EDITOR', cancel=True)
    later(check_cancel)


def gesture(editor, cancel=False, erase=False):
    ctx = bpy.context
    area = next(a for a in ctx.screen.areas if a.type == editor)
    r = next(r for r in area.regions if r.type == 'WINDOW')
    x, y = r.x+r.width//2, r.y+r.height//2
    with ctx.temp_override(area=area, region=r):
        print('POLL', editor, bpy.ops.material.record_draw.poll(), flush=True)
        assert bpy.ops.material.record_draw.poll()
    def event(t, v, dx):
        ctx.window.event_simulate(type=t, value=v, x=x+dx, y=y, ctrl=erase)
    event('MOUSEMOVE', 'NOTHING', -25)
    event('LEFTMOUSE', 'PRESS', -25)
    for dx in range(-23, 26, 4):
        event('MOUSEMOVE', 'NOTHING', dx)
    if cancel:
        event('ESC', 'PRESS', 25)
        event('ESC', 'RELEASE', 25)
    event('LEFTMOUSE', 'RELEASE', 25)


def check_cancel():
    assert stack().active.coverage[h.KEY]['count'] == 0
    gesture('IMAGE_EDITOR')
    later(check_draw)


def check_draw():
    assert stack().active.coverage[h.KEY]['count'] == 1
    gesture('VIEW_3D', erase=True)
    later(check_erase)


def check_erase():
    assert stack().active.coverage[h.KEY]['count'] == 2
    assert stack().active.coverage[h.KEY][h.entry(1)]['erase']
    bpy.ops.ed.undo()
    later(redo)


def redo():
    assert stack().active.coverage[h.KEY]['count'] == 1
    bpy.ops.ed.redo()
    later(edit)


def edit():
    assert stack().active.coverage[h.KEY]['count'] == 2
    assert bpy.ops.material.stroke_edit('EXEC_DEFAULT', True, action='TOGGLE', index=1) == {'FINISHED'}
    assert not stack().active.coverage[h.KEY][h.entry(1)]['enabled']
    later(revert)


def revert():
    bpy.ops.ed.undo()
    later(edited)


def edited():
    assert stack().active.coverage[h.KEY][h.entry(1)]['enabled']
    image = stack().active.coverage
    image.pixels[3] = 1.
    image.update()
    assert bpy.ops.material.stroke_checkpoint('EXEC_DEFAULT', True) == {'FINISHED'}
    assert bpy.ops.material.stroke_checkpoint() == {'CANCELLED'}
    assert bpy.ops.material.stroke_compact('EXEC_DEFAULT', True) == {'FINISHED'}
    assert image[h.KEY]['count'] == 1
    bpy.ops.ed.undo()
    later(uncompact)


def uncompact():
    assert stack().active.coverage[h.KEY]['count'] == 3
    print("PASS canvas history workspace, lock and undo, 2D and 3D strokes, edit and redo")
    bpy.ops.wm.quit_blender()


if __name__ == "__main__":
    later(start, .65)
