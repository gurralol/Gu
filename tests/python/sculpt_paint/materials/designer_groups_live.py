# SPDX-License-Identifier: GPL-2.0-or-later
"""Extract a selection, enter and exit, use a preset and undo. Run with event simulation and -- DIR."""
import bpy
import traceback
import sys
import numpy as np
from pathlib import Path
from bl_operators import material_designer as md


def run():
    ctx = bpy.context
    for value in ('PRESS', 'RELEASE'):
        ctx.window.event_simulate(type='ESC', value=value)
    yield .45
    area = next(a for a in ctx.screen.areas if a.type == 'VIEW_3D')
    area.ui_type = md.TREE
    yield .4
    region = next(r for r in area.regions if r.type == 'WINDOW')
    with ctx.temp_override(area=area, region=region):
        tree = md.new()
        md.activate(ctx, tree)
        a = md.add(tree, "NOISE", Scale=5)
        b = md.add(tree, "REMAP", x=230, ToMax=.6)
        c = md.add(tree, "LEVELS", x=460)
        md.link(tree, a, 0, b, 0)
        md.link(tree, b, 0, c, 0)
        md.expose(b, 'ToMax', name="Peak", minimum=0., maximum=1.)
        md.output(tree, c, 0, 'height')
        saved = md.evaluate(tree, 64, 64)
        assert bpy.ops.material.designer_preset(name="Shallow", action='SAVE') == {'FINISHED'}
        assert bpy.ops.material.graph_extract() == {'CANCELLED'}
        for n in tree.nodes:
            n.select = n in {b, c}
        bpy.ops.ed.undo_push(message="Original")
        assert bpy.ops.material.graph_extract(name="Glaze") == {'FINISHED'}
        bpy.ops.ed.undo_push(message="Group")
        group = tree.nodes.active
        md.set_local(group, md.parameters(group.child)[0].uid, .3)
        assert bpy.ops.material.designer_preset(name="Shallow", action='APPLY') == {'FINISHED'}
        np.testing.assert_array_equal(saved['height'], md.evaluate(tree, 64, 64)['height'])
        assert bpy.ops.material.graph_group(node=group.name) == {'FINISHED'}
        assert ctx.space_data.edit_tree == group.child
        bpy.ops.node.view_all()
    yield .5
    with ctx.temp_override(area=area, region=region):
        assert bpy.ops.node.tree_path_parent(parent_tree_index=0) == {'FINISHED'}
        assert ctx.space_data.edit_tree == tree
        bpy.ops.node.view_all()
        ctx.space_data.show_region_ui = True
    yield .55
    next(r for r in area.regions if r.type == 'UI').active_panel_category = 'Designer'
    ctx.preferences.view.ui_scale = 1.25
    yield .5
    with ctx.temp_override(area=area, region=region):
        bpy.ops.node.view_all()
    yield .6
    bpy.ops.screen.screenshot(filepath=str(Path(sys.argv[-1]) / 'graph_group.png'))
    bpy.ops.ed.undo()
    yield .35
    assert len(md.active(ctx).nodes) == 4
    print("PASS group controls and undo")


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
