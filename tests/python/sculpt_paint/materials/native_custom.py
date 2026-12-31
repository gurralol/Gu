# SPDX-License-Identifier: GPL-2.0-or-later
"""Independent linear scalar, sRGB emission and signed vector outputs survive copying and export."""
from pathlib import Path
import sys
import tempfile

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from native_eval import evaluate


def rejected(fn, **kwargs):
    try:
        fn(**kwargs)
    except RuntimeError:
        return
    raise AssertionError(kwargs)


def test(folder):
    obj = bpy.context.object
    mat = obj.active_material
    mat.node_tree.nodes.clear()
    stack = mat.native_paint
    edit = bpy.ops.paint.native_layer
    assert edit(action='START', resolution=32) == {'FINISHED'}
    owner = stack.entries[stack.entries[stack.active_uid].parent_uid].parent_uid
    expected = {}
    for role, values in [('user_wear', (.2, .4, .6, .8)), ('emission', (.6, .4, .2, .8)),
                         ('tangent', (-.25, .75, .125, .5))]:
        assert edit(action='CANVAS', uid=owner, channel=role, name=role) == {'FINISHED'}
        target = stack.entries[stack.active_uid]
        stack.entries[target.parent_uid].opacity = .5
        target.image.pixels[:] = values * 1024
        target.image.update()
        data = np.array(target.image.pixels[:]).reshape(32, 32, 4)
        if role == 'user_wear':
            data[..., :3] = data[..., :1]
        elif role == 'emission':
            data[..., :3] = ((data[..., :3] + .055) / 1.055) ** 2.4
        data[..., 3] *= .5
        data[..., :3] *= data[..., 3:]
        expected[role] = data
        np.testing.assert_allclose(evaluate(role, 13), data, atol=1e-6)
    bad = stack.add('CHANNEL', role='../escape', parent_uid=owner)
    rejected(bpy.ops.paint.native_export, directory=str(folder / 'unsafe'))
    rejected(edit, action='FLATTEN', name='Unsafe')
    assert not list(folder.iterdir()) and 'Unsafe' not in bpy.data.materials
    stack.remove(bad)
    assert bpy.ops.paint.native_export(directory=str(folder / 'maps')) == {'FINISHED'}
    for role, data in expected.items():
        im = bpy.data.images.load(str(folder / 'maps' / (role + '.exr')))
        np.testing.assert_allclose(np.array(im.pixels[:]).reshape(data.shape), data, atol=1e-6)
        bpy.data.images.remove(im)
    for mode in ('MERGE', 'FLATTEN'):
        assert edit(action=mode, name=mode) == {'FINISHED'}
    path = str(folder / 'outputs.blend')
    names = (mat.name, 'MERGE', 'FLATTEN')
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
    for name in names:
        bpy.context.object.active_material = bpy.data.materials[name]
        for role, data in expected.items():
            np.testing.assert_allclose(evaluate(role, 7), data, atol=1e-6)
    print("PASS custom data, emission and vector merge, flatten, export, reload and unsafe name refusal")


with tempfile.TemporaryDirectory() as tmp:
    test(Path(tmp))
