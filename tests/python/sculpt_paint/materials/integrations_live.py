# SPDX-License-Identifier: GPL-2.0-or-later
"""Run in factory Blender with --enable-event-simulate -- output_dir STEP."""
from pathlib import Path
import sys
import traceback

import bpy
import numpy as np

from bl_operators import material_integrations as live, material_surface_mesh as surf

folder, step = sys.argv[-2:]
ctx = bpy.context


def hit(key):
    for value in ('PRESS', 'RELEASE'):
        ctx.window.event_simulate(type=key, value=value)


def show(area):
    region = next(r for r in area.regions if r.type == 'WINDOW')
    with ctx.temp_override(area=area, region=region):
        bpy.ops.wm.call_panel(name="VIEW3D_PT_material_inputs", keep_open=True)


def shot(name):
    bpy.ops.screen.screenshot(filepath=str(Path(folder)/f"{step}-{name}.png"))


def run():
    hit('ESC')
    yield .45
    obj = ctx.object
    if step == '15.1':
        mat = obj.active_material
        bpy.ops.object.delete()
        bpy.ops.mesh.primitive_grid_add(x_subdivisions=64, y_subdivisions=48, size=3.)
        obj = ctx.object
        obj.data.materials.append(mat)
    stack = obj.active_material.paint_stack
    stack.resolution = 128
    assert bpy.ops.material.paint_stack_setup(editable=True) == {'FINISHED'}
    area = next(a for a in ctx.screen.areas if a.type == 'VIEW_3D')
    area.spaces.active.region_3d.view_distance = 6.
    if step == '15.1':
        from mathutils import Euler
        area.spaces.active.region_3d.view_rotation = Euler((.58, .08, .28)).to_quaternion()
        area.spaces.active.overlay.show_overlays = False
        stack.active.color = (.61, .32, .22)
        stack.active.fill = True
    area.spaces.active.shading.type = 'MATERIAL'
    ctx.window.event_simulate(type='MOUSEMOVE', value='NOTHING', x=350, y=620)
    opt = ctx.scene.material_input
    if step == '15.1':
        opt.kind = 'WRINKLE'
        assert bpy.ops.material.input_layer() == {'CANCELLED'}
        obj.data['_bp_sculpt_layers'] = dict(basis=live.read(obj.data.vertices, 'co', 3).ravel().tolist())
    yield .6
    show(area)
    yield .45
    shot('before')
    hit('ESC')
    yield .35
    bpy.ops.ed.undo_push(message="Input")
    assert bpy.ops.material.input_layer('EXEC_DEFAULT', True) == {'FINISHED'}
    if step == '15.1':
        for vertex in obj.data.vertices:
            x, y = vertex.co.xy
            vertex.co.z = -.05*np.exp(-1.75*x*x)*np.exp(-.6*y*y)*max(0., np.cos(18*y + 2*x*x + .45*x))**2
        obj.data.update()
        baseline = live.read(obj.data.vertices, 'co', 3)
        ctx.view_layer.update()
        yield 1.4
        pixels = surf.pixels(stack.active.coverage, 1001)
        assert pixels[..., 3].max() > .5
        np.testing.assert_array_equal(live.read(obj.data.vertices, 'co', 3), baseline)
        bpy.ops.wm.save_as_mainfile(filepath=str(Path(folder)/"Sculpt Wrinkles.blend"))
    ctx.preferences.view.ui_scale = 1.25
    yield .45
    show(area)
    yield .45
    shot('after')
    hit('ESC')
    yield .35
    assert bpy.ops.material.input_layer('EXEC_DEFAULT', True, action='FREEZE') == {'FINISHED'}
    assert not stack.active.get('gu_input')
    bpy.ops.ed.undo()
    yield .6
    assert ctx.object.active_material.paint_stack.active.get('gu_input')
    print("PASS", step, "live field, controls, refresh, freeze and undo")


def tick():
    try:
        return next(test)
    except StopIteration:
        pass
    except Exception:
        traceback.print_exc()
    bpy.ops.wm.quit_blender()


test = run()
bpy.app.timers.register(tick, first_interval=.55)
