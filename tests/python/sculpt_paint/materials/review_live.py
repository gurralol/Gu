# SPDX-License-Identifier: GPL-2.0-or-later
"""Launch Blender with the review .blend open and --enable-event-simulate -- DIR."""
from pathlib import Path
import sys
import traceback
import bpy
from bl_operators.material_workspace import area_of, current_target


def later(fn, interval=.65):
    def run():
        try:
            fn()
        except BaseException:
            traceback.print_exc()
            bpy.ops.wm.quit_blender()
    bpy.app.timers.register(run, first_interval=interval)


def begin():
    ctx = bpy.context
    for value in ('PRESS', 'RELEASE'):
        ctx.window.event_simulate(type='ESC', value=value)
    assert not bpy.data.libraries
    stack = ctx.object.active_material.paint_stack
    assert stack.resolution == 1024 and len(stack.maps) == 5
    title = Path(bpy.data.filepath).stem
    target = {'Racing Helmet': 'Scratches', 'Jade Newt': 'Smile'}[title]
    stack.active_index = next(i for i, layer in enumerate(stack.layers) if layer.name == target)
    assert bpy.ops.material.paint_workspace() == {'FINISHED'}
    later(verify, 2.5)


def verify():
    ctx = bpy.context
    mat, image, label = current_target(ctx)
    assert ctx.mode == 'PAINT_TEXTURE' and mat == ctx.object.active_material
    assert image == mat.paint_stack.active.coverage
    assert area_of(ctx.screen, 'IMAGE_EDITOR').spaces.active.image == image
    assert mat.texture_paint_images[mat.paint_active_slot] == image
    from bpy_extras.view3d_utils import location_3d_to_region_2d
    from mathutils import Vector
    area = area_of(ctx.screen, 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    positions = [location_3d_to_region_2d(region, area.spaces.active.region_3d,
                                         ctx.object.matrix_world @ Vector(p)) for p in ctx.object.bound_box]
    fraction = max((max(p[i] for p in positions) - min(p[i] for p in positions))/span
                   for i, span in enumerate((region.width, region.height)))
    print("Projected bounds fraction", fraction)
    assert .5 < fraction < 1.
    path = Path(sys.argv[-1]) / (Path(bpy.data.filepath).stem + " - Workspace.png")
    bpy.ops.screen.screenshot(filepath=str(path))
    print("PASS review workspace", label)
    bpy.ops.wm.quit_blender()


later(begin)
