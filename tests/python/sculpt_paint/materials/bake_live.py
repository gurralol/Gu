# SPDX-License-Identifier: GPL-2.0-or-later
"""Exercise setup, cancellation and recovery in Blender with --enable-event-simulate -- OUTPUT."""
from pathlib import Path
import sys
import traceback

import bpy
from bl_operators import material_bake, material_recipe


def step(callback):
    def run():
        try:
            callback()
        except Exception:
            traceback.print_exc()
            bpy.ops.wm.quit_blender()
    bpy.app.timers.register(run, first_interval=.55)


def escape():
    for value in ('PRESS', 'RELEASE'):
        bpy.context.window.event_simulate(type='ESC', value=value)


def start():
    escape()
    material_recipe.apply_base(bpy.context, resolution=64)
    settings = bpy.context.scene.material_bake
    bpy.context.object.name = "Cube_low"
    settings.high = bpy.context.object.copy()
    settings.high.name = "Cube_high"
    bpy.context.collection.objects.link(settings.high)
    settings.match = 'NAME'
    settings.page = 'COMMON'
    settings.supersample = '2'
    settings.padding = 2
    settings.use_material_id = True
    settings.use_thickness = True
    settings.use_bent_normal = True
    settings.use_tangent_normal = True
    step(dialog)


def dialog(callback=None):
    area = next(a for a in bpy.context.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    with bpy.context.temp_override(area=area, region=region):
        assert bpy.ops.material.bake_setup('INVOKE_DEFAULT') == {'RUNNING_MODAL'}
    step(callback or cancel)


def cancel():
    scale = bpy.context.preferences.view.ui_scale
    path = Path(sys.argv[-1]) / f"mesh-maps-{scale:.1f}.png"
    bpy.ops.screen.screenshot(filepath=str(path))
    escape()
    if scale < 1.2:
        bpy.context.preferences.view.ui_scale = 1.25
        step(dialog)
    else:
        step(check)


def check():
    settings = bpy.context.scene.material_bake
    assert not bpy.context.object.active_material.paint_stack.maps
    settings.uv = "Absent"
    assert bpy.ops.material.check_bake() == {'CANCELLED'}
    settings.uv = ""
    settings.high_suffix = "_missing"
    assert bpy.ops.material.check_bake() == {'CANCELLED'}
    settings.high_suffix = "_high"
    assert bpy.ops.material.check_bake() == {'FINISHED'}
    bpy.ops.ed.undo_push(message="Before Bake")
    assert bpy.ops.material.bake_setup('EXEC_DEFAULT', True) == {'FINISHED'}
    assert bpy.context.object.active_material.paint_stack.maps['TANGENT_NORMAL'].image.packed_file
    area = next(a for a in bpy.context.screen.areas if a.type == 'PROPERTIES')
    area.type = 'IMAGE_EDITOR'
    space = area.spaces.active
    original = space.image, space.mode
    settings.inspect_map = 'RAY_ERRORS'
    assert bpy.ops.material.inspect_bake() == {'FINISHED'}
    assert space.image == bpy.context.object.active_material.paint_stack.maps['RAY_ERRORS'].image
    assert bpy.ops.material.inspect_bake(restore=True) == {'FINISHED'}
    assert (space.image, space.mode) == original
    area.type = 'PROPERTIES'
    assert bpy.ops.ed.undo() == {'FINISHED'}
    assert not bpy.context.object.active_material.paint_stack.maps
    bpy.context.scene.material_bake.samples = 128
    step(lambda: dialog(lambda: confirm(stop_job)))


def confirm(callback):
    for value in ('PRESS', 'RELEASE'):
        bpy.context.window.event_simulate(type='RET', value=value)
    step(callback)


def stop_job():
    bpy.ops.screen.screenshot(filepath=str(Path(sys.argv[-1]) / "bake-progress.png"))
    escape()
    step(retry)


def retry():
    assert not bpy.context.object.active_material.paint_stack.maps
    bpy.context.scene.material_bake.samples = 8
    dialog(lambda: confirm(done))


def done():
    assert bpy.context.object.active_material.paint_stack.maps['TANGENT_NORMAL'].image.packed_file
    print("PASS mesh map dialog, cancel, UV recovery, inspect, undo and queue completion")
    bpy.ops.wm.quit_blender()


step(start)
