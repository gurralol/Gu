# SPDX-License-Identifier: GPL-2.0-or-later
"""Factory foreground Material Paint workspace test. Run with --enable-event-simulate -- DIR."""
from pathlib import Path
import sys
import traceback
import bpy
from bl_operators.material_workspace import area_of


def later(fn, delay=.55):
    def run():
        try:
            fn()
        except BaseException:
            traceback.print_exc()
            bpy.ops.wm.quit_blender()
    bpy.app.timers.register(run, first_interval=delay)


def shot(name):
    bpy.ops.screen.screenshot(filepath=str(Path(sys.argv[-1]) / (name + ".png")))


def start():
    for value in ('PRESS', 'RELEASE'):
        bpy.context.window.event_simulate(type='ESC', value=value)
    later(enter)


def enter():
    global original
    original = set(bpy.data.workspaces)
    bpy.context.object.active_material.paint_stack.resolution = 128
    assert bpy.ops.material.apply_steel() == {'FINISHED'}
    assert bpy.ops.material.paint_workspace() == {'FINISHED'}
    later(split, 1)


def split():
    ctx = bpy.context
    assert ctx.workspace.name == 'Material Paint' and original <= set(bpy.data.workspaces)
    shot("split")
    assert area_of(ctx.screen, 'IMAGE_EDITOR').spaces.active.image == ctx.object.active_material.paint_stack.active.coverage
    assert area_of(ctx.screen, 'PROPERTIES').spaces.active.context == 'MATERIAL'
    assert ctx.image_paint_object
    obj = ctx.object
    image = area_of(ctx.screen, 'IMAGE_EDITOR').spaces.active
    assert bpy.ops.material.paint_layer_mask() == {'FINISHED'}
    layer = obj.active_material.paint_stack.active
    layer.edit_mask = True
    assert image.image == layer.mask
    layer.edit_mask = False
    assert image.image == layer.coverage
    second = bpy.data.materials.new("Trim")
    obj.data.materials.append(second)
    obj.active_material_index = 1
    second.paint_stack.resolution = 64
    second.paint_stack.tile_list = '1001,1002,1011'
    assert bpy.ops.material.paint_stack_setup(editable=True) == {'FINISHED'}
    assert bpy.ops.material.paint_udim(tile="1011") == {'FINISHED'}
    assert image.image.tiles.active.number == 1011
    assert bpy.ops.material.paint_layer_add() == {'FINISHED'}
    assert image.image == second.paint_stack.active.coverage and image.image.tiles.active.number == 1011
    obj.active_material_index = 0
    later(check_slot)


def check_slot():
    ctx = bpy.context
    image = area_of(ctx.screen, 'IMAGE_EDITOR').spaces.active
    assert image.image == ctx.object.active_material.paint_stack.active.coverage, image.image
    assert bpy.ops.material.paint_layout(view='IMAGE_EDITOR') == {'FINISHED'}
    later(uv)


def uv():
    assert bpy.context.screen.show_fullscreen and area_of(bpy.context.screen, 'IMAGE_EDITOR')
    with bpy.context.temp_override(area=area_of(bpy.context.screen, 'IMAGE_EDITOR')):
        assert bpy.ops.material.paint_layout(view='SPLIT') == {'FINISHED'}
    later(three)


def three():
    assert not bpy.context.screen.show_fullscreen
    bpy.context.preferences.view.ui_scale = 1.25
    assert bpy.ops.material.paint_layout(view='VIEW_3D') == {'FINISHED'}
    later(back)


def back():
    assert bpy.context.screen.show_fullscreen
    with bpy.context.temp_override(area=area_of(bpy.context.screen, 'VIEW_3D')):
        bpy.ops.material.paint_layout(view='SPLIT')
    later(finish)


def finish():
    shot('split-large')
    assert not bpy.context.screen.show_fullscreen
    assert bpy.ops.material.paint_workspace() == {'FINISHED'}
    assert len(bpy.data.workspaces) == len(original)+1
    print("PASS optional workspace and three layouts")
    bpy.ops.wm.quit_blender()


if __name__ == "__main__":
    later(start, 1)
