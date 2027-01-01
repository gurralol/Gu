# SPDX-License-Identifier: GPL-2.0-or-later
"""Run separately. Reproduce control deletion with cold reads of both saved revisions."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import bpy
import numpy as np
from bl_operators import material_designer as md, material_graph_paint as gp

sys.path.insert(0, str(Path(__file__).parent))
from native_eval import evaluate

SEED = 22491


def stage(root, action):
    ctx = bpy.context
    path = root / 'designer.blend'
    if action == 'create':
        ctx.object.active_material.node_tree.nodes.clear()
        assert bpy.ops.paint.native_layer(action='START', resolution=128) == {'FINISHED'}
        tree = md.new('Glaze')
        node = md.add(tree, 'FRACTAL', Seed=SEED)
        control = md.expose(node, 'Scale', name='Grain')
        md.output(tree, node, 0, 'roughness')
        layer = md.apply(ctx, tree, overrides={control.uid: 11})
        stack = ctx.object.active_material.native_paint
        dab = dict(name='Wear', mouse=(.45, .35), mouse_event=(.45, .35), pressure=1, size=17,
                   time=0, x_tilt=0, y_tilt=0, location=(0, 0, 0), is_start=True)
        assert bpy.ops.paint.native_record(erase=True, stroke=[dab]) == {'FINISHED'}
        np.save(root / 'pixels.npy', evaluate('roughness'))
        layer.hidden = True
        (root / 'identity.json').write_text(json.dumps([layer.uid, stack.active_uid, control.uid]))
        bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True)
        return
    bpy.ops.wm.open_mainfile(filepath=str(path) + ('1' if action == 'backup' else ''))
    layer_id, canvas_id, key = json.loads((root / 'identity.json').read_text())
    stack = ctx.object.active_material.native_paint
    assert stack.active_uid == canvas_id and stack.entries[canvas_id].image['_gu_native_dabs']['count'] == 1
    layer = gp.native_layer(stack)
    owner = gp.native_instance(stack, layer)
    assert layer.hidden and layer.uid == layer_id and owner[key] == 11
    layer.hidden = False
    expected = np.load(root / 'pixels.npy')
    np.testing.assert_array_equal(evaluate('roughness'), expected)
    node = next(n for n in owner['graph_source'].nodes if getattr(n, 'op', '') == 'FRACTAL')
    if action == 'backup':
        assert node.controls[0].uid == key
        gp.regenerate_native(ctx, stack)
        np.testing.assert_array_equal(evaluate('roughness'), expected)
        return
    if action == 'replace':
        node.controls.clear()
        md.expose(node, 'Scale', name='Grain')
    assert node.controls[0].uid != key
    before = {im.session_uid for im in bpy.data.images}
    try:
        gp.regenerate_native(ctx, stack)
    except ValueError as error:
        assert 'missing graph controls' in str(error)
    else:
        raise AssertionError("Rebound a local control by label")
    assert before == {im.session_uid for im in bpy.data.images}
    assert owner[key] == 11
    np.testing.assert_array_equal(evaluate('roughness'), expected)
    if action == 'replace':
        layer.hidden = True
        ctx.preferences.filepaths.save_version = 1
        bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=False)


def run():
    root = Path(tempfile.mkdtemp(prefix='gu-designer-recovery-'))
    print("Designer recovery seed", SEED, "checkpoints", root, flush=True)
    for action in ('create', 'replace', 'current', 'backup'):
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
    print("PASS four cold processes, same-label control replacement, hidden edits, current and backup")


if sys.argv[-3:-2] == ['child']:
    stage(Path(sys.argv[-2]), sys.argv[-1])
else:
    run()
