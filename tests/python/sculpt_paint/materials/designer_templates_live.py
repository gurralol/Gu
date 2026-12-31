# SPDX-License-Identifier: GPL-2.0-or-later
"""Designer starter templates from Layout. Run in factory Blender with --enable-event-simulate -- DIR."""
from pathlib import Path
import sys
import traceback

import bpy
from bl_operators import material_designer as md, material_designer_space as workspace


def screenshot(name):
    bpy.ops.screen.screenshot(filepath=str(Path(sys.argv[-1]) / ("templates-" + name + ".png")))


def run():
    ctx = bpy.context
    for value in ('PRESS', 'RELEASE'):
        ctx.window.event_simulate(type='ESC', value=value)
    yield .4
    obj = ctx.object
    old = obj.active_material
    assert bpy.ops.material.designer_template(template='TILE') == {'FINISHED'}
    first = md.active(ctx)
    assert bpy.ops.material.designer_preview_object() == {'FINISHED'}
    yield 1.7
    assert workspace.enabled(ctx)
    state = workspace.view(ctx)
    assert state.studio and not state.error and not state.studio.error, state
    assert first.preview_shape == 'SELECTED' and obj.active_material == old
    screenshot('object')
    area = workspace.area_of(ctx.screen, 'NODE_EDITOR')
    region = workspace._region(area)
    ctx.window.event_simulate(type='MOUSEMOVE', value='NOTHING', x=region.x+260, y=region.y+140)
    yield .2
    with ctx.temp_override(area=area, region=region):
        bpy.ops.wm.call_menu(name="MATERIAL_MT_designer_templates")
    yield .4
    screenshot('menu')
    for value in ('PRESS', 'RELEASE'):
        ctx.window.event_simulate(type='ESC', value=value)
    ctx.preferences.view.ui_scale = 1.25
    yield .5
    with ctx.temp_override(area=area, region=region):
        assert bpy.ops.material.designer_template(template='FILTER') == {'FINISHED'}
        assert bpy.ops.material.designer_preview_object() == {'CANCELLED'}
    yield .45
    assert "base color" in state.error.lower(), state.error
    with ctx.temp_override(area=area, region=region):
        assert bpy.ops.material.designer_template(template='DECAL') == {'FINISHED'}
        assert bpy.ops.material.designer_preview_object() == {'FINISHED'}
    yield .7
    assert state.studio and not state.error and not state.studio.error
    assert md.active(ctx) != first and obj.active_material == old
    assert state.output == 'opacity'
    screenshot('large')
    old.paint_stack.resolution = 128
    assert bpy.ops.material.paint_stack_setup(editable=True) == {'FINISHED'}
    old.paint_stack.active.fill = True
    old.paint_stack.active.color = (.39, .26, .53)
    with ctx.temp_override(area=area, region=region):
        assert bpy.ops.material.designer_template(template='PASTEL') == {'FINISHED'}
        assert bpy.ops.material.designer_preview_object() == {'FINISHED'}
    yield .9
    assert state.output == 'color' and not state.error
    assert md.active(ctx).get('designer_use') == 'filter'
    screenshot('pastel')
    obj.data.uv_layers.remove(obj.data.uv_layers.active)
    assert not bpy.ops.material.designer_preview_object.poll()
    print("PASS templates, current-object preview, missing paint, large UI, missing UV and slot safety")


def step():
    try:
        return next(test)
    except StopIteration:
        pass
    except Exception:
        traceback.print_exc()
    bpy.ops.wm.quit_blender()


test = run()
bpy.app.timers.register(step, first_interval=.75)
