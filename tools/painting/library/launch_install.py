# SPDX-License-Identifier: GPL-2.0-or-later
"""Verify ZIP installs without a service. Run Blender with -- Stage5 Core theme [theme ...]."""
import json
from pathlib import Path
import sys
import tempfile

import bpy
import numpy as np
from bl_operators import material_eval as ev, material_pack as pack, material_publish
from bl_operators.material_browser_io import source_folder


def use(source, obj, item):
    material_publish.apply_graph(bpy.context, source / item['path'], item, 96, insert=False)
    mat = obj.active_material
    mat.use_fake_user = True
    mat['test_asset'] = item['id']
    inspect(mat, obj)
    return mat


def inspect(mat, obj):
    tree = mat.paint_stack.active['graph_source']
    assert tree and not tree.library and not tree.asset_data
    color, alpha = ev.evaluate(mat.paint_stack, 'color', obj=obj)
    assert np.isfinite(color).all() and np.isfinite(alpha).all() and np.ptp(color, axis=(0, 1)).max() > .001


def run(root, core, theme):
    assert not bpy.app.online_access
    source = core if theme == 'offline' else root / 'Packs' / theme
    archive = source.with_suffix('.zip')
    evidence = root / 'Install'
    evidence.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as work:
        parent = Path(work)
        with source_folder(archive) as unpacked:
            installed = pack.install(unpacked, parent)
        report = pack.validate_pack(installed, app_version=bpy.app.version)
        assert pack.current(report['id'], parent) == installed
        assert pack.file_digest(installed / 'pack.json') == pack.file_digest(source / 'pack.json')
        example = next(it for it in report['items'] if it['kind'] == 'procedural')
        use(installed, bpy.context.object, example)
        snapshot = dict(pack=report['id'], version=report['version'], ids=[it['id'] for it in report['items']],
                        dependencies=[dep for it in report['items'] for dep in it['dependencies']],
                        sha256=pack.file_digest(archive), applied=example['id'])
    assert not installed.exists()
    inspect(bpy.context.object.active_material, bpy.context.object)
    with (evidence / (theme + '.json')).open('x') as out:
        json.dump(snapshot, out, indent=2)
    print("PASS", theme, len(report['items']), example['id'], "applied from ZIP, local copy after removal")


if __name__ == '__main__':
    args = sys.argv[sys.argv.index('--') + 1:]
    for name in args[2:]:
        run(Path(args[0]), Path(args[1]), name)
