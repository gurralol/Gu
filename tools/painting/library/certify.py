# SPDX-License-Identifier: GPL-2.0-or-later
"""Exercise the local ZIP in disposable factory profiles. Writes no user preferences."""
from collections import Counter
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import bpy
import numpy as np
from bl_operators import material_browser as browser, material_designer as md, material_eval as ev
from bl_operators import material_pack as pack, material_publish_graph as graphs, material_recipe as recipe
from bl_operators import material_shelf as shelf, material_shelf_io as io, material_shelf_preview as views

sys.path.insert(0, str(Path(__file__).resolve().parent))
import offline


def apply(context, library, item, root, entries):
    uid, kind = item['id'], item['kind']
    print("Activate", uid, flush=True)
    if kind == 'environment':
        area = next(a for a in context.screen.areas if a.type == 'VIEW_3D')
        with context.temp_override(area=area):
            light = io.LightPreview(context, root/item['path'], item)
            light.restore()
        return
    if uid == 'offline-decal-001':
        # The last brush by ID is not a Draw brush.
        apply(context, library, entries['offline-brush-001'], root, entries)
    needs_layer = kind in {'generator', 'mask', 'filter'}
    if needs_layer:
        recipe.apply_base(context, resolution=96)
    group = shelf._GROUPS[item['type']]
    identifier = f"{item['path']}/{group}/{item['title']}"
    result = bpy.ops.material.paint_asset(
        action='INSERT' if needs_layer else 'REPLACE', asset_library_type='CUSTOM',
        asset_library_identifier=library.name, relative_asset_identifier=identifier)
    assert result == {'FINISHED'}, (uid, result)
    if kind in {'base', 'smart', 'generator', 'mask', 'pattern', 'filter', 'procedural'}:
        mat = context.object.active_material
        rgb, alpha = ev.evaluate(mat.paint_stack, 'color', obj=context.object)
        assert np.isfinite(rgb).all() and np.isfinite(alpha).all(), uid
        if kind == 'procedural':
            assert np.ptp(rgb, axis=(0, 1)).max() > .001, uid
            mat.use_fake_user = True
            mat['certified_graph'] = uid
            tree = mat.paint_stack.active['graph_source']
            assert not tree.library and not tree.asset_data and len(tree.presets) == 1
            assert set(md.outputs(tree)) == {'color', 'metallic', 'roughness', 'height', 'normal', 'ao'}
            assert len(graphs.check_controls(tree)) == 8
            return tree


def install(archive, work, project):
    context = bpy.context
    prior = {lib.name: lib.path for lib in context.preferences.filepaths.asset_libraries}
    state = context.window_manager.material_browser
    state.location = str(work)
    assert bpy.ops.material.browser_install(filepath=str(archive)) == {'FINISHED'}
    root = pack.current('paint-core', work)
    report = pack.validate_pack(root, app_version=bpy.app.version)
    offline.check(report, offline.ledger())
    assert report['version'] == 2
    entries = {item['id']: item for item in report['items']}
    library = next(lib for lib in context.preferences.filepaths.asset_libraries if Path(lib.path) == root)
    index = browser.catalog()
    local = [e for e in index.search('Installed') if e.root == root]
    assert {e.item['id'] for e in local} == entries.keys()
    paths = {i['catalog'] for i in entries.values()}
    assert len(paths) == 12 and all(path.startswith("Material Paint/") for path in paths)
    context.object.active_material.paint_stack.resolution = 96
    bpy.ops.paint.texture_paint_toggle()
    tiles = []
    for item in entries.values():
        tree = apply(context, library, item, root, entries)
        if tree:
            tiles.append(graphs.render(graphs.evaluate(tree, 384)))
    assert len(tiles) == 6
    strip = np.vstack((np.hstack(tiles[3:]), np.hstack(tiles[:3])))
    (project.parent/'Tiles.png').write_bytes(views.encode_png(strip))
    bpy.ops.object.mode_set(mode='OBJECT')
    assert bpy.ops.wm.save_as_mainfile(filepath=str(project)) == {'FINISHED'}
    # A pending action must not remove a new revision that arrived since the browser opened.
    try:
        pack.remove(report['id'], work, expected=work/'gone')
    except ValueError:
        pass
    else:
        raise AssertionError("A stale pack removal was accepted")
    assert pack.current(report['id'], work) == root
    token = local[0].token
    assert bpy.ops.material.browser_storage(action='REMOVE', token=token) == {'FINISHED'}
    assert bpy.ops.material.browser_storage(action='REMOVE', token=token) == {'CANCELLED'}
    assert pack.current(report['id'], work) is None and (root/'pack.json').exists()
    assert {lib.name: lib.path for lib in context.preferences.filepaths.asset_libraries} == prior
    assert not any(e.root == root for e in index.entries.values())
    stats = dict(counts=report['counts'], origins=Counter(i['source']['origin'] for i in entries.values()),
                 archive_bytes=archive.stat().st_size, installed_bytes=sum(
                     p.stat().st_size for p in root.rglob('*') if p.is_file()),
                 native_bytes=sum(i['bytes'] for i in entries.values()), catalogs=sorted(paths),
                 index=pack.file_digest(root/'pack.json'), activations=sorted(entries))
    (project.parent/'report.json').write_text(json.dumps(stats, indent=2), encoding='utf-8')
    print("PASS install, catalogs, 120 native actions, stale removal, uninstall and retained revisions")


def reopen(project):
    bpy.ops.wm.open_mainfile(filepath=str(project), load_ui=False)
    found = set()
    for material in bpy.data.materials:
        if uid := material.get('certified_graph'):
            tree = material.paint_stack.active['graph_source']
            assert not tree.library
            original = graphs.evaluate(tree, 128)
            preset = json.loads(tree.presets[0].values_json)
            changed = graphs.evaluate(tree, 128, overrides=preset)
            assert any(np.max(np.abs(original[key]-changed[key])) > .001 for key in original), uid
            found.add(uid)
    assert found == {row['id'] for row in offline.ledger() if row['kind'] == 'procedural'}
    print("PASS all six embedded sources and presets after removal in another offline process")


def run(archive, evidence):
    evidence.mkdir()
    with tempfile.TemporaryDirectory() as temp:
        project = Path(temp)/'Offline.blend'
        def factory(name, *paths):
            subprocess.run([bpy.app.binary_path, '-b', '--factory-startup', '--offline-mode',
                            '--disable-autoexec', '-t', '4', '-noaudio', '--python-exit-code', '1',
                            '-P', __file__, '--', name, *map(str, paths)],
                           env=dict(os.environ, BLENDER_USER_CONFIG=str(project.parent/name)),
                           timeout=600, check=True)
        with tempfile.TemporaryDirectory() as folder:
            factory('install', archive, Path(folder), project)
        factory('reopen', project)
        for name in ('Tiles.png', 'report.json'):
            (evidence/name).write_bytes((project.parent/name).read_bytes())
        print('PASS offline core', evidence)


if __name__ == '__main__':
    args = sys.argv[sys.argv.index('--')+1:]
    if args[0] in ('install', 'reopen'):
        assert not bpy.app.online_access
        {'install': install, 'reopen': reopen}[args[0]](*map(Path, args[1:]))
    else:
        run(*[Path(name).resolve() for name in args])
