# SPDX-License-Identifier: GPL-2.0-or-later
"""The script in PAINTING_SCRIPTS.md, run as written in a second process."""
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import bpy

GUIDE = Path(__file__).resolve().parents[4] / 'docs/plans/materials/PAINTING_SCRIPTS.md'
ROLES = ('BaseColor', 'Normal', 'ORM')


def run(blend, script, folder):
    result = subprocess.run([bpy.app.binary_path, '--background', '--factory-startup', str(blend), '--python-exit-code',
                             '1', '--python', str(script), '--', str(folder)], capture_output=True, text=True)
    summary = re.search(r'^RESULT (.*)$', result.stdout, re.M)
    assert summary, result.stdout + result.stderr
    return result.returncode, json.loads(summary[1])


text = GUIDE.read_text(encoding='utf-8')
for name in re.findall(r'^\| `(\w+)\.(\w+)\(', text, re.M):
    assert hasattr(bpy.types, '{}_OT_{}'.format(name[0].upper(), name[1])), name

with tempfile.TemporaryDirectory() as folder:
    folder = Path(folder)
    script, blend = folder/'export.py', folder/'model.blend'
    script.write_text(re.search(r'```python\n(.*?)```', text, re.S)[1], encoding='utf-8')
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(blend))
    assert run(blend, script, folder/'none') == (1, {'materials': [], 'errors': {}})
    for name in ("One", "Two"):
        bpy.ops.mesh.primitive_cube_add()
        mat = bpy.data.materials.new(name)
        bpy.context.object.data.materials.append(mat)
        assert bpy.ops.material.native_start(resolution=64) == {'FINISHED'}
        assert bpy.ops.paint.native_layer(action='FILL', name="Fill", color=(.5, .1, .1, 1)) == {'FINISHED'}
        mat.paint_bake.samples = 4
    bpy.ops.wm.save_as_mainfile(filepath=str(blend))
    code, summary = run(blend, script, folder/'textures')
    assert (code, summary['errors'], sorted(summary['materials'])) == (0, {}, ["One", "Two"]), summary
    assert sorted(p.name for p in (folder/'textures').iterdir()) == sorted(
        f"{name}_{role}.png" for name in ("One", "Two") for role in ROLES)
    # One material cannot be exported. The other one still is, and the process fails.
    node = next(n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    noise = mat.node_tree.nodes.new('ShaderNodeTexNoise')
    mix = next(l.from_node for l in mat.node_tree.links if l.to_socket == node.inputs['Base Color'])
    mat.node_tree.links.new(noise.outputs[1],
                            next(s for s in mix.inputs if s.name == 'A' and s.type == 'RGBA' and s.enabled))
    bpy.ops.wm.save_as_mainfile(filepath=str(blend))
    code, summary = run(blend, script, folder/'partly')
    assert code == 1 and list(summary['errors']) == ["Two export"], summary
    assert sorted(p.name for p in (folder/'partly').iterdir()) == sorted(f"One_{role}.png" for role in ROLES)
print("PASS the documented script, its exit code and partial failures")
