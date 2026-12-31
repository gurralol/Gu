# SPDX-License-Identifier: GPL-2.0-or-later
"""Operator and independent headless CLI checks. No external files required."""
import json
from pathlib import Path
import subprocess
import tempfile

import bpy
import numpy as np
from bl_operators import material_designer as md, material_exchange as exchange


def test(root):
    tree = md.new('Batch')
    white = md.add(tree, 'CONSTANT', Value=1.)
    md.output(tree, white, 'Value', 'opacity')
    bpy.context.view_layer.objects.active = None
    ops = bpy.ops.material
    assert ops.designer_validate(graph=tree.name) == {'FINISHED'}
    assert ops.designer_evaluate(graph=tree.name, width=28, height=48) == {'FINISHED'}
    assert ops.designer_publish(graph=tree.name, directory=str(root/'published'), width=24) == {'FINISHED'}
    assert (root/'published/Source/pack.json').exists()
    assert ops.designer_bake(graph=tree.name, directory=str(root/'baked'), width=30) == {'FINISHED'}
    assert (root/'baked/opacity.exr').exists()
    assert ops.designer_bake(graph=tree.name, directory=str(root/'baked')) == {'CANCELLED'}
    assert ops.designer_evaluate(graph='Missing') == {'CANCELLED'}
    assert not exchange.batch_export([])['ok']
    mesh = md.add(tree, 'MESH_MAP', Role='AO')
    md.output(tree, mesh, 'Value', 'ao')
    image = bpy.data.images.new('Fixture', 8, 8, alpha=True)
    image.pixels.foreach_set(np.ones(8*8*4, np.float32))
    image.update()
    image.pack()
    image.use_fake_user = True
    job = dict(task='evaluate', graph='Batch', width=8)
    good = dict(job, maps={'AO': image.name})
    bad = dict(job, task='bake', directory=str(root/'incomplete'))
    report = root/'operators.json'
    assert ops.designer_batch_export(options=json.dumps([bad, good]), report_file=str(report)) == {'CANCELLED'}
    result = json.loads(report.read_text())
    first, second = result['jobs']
    assert first['outputs']['opacity']['ok'] and 'AO' in first['errors']['ao']
    assert second['ok'] and not result['ok'] and not (root/'incomplete').exists()
    assert ops.designer_batch_export(options=json.dumps([good])) == {'FINISHED'}
    blend = root/'jobs.blend'
    bpy.ops.wm.save_as_mainfile(filepath=str(blend))
    runner = Path(__file__).resolve().parents[4]/'tools/painting/designer_batch.py'
    for failure in (False, True):
        jobs = root/'jobs.json'
        jobs.write_text(json.dumps([bad, good] if failure else [good]))
        output = root/f'result-{failure}.json'
        command = [bpy.app.binary_path, '-b', '--factory-startup', '--disable-autoexec', '--offline-mode',
                   '-noaudio', '-t', '2', str(blend), '--python-exit-code', '1', '-P', str(runner),
                   '--', str(jobs), str(output)]
        child = subprocess.run(command, capture_output=True, timeout=60, text=True)
        assert child.returncode == int(failure), child.stdout+child.stderr
        assert 'MATERIAL_DESIGNER_REPORT=' in child.stdout
        assert json.loads(output.read_text())['ok'] != failure
    print("PASS five graph operators, no active object, per-output failures, CLI exit status 0 and 1")


with tempfile.TemporaryDirectory() as work:
    test(Path(work))
