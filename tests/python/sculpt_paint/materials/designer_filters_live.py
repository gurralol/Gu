# SPDX-License-Identifier: GPL-2.0-or-later
"""Foreground, --enable-event-simulate -- DIR FAMILY."""
import sys
import traceback
from pathlib import Path

import bpy
from bl_operators import material_designer as md

sys.path.insert(0, str(Path(__file__).parent))
from designer_filters_graph import graph

folder, family = sys.argv[-2:]


def step(callback):
    def run():
        try:
            callback()
        except Exception:
            traceback.print_exc()
            bpy.ops.wm.quit_blender()
    bpy.app.timers.register(run, first_interval=.45)


def override():
    area = next(a for a in bpy.context.screen.areas if a.ui_type == md.TREE)
    region = next(r for r in area.regions if r.type == 'WINDOW')
    return bpy.context.temp_override(area=area, region=region)


def start():
    for value in ('PRESS', 'RELEASE'):
        bpy.context.window.event_simulate(type='ESC', value=value)
    area = next(a for a in bpy.context.screen.areas if a.type == 'VIEW_3D')
    area.ui_type = md.TREE
    step(add)


def add():
    with override():
        tree = graph(family)
        md.activate(bpy.context, tree)
        assert tree.nodes and tree.links
        bpy.ops.ed.undo_push(message="Example")
        assert bpy.ops.node.add_node('EXEC_DEFAULT', True, type=md.node_id('GAUSSIAN_BLUR')) == {'FINISHED'}
        extra = tree.nodes.active
        assert extra.op == 'GAUSSIAN_BLUR' and not extra.inputs[0].is_linked
        assert bpy.ops.ed.undo() == {'FINISHED'}
    step(frame)


def frame():
    with override():
        tree = md.active(bpy.context)
        assert tree.links and all(node.inputs[0].is_linked for node in tree.nodes
                                  if getattr(node, 'op', '') == 'GAUSSIAN_BLUR')
        bpy.ops.node.view_all()
    step(capture)


def capture():
    scale = bpy.context.preferences.view.ui_scale
    bpy.ops.screen.screenshot(filepath=str(Path(folder)/f"family-{family}-{scale:.2f}.png"))
    if scale < 1.2:
        bpy.context.preferences.view.ui_scale = 1.25
        step(frame)
    else:
        print("PASS foreground", family, "editor, linked graph, extra node and undo")
        bpy.ops.wm.quit_blender()


if __name__ == '__main__':
    step(start)
