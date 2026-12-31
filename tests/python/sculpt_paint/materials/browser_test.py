# SPDX-License-Identifier: GPL-2.0-or-later
"""Material Paint browser metadata and UI integration, in a disposable Blender profile."""
from pathlib import Path
import sys
import tempfile

import bpy
from bl_operators import material_browser as browser, material_catalog as catalog, material_pack, material_shelf

sys.path.insert(0, str(Path(__file__).parent))
from shelf import make_pack, reference


def test_views(folder):
    root = folder / 'source'
    root.mkdir()
    item, other = make_pack(root)
    report = material_pack.validate_pack(root)
    index = catalog.Catalog(folder / 'state')
    index.add(root, report)
    assert len(index.search()) == 2
    assert len(index.search('Local')) == 2
    assert not index.search('Installed')
    selected, = index.search(query="  draw STEEL ")
    assert selected.item == item
    for i, label in enumerate(catalog.FILTERS):
        assert selected in index.search(filters={label: selected.facets[i]})
        assert not index.search(filters={label: 'Impossible'})
    index.toggle(selected.key)
    index.used(selected.key)
    index.used(selected.pack+':'+other['id'])
    index = catalog.Catalog(folder / 'state')
    revised = dict(item, version=2, title="Fine metal lines")
    index.add(root, dict(report, items=[revised, other]))
    favorite, = index.search('Favorites')
    assert favorite.item['title'] == revised['title']
    assert [r.item['id'] for r in index.search('Recent')] == [other['id'], item['id']]
    index.add(folder / ('.material-pack-' + report['id']) / 'rev-test', report)
    assert len(index.search('Installed')) == 2
    assert index.search('Updates') == [favorite]
    browser._catalog = catalog.Catalog(folder / 'ui')
    lib = material_shelf.register_library(bpy.context, root)
    state = bpy.context.window_manager.material_browser
    state.query = "Steel"
    row, = browser.matches(state)
    assert bpy.ops.material.browser_action(action='FAVORITE', token=row.token) == {'FINISHED'}
    state.view = 'FAVORITES'
    state.filter_type = '=Brush'
    assert browser.matches(state) == [row]
    assert bpy.ops.material.browser_action(action='CLEAR') == {'FINISHED'}
    assert not state.query and state.filter_type == 'ANY'
    bpy.ops.paint.texture_paint_toggle()
    assert bpy.ops.material.paint_asset(**reference(lib, item)) == {'FINISHED'}
    state.view = 'RECENT'
    assert browser.matches(state) == [row]
    bpy.ops.paint.texture_paint_toggle()
    print("PASS six browser views, eight metadata filters, favorites and shelf history")


def main():
    with tempfile.TemporaryDirectory() as output:
        test_views(Path(output))


if __name__ == '__main__':
    main()
