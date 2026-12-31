# SPDX-License-Identifier: GPL-2.0-or-later
"""Material Paint browser metadata and UI integration, in a disposable Blender profile."""
from pathlib import Path
import sys
import tempfile

import bpy
from bl_operators import material_browser as browser, material_catalog as catalog, material_pack, material_shelf

sys.path.insert(0, str(Path(__file__).parent))
from shelf import make_pack, reference
from shelf_apply import build


def test_views(folder):
    root = folder / 'source'
    root.mkdir()
    item, other = make_pack(root)
    report = material_pack.validate_pack(root)
    index = catalog.Catalog(folder / 'state')
    index.add(root, report)
    assert len(index.search()) == 2
    before = index.generation
    index.add(root, report)
    assert before == index.generation
    interrupted = index.incremental(root, dict(report, items=[other]), batch=1)
    assert next(interrupted) == 1
    interrupted.close()
    assert len(index.entries) == 2 and index.generation == before
    job = index.begin()
    assert job.advance(1)
    job.cancel()
    assert not job.advance() and not job.results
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


def test_preview(folder):
    root = folder / 'preview'
    items = build(root)
    ctx = bpy.context
    material_shelf.register_library(ctx, root)
    obj = ctx.object
    old = obj.active_material
    old.paint_stack.resolution = 64
    snapshot = lambda: tuple(len(group) for group in (bpy.data.materials, bpy.data.node_groups, bpy.data.images))
    baseline = snapshot()
    trial = None
    for kind in ('base', 'smart', 'base'):
        selected = browser.catalog().entries[str(root) + '/' + items[kind]['id']]
        data = dict(browser.preview.details(selected))
        assert {'Use', 'On disk', 'Package', 'Source', 'Surface', 'Inputs', 'Required bakes'} <= set(data)
        trial = browser.preview.Trial(ctx, selected)
        trial.begin(ctx)
        assert obj.active_material != old and obj.active_material.paint_stack.active
        trial.finish(ctx, False)
        assert old == obj.active_material
        assert snapshot() == baseline, (snapshot(), baseline)
    trial = browser.preview.Trial(ctx, selected)
    trial.begin(ctx)
    trial.finish(ctx, True)
    applied = obj.active_material
    assert applied != old and applied.paint_stack.active
    assert browser.catalog().recent[0] == selected.key
    selected = browser.catalog().entries[str(root) + '/' + items['mask']['id']]
    baseline = snapshot()
    trial = browser.preview.Trial(ctx, selected)
    trial.begin(ctx)
    assert obj.active_material != applied
    trial.finish(ctx, False)
    assert obj.active_material == applied and snapshot() == baseline
    assert not applied.paint_stack.active.effects
    # A linked duplicate uses an object override while previewing. Neither copy may inherit it.
    duplicate = obj.copy()
    ctx.collection.objects.link(duplicate)
    trial = browser.preview.Trial(ctx, selected)
    trial.begin(ctx)
    assert obj.material_slots[0].link == 'OBJECT' and duplicate.active_material == applied
    trial.finish(ctx, False)
    assert obj.material_slots[0].link == 'DATA' and obj.active_material == applied
    assert snapshot() == baseline
    bpy.data.objects.remove(duplicate, do_unlink=True)
    obj.data.materials.clear()
    ctx.view_layer.update()
    assert not obj.material_slots
    selected = browser.catalog().entries[str(root) + '/' + items['base']['id']]
    trial = browser.preview.Trial(ctx, selected)
    trial.begin(ctx)
    trial.finish(ctx, False)
    assert not obj.material_slots and snapshot() == baseline, (len(obj.material_slots), snapshot(), baseline,
                                                                [(im.name, im.users) for im in bpy.data.images])
    print("PASS material previews, cancel rollback, asset details, apply and isolated mask")


def main():
    with tempfile.TemporaryDirectory() as output:
        test_views(Path(output))
        test_preview(Path(output))


if __name__ == '__main__':
    main()
