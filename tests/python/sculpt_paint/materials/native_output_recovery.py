# SPDX-License-Identifier: GPL-2.0-or-later
"""Reopen all optional material channels with and without visible paint."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import bpy
import numpy as np
from bl_operators.material_channels import BUILTIN, RANGES, SOCKETS

sys.path.insert(0, str(Path(__file__).parent))
from native_eval import evaluate
from native_publish import outputs

SEED = 29103


def state(stack):
    return [[e.uid, e.parent_uid, e.name, e.role, e.kind, e.locked, e.hidden, e.shader_output,
             e.opacity, list(e.value), e.image.name if e.image else None] for e in stack.entries]


def capture(root, stack, revision, writing):
    filename = root / f'{revision}.json'
    metadata = [stack.active_uid, state(stack)]
    if writing:
        filename.write_text(json.dumps(metadata))
    else:
        assert metadata == json.loads(filename.read_text())
    for item in stack.entries:
        if not item.image:
            continue
        path = root / f'{revision}-{item.uid}.npy'
        data = np.asarray(item.image.pixels[:], dtype='f').reshape(32, 32, 4)
        if writing:
            np.save(path, data)
        else:
            assert item.image.packed_file
            np.testing.assert_array_equal(data, np.load(path), err_msg=item.image.name)
    if writing:
        return
    # Derive expected adapter pixels independently from the editable sources.
    images = outputs()
    assert set(images) == set(range(1, 35))
    for node in bpy.context.object.active_material.node_tree.nodes:
        key = node.get('_gu_native_output_v1')
        if not key or node.type != 'TEX_IMAGE':
            continue
        image = node.image
        assert image.packed_file and image.users == 1
        role = ('color', 'roughness', 'metallic', 'height')[key-1] if key <= 4 else next(
            'tangent_normal' if name == 'normal' else name for name, socket in SOCKETS.items()
            if socket == node.label)
        expected = evaluate(role if key <= 4 else 'shader.' + role)
        actual = np.asarray(image.pixels[:], dtype='f').reshape(expected.shape)
        if image.alpha_mode == 'CHANNEL_PACKED':
            actual[..., :3] *= actual[..., 3:]
        np.testing.assert_allclose(actual, expected, rtol=0, atol=1e-6, err_msg=role)


def stage(root, action):
    path = root / 'outputs.blend'
    edit = bpy.ops.paint.native_layer
    if action == 'create':
        assert edit(action='START', resolution=32) == {'FINISHED'}
        stack = bpy.context.object.active_material.native_paint
        owner = stack.entries[0]
        for key in BUILTIN:
            role = 'tangent_normal' if key == 'normal' else key
            assert edit(action='OUTPUT', uid=owner.uid, name=key, channel=role,
                        range_max=RANGES.get(key, 1)) == {'FINISHED'}
        owner.hidden = True
        assert bpy.ops.paint.native_publish(live=True) == {'FINISHED'}
    else:
        assert bpy.ops.wm.open_mainfile(filepath=str(path) + ('1' if action == 'backup' else '')) == {'FINISHED'}
        stack = bpy.context.object.active_material.native_paint
        capture(root, stack, int(action == 'current'), False)
        if action != 'edit':
            return
        stack.entries[0].hidden = False
    revision = int(action == 'edit')
    rng = np.random.default_rng(SEED + revision)
    for item in stack.entries:
        if item.image:
            item.image.pixels.foreach_set(rng.random(32*32*4, dtype='f'))
            item.image.update()
    capture(root, stack, revision, True)
    bpy.context.preferences.filepaths.save_version = 1
    assert bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=not revision) == {'FINISHED'}
    capture(root, stack, revision, False)


def run():
    root = Path(tempfile.mkdtemp(prefix='gu-outputs-'))
    print("Output recovery seed", SEED, "checkpoints", root, flush=True)
    for action in ('create', 'edit', 'current', 'backup'):
        profile = root / action
        profile.mkdir()
        with (root / 'operations.log').open('a') as log:
            print(action, file=log)
        result = subprocess.run([bpy.app.binary_path, '-b', '--factory-startup', '--offline-mode',
                                 '--disable-autoexec', '-t', '2', '-noaudio', '--python-exit-code', '1',
                                 '-P', str(Path(__file__).resolve()), '--', 'child', str(root), action],
                                cwd=root, env={**os.environ, 'BLENDER_USER_CONFIG': str(profile)},
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=100)
        (root / (action + '.log')).write_bytes(result.stdout)
        assert result.returncode == 0, (action, result.stdout[-1700:])
    shutil.rmtree(root)
    print("PASS four offline processes, 31 optional channels, hidden backup and 34 live shader images")


if sys.argv[-3:-2] == ['child']:
    stage(Path(sys.argv[-2]), sys.argv[-1])
else:
    run()
