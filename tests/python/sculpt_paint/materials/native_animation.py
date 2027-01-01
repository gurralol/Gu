# SPDX-License-Identifier: GPL-2.0-or-later
"""Check stable native animation paths and evaluated output after layer edits."""
from pathlib import Path
import sys
import tempfile

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from native_eval import evaluate


def material():
    return bpy.context.object.active_material


def keyed_stack(folder):
    mat = material()
    mat.node_tree.nodes.clear()
    stack = mat.native_paint
    stack.initialize(resolution=32)
    uid = 'ink "A" \\ edge'
    layer = stack.add('LAYER', name='Ink', uid=uid)
    layer.fill = True
    channel = stack.add('CHANNEL', role='color', parent_uid=uid)
    channel.value = (.25, 0, .75, 1)
    other = stack.add('LAYER', name='Ink')
    other.fill = True
    other_uid = other.uid
    other.opacity = .125
    for frame, amount in ((1, .25), (11, .75)):
        layer.opacity = amount
        channel.value[1] = amount
        assert layer.keyframe_insert(data_path='opacity', frame=frame)
        assert channel.keyframe_insert(data_path='value', index=1, frame=frame)
    assert mat.path_resolve(layer.path_from_id()) == layer

    def verify():
        for frame, amount in ((11, .75), (1, .25), (6, .5)):
            bpy.context.scene.frame_set(frame)
            entries = material().native_paint.entries
            assert entries[uid].opacity == amount, (frame, entries[uid].opacity)
            assert entries[other_uid].opacity == .125
            expected = np.array([.25, amount, .75, 1]) * amount
            np.testing.assert_allclose(evaluate('color')[0, 0], expected, atol=1e-6)

    verify()
    assert bpy.ops.paint.native_layer(action='UP', uid=uid) == {'FINISHED'}
    assert stack.entries[0] == other
    verify()
    path = str(folder / 'keyed.blend')
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
    verify()
    print("PASS escaped animation paths, reordered opacity and color keys, subrange and reload")


with tempfile.TemporaryDirectory() as tmp:
    keyed_stack(Path(tmp))
