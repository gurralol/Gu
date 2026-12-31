# SPDX-License-Identifier: GPL-2.0-or-later
"""Save and read the complete workspace, including the node editor, during startup tree updates."""
import sys
import tempfile
import traceback
from pathlib import Path
import bpy
import numpy as np
from bl_operators import material_designer as md, material_designer_space as space


def check():
    ctx = bpy.context
    node = next(a for a in ctx.screen.areas if a.ui_type == md.TREE)
    assert node.spaces.active.node_tree == bpy.data.node_groups["Ceramic"]
    with ctx.temp_override(area=node, region=space._region(node)):
        tree = md.active(ctx)
        assert tree.pinned and tree.inspect == 'height'
        reference = md.evaluate(tree, 37, 19)['height']
        bpy.ops.ed.undo_push(message="Original")
        next(n for n in tree.nodes if getattr(n, 'op', '') == 'TILE_GENERATOR').p_Seed += 1
        bpy.ops.ed.undo_push(message="Altered")
    bpy.ops.ed.undo()
    tree = bpy.data.node_groups['Ceramic']
    np.testing.assert_array_equal(reference, md.evaluate(tree, 37, 19)['height'])


def save(path):
    ctx = bpy.context
    assert bpy.ops.material.designer_template(template='TILE') == {'FINISHED'}
    tree = md.active(ctx)
    tree.name = "Ceramic"
    tree.pinned, tree.inspect = True, 'height'
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path, load_ui=True)


def foreground():
    ctx = bpy.context
    for value in ('PRESS', 'RELEASE'):
        ctx.window.event_simulate(type='ESC', value=value)
    yield .4
    assert bpy.ops.material.designer_workspace() == {'FINISHED'}
    yield 1.4
    with tempfile.TemporaryDirectory() as tmp:
        save(str(Path(tmp) / 'Ceramic.blend'))
        yield 1.5
        state = space.view(ctx)
        assert space.enabled(ctx) and state.output == 'height' and state.studio and not state.error, state
        check()
        yield .7
        assert space.view(ctx).output == "height"
        bpy.ops.screen.screenshot(filepath=str(Path(sys.argv[-1]) / 'designer_reload.png'))
        # Simulate the old zero-user layout on a disposable copy. The project still has a
        # complete set of other workspaces and its graph must remain readable.
        ctx.window.workspace = ctx.workspace.copy()
        yield .6
        ctx.workspace.use_fake_user = False
        if not ctx.workspace.users:
            path = str(Path(tmp) / 'Missing workspace.blend')
            bpy.ops.wm.save_as_mainfile(filepath=path)
            bpy.ops.wm.open_mainfile(filepath=path, load_ui=True)
            yield .7
            assert ctx.workspace and ctx.screen and bpy.data.node_groups['Ceramic']
            print("PASS missing workspace recovery")
    print("PASS workspace restoration and undo")


def step():
    try:
        return next(test)
    except StopIteration:
        pass
    except Exception:
        traceback.print_exc()
    bpy.ops.wm.quit_blender()


if bpy.app.background:
    with tempfile.TemporaryDirectory() as tmp:
        area = next(a for a in bpy.context.screen.areas if a.type == 'VIEW_3D')
        area.ui_type = md.TREE
        save(str(Path(tmp) / 'Ceramic.blend'))
        check()
        print("PASS workspace reload")
else:
    test = foreground()
    bpy.app.timers.register(step, first_interval=.55, persistent=True)
