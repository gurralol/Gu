# SPDX-License-Identifier: GPL-2.0-or-later
"""Run foreground with isolated TMPDIR and -- DIR, then background with -- DIR --verify."""
import json
import os
from pathlib import Path
import shutil
import sys
import time
import traceback

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from native_save import read

folder = Path(sys.argv[sys.argv.index('--') + 1]).resolve()
original = folder / 'manual.blend'
recovery = folder / 'recovery.blend'


def sculpt_state():
    return json.dumps(bpy.context.object.data['_bp_sculpt_layers'].to_dict(), sort_keys=True)


def sculpt_edit(**kwargs):
    assert bpy.ops.object.mode_set(mode='SCULPT') == {'FINISHED'}
    assert bpy.ops.sculpt.layer_edit(**kwargs) == {'FINISHED'}
    assert bpy.ops.object.mode_set(mode='OBJECT') == {'FINISHED'}


def verify():
    with np.load(folder / 'edits.npz') as edits:
        for path in (original, recovery):
            assert bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False) == {'FINISHED'}
            assert 'Canceled' not in bpy.data.images
            assert sculpt_state() == path.with_suffix('.json').read_text()
            stack = bpy.context.object.active_material.native_paint
            assert stack.is_valid and stack.entries[stack.active_uid].kind == 'MASK'
            for key, data in edits.items():
                entry = stack.entries[key]
                assert entry.image.packed_file
                if path == original:
                    assert not np.array_equal(read(entry.image), data)
                else:
                    np.testing.assert_array_equal(read(entry.image), data)
    print("PASS timed recovery, manual revision and latest hidden pixels")


def run():
    assert not bpy.app.background and not original.exists()
    prefs = bpy.context.preferences
    prefs.use_preferences_save = False
    prefs.filepaths.use_auto_save_temporary_files = True
    prefs.filepaths.auto_save_time = 1
    sculpt_edit(action='ADD', name='Details')
    original.with_suffix('.json').write_text(sculpt_state())
    stack = bpy.context.object.active_material.native_paint
    stack.initialize(resolution=64)
    layer = stack.add('LAYER')
    layer.hidden = True
    images = {}
    for role in ('color', 'height', 'mask'):
        image = bpy.data.images.new(role, 64, 64, alpha=True, float_buffer=role == 'height')
        if role == 'mask':
            entry = stack.add('MASK', image=image, parent_uid=layer.uid)
        else:
            channel = stack.add('CHANNEL', role=role, parent_uid=layer.uid)
            entry = stack.add('TARGET', image=image, parent_uid=channel.uid)
        images[entry.uid] = image
    stack.select(entry.uid)
    assert bpy.ops.wm.save_as_mainfile(filepath=str(original)) == {'FINISHED'}
    prior = original.read_bytes()
    # The window manager processes the save notifier at the next event loop iteration.
    if '--immediate' in sys.argv:
        edit(images, prior)
    else:
        bpy.app.timers.register(lambda: edit(images, prior), first_interval=1)


def edit(images, prior):
    sculpt_edit(action='EDIT', influence=-.5)
    assert sculpt_state() != original.with_suffix('.json').read_text()
    recovery.with_suffix('.json').write_text(sculpt_state())
    for i, image in enumerate(images.values()):
        image.pixels.foreach_set(np.random.default_rng(i).random(len(image.pixels), dtype=np.float32))
        image.update()
    np.savez(folder / 'edits.npz', **{uid: read(im) for uid, im in images.items()})
    assert bpy.ops.paint.native_schedule(output='Canceled') == {'FINISHED'}
    assert bpy.ops.paint.native_schedule(cancel=True) == {'FINISHED'}
    bpy.ops.ed.undo_push(message="Pending edits")
    assert bpy.data.is_dirty
    path = Path(bpy.app.tempdir).parent / f'manual_{os.getpid()}_autosave.blend'
    started = time.monotonic()
    print("Waiting for timer", path, flush=True)

    def poll():
        try:
            if not path.exists():
                assert bpy.data.is_dirty, "Delayed notifier cleared newer edits"
                assert time.monotonic() - started < 95, "Autosave did not run"
                return 1
            assert original.read_bytes() == prior
            assert all(image.is_dirty for image in images.values())
            shutil.copyfile(path, recovery)
            print("PASS autosave after", time.monotonic() - started, flush=True)
        except Exception:
            traceback.print_exc()
        bpy.ops.wm.quit_blender()
        return None

    bpy.app.timers.register(poll, first_interval=1)


if '--verify' in sys.argv:
    verify()
else:
    bpy.context.preferences.view.show_splash = False
    bpy.app.timers.register(run, first_interval=2)
