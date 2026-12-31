# SPDX-License-Identifier: GPL-2.0-or-later
"""Test offline migration and packed project recovery. Run Blender with -- Stage5."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

import bpy
import numpy as np
from bl_operators import material_pack as pack, material_shelf_io as io, material_recipe
from bl_operators.material_browser_io import source_folder
from bl_operators.material_catalog import Catalog

sys.path.insert(0, str(Path(__file__).parent))
from launch_install import use, inspect

ORDER = ('character', 'stylized', 'offline', 'industrial', 'nature')


def install(folder, parent, timing):
    start = time.perf_counter()
    with source_folder(folder) as source:
        target = pack.install(source, parent)
    timing[folder.name] = round(time.perf_counter() - start, 3)
    print("Installed", folder.name, timing[folder.name], flush=True)
    return target


def migrate(root, parent, project):
    context = bpy.context
    prior = root.parent
    pilot = prior / 'Stage2' / 'Pilot'
    v1 = prior / 'Stage3' / 'Core'
    core = prior / 'Stage4' / 'Core.zip'
    timing = {}
    first = install(pilot, parent, timing)
    old = {i['id'] for i in pack.validate_pack(first)['items']}
    steel = first / 'assets/offline-smart-001/asset.blend'
    mat = io.apply_recipe(context, steel, resolution=96)
    mat['previous_recipe'] = True
    mat.use_fake_user = True
    private = io.save_recipe(context, parent)
    digest = pack.file_digest(private)
    # Simulate a bad download after install, retaining the modified revision and private recipe.
    steel.write_bytes(b'broken copy')
    try:
        pack.current('steel-pilot', parent)
    except ValueError:
        pass
    else:
        raise AssertionError("Corruption was not detected")
    repaired = pack.repair(pilot, parent)
    assert pack.current('steel-pilot', parent) == repaired != first
    assert steel.read_bytes() == b'broken copy'
    assert pack.remove('steel-pilot', parent, expected=repaired) == repaired
    initial = install(v1, parent, timing)
    initial_digest = pack.file_digest(initial / 'pack.json')
    latest = install(core, parent, timing)
    assert pack.current('paint-core', parent) == latest
    pack.remove('paint-core', parent, expected=latest)
    previous = pack.install(v1, parent)
    assert pack.current('paint-core', parent) == previous
    assert pack.file_digest(previous / 'pack.json') == initial_digest
    index = Catalog(parent)
    for name in ORDER:
        archive = core if name == 'offline' else root / 'Packs' / (name + '.zip')
        revision = install(archive, parent, timing)
        report = pack.validate_pack(revision, app_version=bpy.app.version)
        if name == 'offline':
            assert old <= {i['id'] for i in report['items']}
        index.add(revision, report)
        item = next(i for i in report['items'] if i['kind'] == 'procedural')
        use(revision, context.object, item)
    assert len(index.search('Installed')) == 970
    assert pack.file_digest(private) == digest and private.exists()
    assert pack.validate_pack(private.parents[2])['items'][0]['sha256'] == digest
    assert pack.file_digest(initial / 'pack.json') == initial_digest
    assert bpy.ops.file.pack_all() == {'FINISHED'}
    assert bpy.ops.wm.save_as_mainfile(filepath=str(project)) == {'FINISHED'}
    return dict(pilot=sorted(old), private=digest, previous=initial_digest, installs_seconds=timing)


def reopen(project):
    bpy.ops.wm.open_mainfile(filepath=str(project), load_ui=False)
    assert not bpy.data.libraries
    found = set()
    for material in bpy.data.materials:
        if uid := material.get('test_asset'):
            inspect(material, bpy.context.object)
            found.add(uid)
    assert found == {name + '-procedural-001' for name in ORDER}
    steel, = [mat for mat in bpy.data.materials if mat.get('previous_recipe')]
    settings = material_recipe.read_steel(steel.paint_stack)
    np.testing.assert_allclose(settings['color'], (.035, .23, .24))
    print("PASS offline reopen, pilot and five embedded procedural sources")


def run(root):
    project = root / 'Install' / 'Migration.blend'
    assert not project.exists()
    with tempfile.TemporaryDirectory() as work:
        result = migrate(root, Path(work), project)
    with tempfile.TemporaryDirectory() as config:
        subprocess.run([bpy.app.binary_path, '-b', '--factory-startup', '--offline-mode',
                        '--disable-autoexec', '-t', '2', '-noaudio', '--python-exit-code', '1',
                        '-P', __file__, '--', str(project), 'reopen'],
                       env=dict(os.environ, BLENDER_USER_CONFIG=config), timeout=180, check=True)
    result.update(order=ORDER, project=pack.file_digest(project), fresh_reopen=True)
    project.with_suffix('.json').write_text(json.dumps(result, indent=2))
    print("PASS migration, upgrade, repair, rollback, private recipe and offline reopen")


if __name__ == '__main__':
    args = sys.argv[sys.argv.index('--') + 1:]
    assert not bpy.app.online_access
    (reopen if args[-1] == 'reopen' else run)(Path(args[0]).resolve())
