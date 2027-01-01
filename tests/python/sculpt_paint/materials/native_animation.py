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


def live_stack(folder):
    from native_publish import edit, publish, verify, render
    bpy.ops.wm.read_factory_settings()
    stack = material().native_paint
    stack.initialize(resolution=32)
    assert edit(action='FILL') == {'FINISHED'}
    channel = next(e for e in stack.entries if e.role == 'color')
    for frame, color in ((1, (1, .001, .001)), (3, (.001, .001, 1))):
        channel.value = (*color, 1)
        assert channel.keyframe_insert(data_path='value', frame=frame)
    assert publish(live=True) == {'FINISHED'}
    scene = bpy.context.scene
    for frame in (1, 3, 2):
        scene.frame_set(frame)
        verify()
    path = str(folder / 'live.blend')
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
    scene = bpy.context.scene
    for engine in ['CYCLES'] + (['BLENDER_EEVEE'] if '--eevee' in sys.argv else []):
        for frame, index in ((1, 0), (3, 2)):
            scene.frame_set(frame)
            verify()
            rgb = render(folder, engine, f'{engine}-{frame}')
            assert rgb[index] > rgb[2-index] + .1, (engine, frame, rgb)
        # Exercise the renderer's own frame advancement without frame_set.
        scene.frame_start, scene.frame_end, scene.frame_step = 1, 3, 2
        scene.render.filepath = str(folder / (engine + '-sequence-####'))
        assert bpy.ops.render.render(animation=True) == {'FINISHED'}
        for frame, index in ((1, 0), (3, 2)):
            image = bpy.data.images.load(scene.render.frame_path(frame=frame))
            rgb = np.array(image.pixels[:]).reshape(96, 96, 4)[38:58, 38:58, :3].mean(axis=(0, 1))
            bpy.data.images.remove(image)
            assert rgb[index] > rgb[2-index] + .1, (engine, frame, rgb)
    print("PASS live animated keys, frame changes, background rendering and reload")


with tempfile.TemporaryDirectory() as tmp:
    keyed_stack(Path(tmp))
    live_stack(Path(tmp))
