# SPDX-License-Identifier: GPL-2.0-or-later
"""Foreground graph application and brush test. Run with event simulation and -- DIRECTORY."""
import bpy
import traceback
import sys
from pathlib import Path
from bl_operators import material_designer as md
from bl_operators.material_workspace import area_of


def run():
    ctx = bpy.context
    for value in ('PRESS', 'RELEASE'):
        ctx.window.event_simulate(type='ESC', value=value)
    yield .4
    graph = md.new("Clay")
    color = md.add(graph, 'COLOR', R=.65, G=.21, B=.07)
    md.expose(color, 'R', name="Glaze", minimum=0, maximum=1)
    md.output(graph, color, 0, 'color')
    md.activate(ctx, graph)
    assert bpy.ops.material.use_graph(kind='brush', resolution=64) == {'CANCELLED'}
    assert bpy.ops.material.use_graph(resolution=64) == {'FINISHED'}
    assert bpy.ops.material.paint_workspace() == {'FINISHED'}
    yield 1.3
    area = area_of(ctx.screen, 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    tip = md.new("Oval")
    md.output(tip, md.add(tip, "SHAPE", Shape='ELLIPSE'), 'Mask', 'mask')
    md.activate(ctx, tip)
    with ctx.temp_override(area=area, region=region):
        assert ctx.image_paint_object
        assert bpy.ops.material.use_graph(kind='brush', resolution=64) == {'FINISHED'}
        assert ctx.tool_settings.image_paint.brush.mask_texture.image.size[:] == (64, 64)
        assert bpy.ops.material.use_graph(kind='mask', resolution=64) == {'FINISHED'}
        assert bpy.ops.material.refresh_graph() == {'FINISHED'}
    ctx.preferences.view.ui_scale = 1.25
    yield 1.1
    bpy.ops.screen.screenshot(filepath=str(Path(sys.argv[-1]) / 'graph_paint.png'))
    print("PASS graph paint and alpha")


def step():
    try:
        return next(test)
    except StopIteration:
        pass
    except Exception:
        traceback.print_exc()
    bpy.ops.wm.quit_blender()


test = run()
bpy.app.timers.register(step, first_interval=.5)
