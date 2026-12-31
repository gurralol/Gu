# SPDX-License-Identifier: GPL-2.0-or-later
"""Compare cached, evicted and reference output after native paint and metadata changes."""
import sys
import tempfile
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from native_eval import evaluate
from steel_test import view, samples, activate, paint, pixels


def stack():
    return bpy.context.object.active_material.native_paint


def preview(name='Preview', role='color'):
    assert bpy.ops.paint.native_evaluate(output=name, reuse=True, block=128, channel=role,
                                         report_blocks=True) == {'FINISHED'}
    return bpy.data.images[name]


def check(name='Preview', role='color'):
    expected = evaluate(role)
    actual = preview(name, role)
    np.testing.assert_array_equal(pixels(actual), expected.ravel())
    return actual


def refuse(name):
    before = pixels(bpy.data.images[name])
    try:
        preview(name)
    except RuntimeError:
        pass
    else:
        raise AssertionError("Replaced a non-preview image")
    np.testing.assert_array_equal(pixels(bpy.data.images[name]), before)


def test(folder):
    mat = bpy.context.object.active_material
    mat.node_tree.nodes.clear()
    stack().initialize(resolution=512)
    op = bpy.ops.paint.native_layer
    assert op(action='FILL', name='Ground', color=(.2, .4, .6, 1)) == {'FINISHED'}
    ground = stack().active_uid
    assert op(action='PAINT', name='Scratch') == {'FINISHED'}
    parent = stack().entries[stack().active_uid].parent_uid
    layer = stack().entries[parent].parent_uid
    check()
    check()
    refuse("Scratch")
    rng = np.random.default_rng(413)
    for i in range(12):
        entry = stack().entries[layer]
        image = stack().entries[stack().active_uid].image
        image.pixels[int(rng.integers(len(image.pixels)))] = float(rng.random())
        image.update()
        if i % 2:
            entry.opacity = float(rng.random())
        if i % 3 == 2:
            stack().entries[ground].hidden ^= True
        if i % 4 == 3:
            bpy.data.images.remove(bpy.data.images["Preview"])
        check()
    image.pixels.foreach_set(rng.random(len(image.pixels), dtype=np.float32))
    image.update()
    check()
    assert op(action='DOWN', uid=layer) == {'FINISHED'}
    check()
    assert op(action='UP', uid=layer) == {'FINISHED'}
    stack().entries[ground].hidden = False
    stack().entries[layer].opacity = 1
    edited = check()
    edited.pixels[0] = .125
    edited.update()
    refuse(edited.name)
    bpy.data.images.remove(edited)
    check()
    with bpy.context.temp_override(**view()):
        bpy.ops.view3d.view_axis(type='FRONT')
        bpy.ops.view3d.view_selected()
    bpy.ops.paint.texture_paint_toggle()
    stack().select(stack().active_uid)
    ctx = view()
    activate(ctx, 'Gouache').use_alpha = True
    region = ctx['region']
    bpy.ops.ed.undo_push(message="Preview")
    for x, y in rng.uniform(.38, .62, (5, 2)):
        events = samples(lambda u, v: (region.width * (x + .06 * u), region.height * y), 'line', 20)
        paint(view(), events)
        check()
        assert bpy.ops.ed.undo() == {'FINISHED'}
        check()
        assert bpy.ops.ed.redo() == {'FINISHED'}
        check()
    path = str(folder / "preview.blend")
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
    assert 'Preview' not in bpy.data.images
    source = stack().entries[stack().active_uid].image
    check()
    source.reload()
    check()
    print("PASS incremental equality, source reload, eviction, authored image protection and undo")


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        test(Path(tmp))
