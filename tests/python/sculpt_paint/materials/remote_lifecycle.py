# SPDX-License-Identifier: GPL-2.0-or-later
"""A local upgrade and revocation must never take away an artist's existing materials."""
from pathlib import Path
import tempfile
import sys

import bpy
from bl_operators import material_remote, material_browser, material_remote_ui as ui
from bl_operators import material_shelf, material_pack

sys.path.insert(0, str(Path(__file__).parent))
from remote_fixture import catalog, make, loopback, isolated, allow_only_loopback


def exercise(folder):
    assert bpy.app.online_access
    allow_only_loopback()
    first, files = make(folder)
    second, update = make(folder, version=2)
    files.update(catalog(1, first))
    parent = folder/'library'
    project = folder/'Original.blend'
    ctx = bpy.context
    state = ctx.window_manager.material_browser
    action = bpy.ops.material.hosted_library

    def install(entry):
        return action(action='INSTALL', uid=entry['id'], token=entry['archive']['sha256'])

    def library():
        return material_pack.current(first['id'], parent)

    with loopback(files) as (address, requests):
        state.location = str(parent)
        state.hosted_url = address
        assert action(action='REFRESH') == {'FINISHED'}
        assert install(first) == {'FINISHED'}
        old = library()
        index = material_browser.catalog()
        entry, = index.entries.values()
        assert old == entry.root and entry.installed and entry.item['version'] == 1
        material_shelf.apply_material(ctx, old/entry.item['path'], entry.item, insert=False, resolution=64)
        layer = ctx.object.active_material.paint_stack.active
        assert layer.roughness == .25
        layer.roughness = .125
        assert bpy.ops.wm.save_as_mainfile(filepath=str(project)) == {'FINISHED'}
        files.update(update)
        files.update(catalog(2, second))
        assert action(action='REFRESH') == {'FINISHED'}
        assert install(first) == {'CANCELLED'}
        assert library() == old
        assert install(second) == {'FINISHED'}
        updated = library()
        entry, = index.entries.values()
        assert updated != old and updated == entry.root and entry.item['version'] == 2
        assert layer.roughness == .125 and old.is_dir()
        files.update(catalog(3))
        assert install(second) == {'CANCELLED'}
        assert not list(material_remote.search(ui.cached(state, index)[0]))
        assert requests[-2:] == ['_asset-library-meta.json', 'gu.json']
        assert requests.count('copper-256.zip') == 2 and library() == updated
        material_shelf.apply_material(ctx, updated/entry.item['path'], entry.item, insert=False, resolution=64)
        assert ctx.object.active_material.paint_stack.active.roughness == .5
    assert bpy.ops.wm.open_mainfile(filepath=str(project), load_ui=False) == {'FINISHED'}
    assert bpy.context.object.active_material.paint_stack.active.roughness == .125
    print("PASS loopback upgrade, obsolete selection, revocation and saved local material")


if __name__ == '__main__':
    if len(sys.argv) > 2 and sys.argv[-2] == 'fixture':
        exercise(Path(sys.argv[-1]))
    else:
        with tempfile.TemporaryDirectory() as temp:
            isolated(Path(__file__).resolve(), Path(temp), online=True)
