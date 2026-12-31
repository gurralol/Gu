# SPDX-License-Identifier: GPL-2.0-or-later
"""Foreground, --enable-event-simulate -- DIR."""
import sys
import tempfile
from pathlib import Path

import bpy
from bl_operators import material_designer as md

sys.path.insert(0, str(Path(__file__).parent))
from designer_exchange import example
from designer_filters_live import step, override

folder = Path(sys.argv[-1])
temp = tempfile.TemporaryDirectory()
root = Path(temp.name)/'Opal'


def key(name):
    for value in ('PRESS', 'RELEASE'):
        bpy.context.window.event_simulate(type=name, value=value)


def start():
    key('ESC')
    area = next(a for a in bpy.context.screen.areas if a.type == 'VIEW_3D')
    area.ui_type = md.TREE
    step(dialog)


def dialog():
    with override():
        if bpy.context.preferences.view.ui_scale < 1.2:
            md.activate(bpy.context, example())
            assert bpy.ops.material.designer_publish_set(directory='') == {'CANCELLED'}
        bpy.ops.node.view_all()
        result = bpy.ops.material.designer_publish_set('INVOKE_DEFAULT', directory=str(root),
                                                       width=96, height=48, normal='DIRECTX')
        assert result == {'RUNNING_MODAL'}
    step(confirm)


def confirm():
    scale = bpy.context.preferences.view.ui_scale
    bpy.ops.screen.screenshot(filepath=str(folder / f"publish-set-{scale:.2f}.png"))
    if scale < 1.2:
        key('ESC')
        bpy.context.preferences.view.ui_scale = 1.25
        step(dialog)
    else:
        assert not root.exists()
        key('RET')
        step(check)


def check():
    assert (root/'Source/pack.json').exists()
    assert (root/'Frozen/normal.exr').exists()
    bpy.ops.ed.undo_push(message="Before frozen material")
    count = len(bpy.data.materials)
    assert bpy.ops.material.designer_import_material('EXEC_DEFAULT', True, directory=str(root)) == {'FINISHED'}
    assert len(bpy.data.materials) == count+1
    assert bpy.ops.ed.undo() == {'FINISHED'}
    assert len(bpy.data.materials) == count
    temp.cleanup()
    print("PASS publish dialog cancellation, local EXR set, import and undo")
    bpy.ops.wm.quit_blender()


step(start)
