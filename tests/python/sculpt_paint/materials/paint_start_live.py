# SPDX-License-Identifier: GPL-2.0-or-later
"""Factory General cube. Run with --enable-event-simulate -- output_dir in a fresh profile."""
from pathlib import Path
import sys
import traceback

import bpy
import numpy as np
from bl_operators import material_designer_space, material_workspace as paint
from bl_operators.material_surface_mesh import pixels

ctx = bpy.context
folder = Path(sys.argv[-1])
size = 512


def shot(name):
    bpy.ops.screen.screenshot(filepath=str(folder/(name + ".png")))


def area(kind):
    editor = paint.area_of(ctx.screen, kind)
    return editor, next(r for r in editor.regions if r.type == 'WINDOW')


def stack():
    return ctx.object.active_material.paint_stack


def target():
    data = stack()
    layer = data.active
    assert data.version == 2 and data.resolution == size and len(data.layers) == 1
    assert layer and layer.coverage.size[:] == (size, size)
    assert paint.active(ctx) and ctx.image_paint_object == ctx.object
    assert paint.area_of(ctx.screen, 'IMAGE_EDITOR').spaces.active.image == layer.coverage
    assert ctx.object.active_material.node_tree.nodes.active.image == layer.coverage
    assert not bpy.ops.material.paint_stack_setup.poll()
    return pixels(layer.coverage, 1001)[..., 3].copy()


def signature():
    layer = stack().active
    return (stack().uid, layer.uid, layer.name, layer.color[:], layer.roughness, layer.opacity, layer.coverage.name)


def run():
    for value in ('PRESS', 'RELEASE'):
        ctx.window.event_simulate(type='ESC', value=value)
    yield .4
    assert ctx.object.name == 'Cube' and not stack().version and not stack().layers
    assert bpy.ops.material.paint_workspace() == {'FINISHED'}
    yield 1.6
    assert paint.active(ctx) and not stack().version
    assert ctx.image_paint_object == ctx.object
    assert paint.area_of(ctx.screen, 'PROPERTIES').spaces.active.context == 'MATERIAL'
    shot('empty')
    ctx.preferences.view.ui_scale = 1.25
    stack().resolution = size
    yield .65
    shot('empty-large')
    props, window = area('PROPERTIES')
    with ctx.temp_override(area=props, region=window):
        assert bpy.ops.material.paint_stack_setup('EXEC_DEFAULT', True, editable=True) == {'FINISHED'}
    yield .85
    shot('ready')
    clear = target()
    assert not np.any(clear)
    layer = stack().active
    layer.color = (.91, .055, .019)
    layer.name = 'Vermilion'
    layer.roughness = .63
    layer.opacity = .91
    saved = signature()
    settings = ctx.tool_settings.image_paint.unified_paint_settings
    settings.size = 46
    settings.strength = 1.
    yield .45
    _, window = area('VIEW_3D')
    x, y = window.x + window.width//2, window.y + window.height//2
    send = ctx.window.event_simulate
    send(type='MOUSEMOVE', value='NOTHING', x=x-55, y=y-22)
    yield .15
    send(type='LEFTMOUSE', value='PRESS', x=x-55, y=y-22)
    for i in range(-50, 56, 5):
        send(type='MOUSEMOVE', value='NOTHING', x=x+i, y=y+int(i*.4))
        yield .015
    send(type='LEFTMOUSE', value='RELEASE', x=x+55, y=y+22)
    send(type='MOUSEMOVE', value='NOTHING', x=40, y=70)
    yield .8
    shot('stroke')
    painted = target()
    count = int(np.count_nonzero(painted))
    assert count > 40 and painted.max() > .2, (count, painted.max())
    print('Stroke', count, 'pixels', flush=True)
    view, window = area('VIEW_3D')
    with ctx.temp_override(area=view, region=window):
        assert bpy.ops.ed.undo() == {'FINISHED'}
    yield .5
    np.testing.assert_array_equal(target(), clear)
    shot('undone')
    view, window = area('VIEW_3D')
    with ctx.temp_override(area=view, region=window):
        assert bpy.ops.ed.redo() == {'FINISHED'}
    yield .5
    np.testing.assert_array_equal(target(), painted)
    assert saved == signature()
    path = str(folder/'First Stroke.blend')
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
    yield .4
    assert bpy.ops.wm.open_mainfile(filepath=path) == {'FINISHED'}
    yield 1.
    shot('reopened')
    np.testing.assert_array_equal(target(), painted)
    assert saved == signature()
    assert bpy.ops.material.designer_workspace() == {'FINISHED'}
    yield 1.65
    assert material_designer_space.enabled(ctx)
    assert bpy.ops.material.paint_workspace() == {'FINISHED'}
    yield 1.
    shot('returned-large')
    np.testing.assert_array_equal(target(), painted)
    assert saved == signature()
    assert sum(bool(w.get('gu_material_paint')) for w in bpy.data.workspaces) == 1
    print('PASS General cube, Start Painting, first brush stroke, undo/redo, save/reopen, Designer return',
          size, count, saved, flush=True)


def step():
    try:
        return next(test)
    except StopIteration:
        pass
    except Exception:
        traceback.print_exc()
    bpy.ops.wm.quit_blender()


test = run()
bpy.app.timers.register(step, first_interval=.55, persistent=True)
