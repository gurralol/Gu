# SPDX-License-Identifier: GPL-2.0-or-later
"""Run in a factory window with --enable-event-simulate -P ... -- DIRECTORY."""
from pathlib import Path
import sys
import traceback
import bpy
from bl_operators import material_designer as md


def override():
    area = next(a for a in bpy.context.screen.areas if a.ui_type == md.TREE)
    return bpy.context.temp_override(area=area, region=next(r for r in area.regions if r.type == 'WINDOW'))


def run():
    ctx = bpy.context
    for value in ('PRESS', 'RELEASE'):
        ctx.window.event_simulate(type='ESC', value=value)
    yield .45
    next(a for a in ctx.screen.areas if a.type == 'VIEW_3D').ui_type = md.TREE
    yield .4
    with override():
        assert bpy.ops.material.designer_new() == {'FINISHED'}
        tree = md.active(ctx)
        assert tree == ctx.space_data.node_tree
        src = md.add(tree, "CONSTANT", Value=.6, x=-320)
        dst = md.add(tree, "REMAP", x=0)
        via = tree.nodes.new("NodeReroute")
        via.location = (-60, -35)
        md.link(tree, src, 0, via, 0)
        md.link(tree, via, 0, dst, 0)
        md.output(tree, dst, 0, "roughness")
        frame = tree.nodes.new("NodeFrame")
        frame.label = "Surface"
        src.parent = frame
        tree.nodes.active = dst
        assert bpy.ops.material.expose_input(key='ToMax', name="Wetness", minimum=0., maximum=1.) == {'FINISHED'}
        ctx.space_data.show_region_ui = True
        bpy.ops.node.view_all()
        bpy.ops.node.select_all(action='SELECT')
        bpy.ops.node.clipboard_copy()
        bpy.ops.ed.undo_push(message="Original")
        bpy.ops.node.clipboard_paste()
        assert len(tree.nodes) == 10
        bpy.ops.ed.undo_push(message="Pasted")
    bpy.ops.ed.undo()
    yield .6
    with override():
        assert len(md.active(ctx).nodes) == 5
        bpy.ops.object.select_all(action='DESELECT')
        ctx.view_layer.objects.active = None
        assert md.active(ctx)
        bpy.ops.node.view_all()
    yield .8
    with override():
        panel = next(r for r in ctx.area.regions if r.type == 'UI')
        panel.active_panel_category = 'Designer'
    yield .45
    shot('graph')
    ctx.preferences.view.ui_scale = 1.25
    with override():
        bpy.ops.wm.call_menu(name="NODE_MT_add")
    yield .6
    shot('graph_add')
    for value in ('PRESS', 'RELEASE'):
        ctx.window.event_simulate(type='ESC', value=value)
    yield .25
    with override():
        tree = md.active(ctx)
        color = md.add(tree, "COLOR", x=-320, y=-220)
        target = next(n for n in tree.nodes if getattr(n, 'op', '') == 'REMAP')
        md.link(tree, color, 0, target, 0)
        bpy.ops.node.view_all()
    yield .7
    shot('graph_error')
    print("PASS Designer editor")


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
bpy.app.timers.register(step, first_interval=.45)
