# SPDX-License-Identifier: GPL-2.0-or-later
"""Move a collected project and open with empty preferences and no online access."""
import os
from pathlib import Path, PureWindowsPath
import subprocess
import sys
import tempfile

import bpy
import numpy as np
from bl_operators import material_portable as portable, paint_export

sys.path.insert(0, str(Path(__file__).parent))
from delivery_templates import make


def setup(folder):
    stack = make()
    image = folder/'custom.png'
    paint_export.save_png(image, 'linear', np.ones((8, 8, 3)), np.ones((8, 8, 1)))
    override = stack.delivery.overrides.add()
    override.image = bpy.data.images.load(str(image))
    return override.image


def test(folder):
    image = setup(folder)
    # A second material has no shader and includes an external UV source
    # and hidden dirty pixels which only the project copy should commit.
    mat = bpy.data.materials.new("Native ink")
    mat.use_fake_user = True
    mat.node_tree.nodes.clear()
    stack = mat.native_paint
    stack.initialize(resolution=32)
    layer = stack.add('LAYER')
    layer.fill = True
    stack.add('CHANNEL', role='color', parent_uid=layer.uid)
    fill = stack.add('EFFECT', role='color.UV_FILL', parent_uid=layer.uid)
    fill.value = (1, 1, 0, 0)
    stack.add('TARGET', role='UV_TEXTURE', image=image, parent_uid=fill.uid)
    layer = stack.add('LAYER', uid='hidden')
    layer.hidden = layer.paint_rgb = True
    color = stack.add('CHANNEL', role='color', parent_uid=layer.uid)
    canvas = bpy.data.images.new("Ink", 32, 32, alpha=True)
    target = stack.add('TARGET', parent_uid=color.uid, image=canvas, uid='ink')
    stack.select(target.uid)
    canvas.pixels[:4] = (1, 0, 0, 1)
    canvas.update()
    assert canvas.is_dirty
    from native_eval import evaluate
    obj = bpy.context.object
    old = obj.active_material
    obj.active_material = mat
    np.save(folder / 'reference.npy', evaluate('color'))
    obj.active_material = old
    original = image.filepath
    copy = portable.collect(folder)
    assert not bpy.data.filepath and image.filepath == original
    assert canvas.is_dirty and canvas.pixels[0] == 1
    moved = copy.rename(folder/'Moved 项目')
    Path(original).write_bytes(b'changed upstream')
    env = dict(os.environ, BLENDER_USER_CONFIG=str(folder/'clean'))
    subprocess.run([bpy.app.binary_path, '-b', '--factory-startup', '--offline-mode', '--disable-autoexec',
                    '-t', '2', '-noaudio', str(moved/'Project.blend'), '--python-exit-code', '1',
                    '-P', __file__, '--', 'verify'], env=env, check=True, timeout=60)


def verify():
    folder = Path(bpy.data.filepath).parent
    image = bpy.context.object.active_material.paint_stack.delivery.overrides[0].image
    assert image.filepath.startswith('//Textures/') and not PureWindowsPath(image.filepath[2:]).is_absolute()
    assert abs(image.pixels[0]-1.) < .001
    source = Path(bpy.path.abspath(image.filepath))
    new = source.rename(folder/'renamed.png')
    wrong = folder/'bad'
    wrong.mkdir()
    (wrong/new.name).write_bytes(b'bad')
    assert portable.audit()[1]
    assert bpy.ops.material.portable_project(action='RELINK', directory=str(wrong)) == {'CANCELLED'}
    assert portable.relink(folder) == 1 and Path(bpy.path.abspath(image.filepath)) == new
    assert not portable.audit()[1] and abs(image.pixels[0]-1.) < .001
    from native_eval import evaluate
    from native_export import export, verify as verify_maps
    mat = bpy.data.materials['Native ink']
    bpy.context.object.active_material = mat
    assert bpy.ops.paint.native_check_sources(material_uid=mat.session_uid) == {'FINISHED'}
    stack = mat.native_paint
    assert stack.entries['hidden'].hidden and stack.entries['ink'].image.packed_file
    np.testing.assert_array_equal(stack.entries['ink'].image.pixels[:4], [1, 0, 0, 1])
    # Compare against the decoded 16-bit source from before collection.
    np.testing.assert_array_equal(evaluate('color'), np.load(folder.parent / 'reference.npy'))
    stack.entries['hidden'].hidden = False
    np.testing.assert_array_equal(evaluate('color')[0, 0], [1, 0, 0, 1])
    export(folder / 'Offline')
    verify_maps(folder / 'Offline')
    print("PASS portable native project, hidden edits, offline remap and EXR export")
    print("PASS offline factory portable copy, moved folder, changed upstream, hash relink")


def live(ctx, window, shot, key, folder):
    with tempfile.TemporaryDirectory() as tmp:
        setup(Path(tmp))
        for factor in (1., 1.25):
            ctx.preferences.view.ui_scale = factor
            yield .45
            with window('VIEW_3D'):
                bpy.ops.material.portable_project('INVOKE_DEFAULT', directory=tmp)
            yield .45
            shot(str(factor))
            key('ESC' if factor == 1. else 'RET')
            yield .5
            assert (Path(tmp)/'MaterialProject/Project.blend').exists() == (factor != 1.)
        assert bpy.ops.material.portable_project(directory=tmp) == {'CANCELLED'}


if __name__ == '__main__':
    if sys.argv[-1] == 'verify':
        verify()
    else:
        with tempfile.TemporaryDirectory() as tmp:
            test(Path(tmp))
