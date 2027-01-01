# SPDX-License-Identifier: GPL-2.0-or-later
"""Delete the adapter, edit, undo, save, reopen, export and reconnect in a disposable project."""
from pathlib import Path
import tempfile
import sys

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from native_eval import evaluate
from native_export import export, verify
from native_publish import render
from native_brush import view, samples, activate, paint, pixels


def stack():
    return bpy.context.object.active_material.native_paint


def current():
    data = stack()
    return pixels(data.entries[data.active_uid].image)


def test(folder):
    mat = bpy.context.object.active_material
    count = len(mat.node_tree.nodes)
    edit = bpy.ops.paint.native_layer
    publish = bpy.ops.paint.native_publish
    assert edit(action='START', resolution=256) == {'FINISHED'}
    assert publish() == {'FINISHED'}
    assert len(mat.node_tree.nodes) == count + 6
    for node in list(mat.node_tree.nodes):
        if node.get('_gu_native_output_v1'):
            mat.node_tree.nodes.remove(node)
    assert len(mat.node_tree.nodes) == count
    with bpy.context.temp_override(**view()):
        bpy.ops.view3d.view_axis(type='FRONT')
        bpy.ops.view3d.view_selected()
    bpy.ops.paint.texture_paint_toggle()
    stack().select(stack().active_uid)
    ctx = view()
    activate(ctx, 'Gouache').use_alpha = True
    region = ctx['region']
    events = samples(lambda x, y: (region.width*x, region.height*y), 'line', 96)
    bpy.ops.ed.undo_push(message="Unconnected")
    original = current()
    paint(ctx, events)
    painted = current()
    assert np.count_nonzero(original != painted) > 40
    assert bpy.ops.ed.undo() == {'FINISHED'}
    np.testing.assert_array_equal(current(), original)
    assert bpy.ops.ed.redo() == {'FINISHED'}
    np.testing.assert_array_equal(current(), painted)
    bpy.ops.paint.texture_paint_toggle()
    expected = evaluate('color')
    path = str(folder / "unconnected.blend")
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
    np.testing.assert_array_equal(current(), painted)
    np.testing.assert_array_equal(evaluate('color'), expected)
    export(folder / 'maps')
    verify(folder / 'maps')
    assert len(bpy.context.object.active_material.node_tree.nodes) == count
    assert publish() == {'FINISHED'}
    first = render(folder, 'CYCLES', 'connected')
    assert publish(disconnect=True) == {'FINISHED'}
    without = render(folder, 'CYCLES', 'disconnected')
    assert np.any(abs(without - first) > .001), (first, without)
    assert publish() == {'FINISHED'}
    np.testing.assert_allclose(render(folder, 'CYCLES', 'reconnected'), first, atol=1/255, rtol=0)
    print("PASS painting, undo, redo, save, reopen and export after adapter deletion and reconnect")


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        test(Path(tmp))
