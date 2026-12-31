# SPDX-License-Identifier: GPL-2.0-or-later
"""Foreground Designer workspace. Run with event simulation and -- DIRECTORY."""
from pathlib import Path
import traceback
import sys
import bpy
from bl_operators import material_designer as md, material_designer_space as space


def run():
    ctx = bpy.context
    for value in ('PRESS', 'RELEASE'):
        ctx.window.event_simulate(type='ESC', value=value)
    yield .45
    original = ctx.workspace
    objects = set(bpy.data.objects)
    assert bpy.ops.material.designer_workspace() == {'FINISHED'}
    yield 1.8
    assert space.enabled(ctx) and original in bpy.data.workspaces[:]
    assert not ctx.view_layer.objects.active.active_material.paint_stack.version
    tree = md.active(ctx)
    assert tree and tree.bl_idname == md.TREE
    state = space.view(ctx)
    print('Preview', state.output, state.error, flush=True)
    assert not state.error and state.studio and not state.studio.error
    shot('designer')
    area = space.area_of(ctx.screen, 'IMAGE_EDITOR')
    with ctx.temp_override(area=area, region=space._region(area)):
        assert bpy.ops.material.graph_scopes() == {'FINISHED'}
    yield .6
    shot('designer_histogram')
    with ctx.temp_override(area=area, region=space._region(area)):
        assert next(r for r in area.regions if r.type == 'UI').active_panel_category == 'Scopes'
        bpy.ops.material.graph_scopes()
    props = space.area_of(ctx.screen, 'PROPERTIES')
    with ctx.temp_override(area=props, region=space._region(props)):
        assert bpy.ops.material.use_graph(resolution=64) == {'FINISHED'}
    assert ctx.view_layer.objects.active.active_material.paint_stack.active['graph_source'] == tree
    node = next(n for n in tree.nodes if getattr(n, 'op', '') == 'FRACTAL')
    md.output(tree, node, 'Height', 'height', x=710, y=-220)
    assert bpy.ops.material.inspect_graph(channel="height") == {'FINISHED'}
    assert tree.pinned and state.output == "height"
    tree.nodes.active = node
    node.p_Scale = 4
    tree.repeats = 3
    ctx.preferences.view.ui_scale = 1.25
    for shape in ('PLANE', 'CYLINDER', 'SELECTED', 'CUBE'):
        tree.preview_shape = shape
        yield .8
        assert state.studio and not state.studio.error and state.output == 'height', state
        assert set(bpy.data.objects) == objects
        shot("designer_" + shape.lower())
    total = state.updates
    other = next(n for n in tree.nodes if getattr(n, 'op', '') == 'LEVELS')
    other.p_InBlack = .05
    yield .7
    assert state.updates == total and state.profile.timings[node.name][1]
    assert bpy.ops.material.graph_preview(action='PAUSE') == {'FINISHED'}
    node.p_Seed += 1
    yield .65
    assert state.paused and state.updates == total
    bpy.ops.material.graph_preview(action='RESUME')
    assert state.updates == total + 1 and not state.paused
    tree.nodes.remove(next(n for n in tree.nodes if getattr(n, 'channel', '') == 'height'))
    yield .55
    assert "Pinned" in state.error
    bpy.ops.material.inspect_graph(channel="")
    yield .45
    assert state.output == 'color' and not state.error
    print("PASS Designer workspace", flush=True)


def shot(name):
    bpy.ops.screen.screenshot(filepath=str(Path(sys.argv[-1]) / (name + ".png")))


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
