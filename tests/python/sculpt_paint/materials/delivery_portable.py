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
    original = image.filepath
    copy = portable.collect(folder)
    assert not bpy.data.filepath and image.filepath == original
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
