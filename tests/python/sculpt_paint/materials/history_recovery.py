# SPDX-License-Identifier: GPL-2.0-or-later
"""Test real autosave, reload, link and append after a disposable writer stops at save_pre."""
from pathlib import Path
import tempfile
import os
import sys
import subprocess
import bpy
import numpy as np
from bl_operators import material_history as h, material_strokes as strokes, material_eval

ctx = bpy.context


def writer(folder):
    assert bpy.app.background and os.environ.get("GU_DISPOSABLE_HISTORY_TEST") == str(folder)
    assert not list(folder.iterdir())
    ctx.preferences.filepaths.temporary_directory = str(folder)
    obj = ctx.object
    obj.name = "Restore me"
    obj.active_material.paint_stack.resolution = 64
    bpy.ops.material.paint_stack_setup(editable=True)
    bpy.ops.paint.texture_paint_toggle()
    stack = obj.active_material.paint_stack
    bpy.ops.material.paint_record()
    bpy.ops.wm.save_as_mainfile(filepath=str(folder/'project.blend'))
    tx = strokes.describe(ctx, stack, stack.active, seed=103)
    tx.update(space="UV", origin=[0, 0], scale=[1, 1], diameter=11,
              samples=[strokes.sample((12, 22)), strokes.sample((56, 76))])
    h.commit(stack, stack.active, stack.active.coverage, tx)
    # A sampled tip can go away after a native raster stroke. The checkpoint must survive.
    image = stack.active.coverage
    sys.path.insert(0, str(Path(__file__).parent))
    from steel_test import view, samples, activate
    override = view()
    with ctx.temp_override(**override):
        bpy.ops.view3d.view_axis(type='FRONT')
        bpy.ops.view3d.view_selected()
    brush = activate(override, "Gouache")
    tip = brush.mask_texture.image
    tip.save_render(str(folder/'external.png'))
    external = bpy.data.images.load(str(folder/'external.png'))
    # Assign the tip to a local texture so the essential brush asset remains untouched.
    local = brush.mask_texture.copy()
    local.image = external
    brush.mask_texture = local
    before = h.signature(image)
    with ctx.temp_override(**override):
        region = ctx.region
        events = samples(lambda x, y: (region.width*x, region.height*y), "curve", 128)
        assert bpy.ops.paint.image_paint(stroke=events, stroke_seed=91) == {'FINISHED'}
    assert h.signature(image) != before
    assert bpy.ops.material.stroke_checkpoint() == {'FINISHED'}
    material_eval.evaluate(stack, 'height')
    assert bpy.ops.wm.save_auto_save() == {'FINISHED'}

    def interrupt(_path):
        # Only the temporary child can reach this hook. The parent never loses its open file.
        os._exit(79)

    bpy.app.handlers.save_pre.append(interrupt)
    bpy.ops.wm.save_as_mainfile(filepath=str(folder/'project.blend'))
    raise RuntimeError("The save interruption did not execute")


def verify(mat, count):
    image = mat.paint_stack.active.coverage
    history = h.verify(image)
    assert history['count'] == count
    np.testing.assert_array_equal(h.pixels(image), h.replay(history, 1001))
    return h.signature(image)


def recover(folder):
    env = dict(os.environ, GU_DISPOSABLE_HISTORY_TEST=str(folder))
    run = subprocess.run([bpy.app.binary_path, '-b', '--factory-startup', '--offline-mode',
                          '--disable-autoexec', '-t', '2', '-noaudio', '--python-exit-code', '1',
                          '-P', str(Path(__file__).resolve()), '--', 'child', str(folder)], env=env, timeout=90)
    assert run.returncode == 79
    (folder/'external.png').rename(folder/'offline.png')
    bpy.ops.wm.open_mainfile(filepath=str(folder/'project.blend'), load_ui=False)
    initial = verify(ctx.object.active_material, 0)
    autosave, = folder.glob('*_autosave.blend')
    assert bpy.ops.wm.recover_auto_save(filepath=str(autosave)) == {'FINISHED'}
    restored = verify(ctx.object.active_material, 2)
    assert restored != initial
    path = str(folder/'recovered.blend')
    bpy.ops.wm.save_as_mainfile(filepath=path, compress=True)
    for linked in (True, False):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        with bpy.data.libraries.load(path, link=linked) as (_, target):
            target.objects = ["Restore me"]
        obj, = target.objects
        ctx.collection.objects.link(obj)
        ctx.view_layer.objects.active = obj
        assert bool(obj.library) == linked and verify(obj.active_material, 2) == restored
        if linked:
            assert bpy.ops.material.paint_record() == {'CANCELLED'}
        else:
            assert bpy.ops.material.paint_local_copy() == {'FINISHED'}
            assert verify(obj.active_material, 2) == restored
    print("PASS interrupted writer, autosave, packed recovery without cache, link, append and copy")


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[-2] == 'child':
        writer(Path(sys.argv[-1]))
    else:
        with tempfile.TemporaryDirectory() as work:
            recover(Path(work))
