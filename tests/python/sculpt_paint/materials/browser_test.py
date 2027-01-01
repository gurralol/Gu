# SPDX-License-Identifier: GPL-2.0-or-later
"""Material Paint browser metadata and UI integration, in a disposable Blender profile."""
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import zipfile

import bpy
from bl_operators import material_browser as browser, material_catalog as catalog, material_pack, material_shelf

sys.path.insert(0, str(Path(__file__).parent))
from shelf import make_pack, reference
from shelf_apply import build


class Controls:
    """Record the two shortcuts and the library's empty state without opening a window."""
    enabled = True

    def __init__(self):
        self.buttons = []

    def row(self, **kwargs):
        return self

    def prop(self, *args, **kwargs):
        pass

    def label(self, *args, **kwargs):
        pass

    def operator(self, button, **kwargs):
        result = SimpleNamespace(button=button, enabled=self.enabled, **kwargs)
        self.buttons.append(result)
        return result


def test_builtin(folder):
    ctx = bpy.context
    index = browser.catalog()
    state = ctx.window_manager.material_browser
    obj = ctx.object
    original = obj.active_material
    original.paint_stack.resolution = 64

    def buttons(draw, operator):
        layout = Controls()
        draw(layout, ctx)
        return [op for op in layout.buttons if op.button == operator]

    assert not index.entries
    shortcut, = buttons(material_shelf.draw_material_shelf, 'wm.call_panel')
    assert shortcut.text == "Material Assets" and shortcut.name == "VIEW3D_PT_material_browser"
    assert not buttons(material_shelf.draw_material_shelf, 'wm.call_asset_shelf_popover')
    before = len(bpy.data.materials), len(bpy.data.images)
    steel, = buttons(browser.draw, 'material.apply_steel')
    assert steel.enabled and steel.text == "Apply Weathered Painted Steel"
    assert bpy.ops.material.apply_steel.poll()
    state.query = "met ste"
    assert buttons(browser.draw, 'material.apply_steel')
    state.query = "cloth"
    assert not buttons(browser.draw, 'material.apply_steel')
    state.query = ""
    for view in ('LOCAL', 'INSTALLED', 'RECENT', 'FAVORITES', 'UPDATES'):
        state.view = view
        assert not buttons(browser.draw, 'material.apply_steel')
    state.view = 'ALL'
    for value in ("1001,1003", "1002", "1001,1001", "invalid"):
        original.paint_stack.tile_list = value
        assert buttons(browser.draw, 'material.apply_steel')
        assert not bpy.ops.material.apply_steel.poll()
    original.paint_stack.tile_list = ""
    assert before == (len(bpy.data.materials), len(bpy.data.images))
    assert not original.paint_stack.version
    assert bpy.ops.material.paint_stack_setup(editable=True) == {'FINISHED'}
    bpy.ops.paint.texture_paint_toggle()
    insert, = buttons(browser.draw, 'material.apply_steel')
    assert insert.enabled and insert.text == "Insert Weathered Painted Steel"
    assert bpy.ops.material.apply_steel() == {'FINISHED'}
    stack = obj.active_material.paint_stack
    assert len(stack.layers) == 7 and len(original.paint_stack.layers) == 1
    assert stack.resolution == 64 and stack.active.recipe_role == 'scratch'
    # A linked copy of the Core recipe should replace the shortcut, even after refresh.
    root = folder / 'steel'
    source = bpy.data.materials.new("Weathered Painted Steel")
    material_shelf.io.write_steel(root, 'offline-smart-001', source,
                                  dict(color=(.035, .23, .24), wear=.39, dirt=.35, scale=48., seed=7))
    material_pack.build_pack(root, uid='paint-core')
    library = material_shelf.register_library(ctx, root)
    assert not browser.show_builtin_steel(ctx, state, index)
    picker, = buttons(material_shelf.draw_material_shelf, 'wm.call_asset_shelf_popover')
    assert picker.name == "VIEW3D_AST_material_paint"
    library.enabled = False
    assert browser.show_builtin_steel(ctx, state, index)
    assert not buttons(material_shelf.draw_material_shelf, 'wm.call_asset_shelf_popover')
    print("PASS built-in steel without a library, filtered views, tile guards, insertion and native shelf handoff")


def test_search_terms(folder):
    root = folder / 'terms'
    index = catalog.Catalog(folder / 'settings')
    names = {
        'industrial-decal-002': ('decal', 'Drain Cover'),
        'nature-smart-003': ('smart', 'Rain-Darkened Slate'),
        'nature-smart-002': ('smart', 'Dusty Stone'),
        'character-brush-002': ('brush', 'Freckle Spray'),
        'character-pattern-017': ('pattern', 'Tartan'),
        'offline-mask-001': ('mask', 'Convex Wear'),
        'industrial-smart-002': ('smart', 'Edge Highlights'),
        'stylized-base-002': ('base', 'Papier-Mâché'),
        'nature-pattern-003': ('pattern', '青い海'),
    }
    common = dict(version=1, catalog='Material Paint/Library', tags=['Surface'],
                  synonyms=['Paint'], style='Studio', mapping='UV', source=dict(origin='original', license=None),
                  images=[], preview={}, bytes=1)
    items = [dict(common, id=uid, title=title, kind=kind, path=uid+'/asset.blend')
             for uid, (kind, title) in names.items()]
    index.add(root, dict(id='terms', items=items))

    def find(query, **filters):
        return [r.item['title'] for r in index.search('Local', query, filters)]

    assert find('  DuSt ') == ['Dusty Stone']
    assert find('rain') == ['Rain-Darkened Slate']
    assert find('rain dark sl') == ['Rain-Darkened Slate']
    assert find('cov dra') == ['Drain Cover']
    assert find('industrial-decal-002') == ['Drain Cover']
    assert find('freckles', Type='Brush') == ['Freckle Spray']
    assert find('plaid') == find('tartan') == ['Tartan']
    assert find('edge wear') == find('convex wear') == ['Convex Wear']
    assert not find('edge wear', Type='Smart')
    assert find('MACHE_pap') == ['Papier-Mâché']
    assert find('海') == ['青い海']
    assert find('paint SURF', Type='Brush') == ['Freckle Spray']
    assert all(item['tags'] == ['Surface'] and item['synonyms'] == ['Paint'] for item in items)
    print("PASS local prefixes, search aliases, accents, CJK, ID and isolated filters")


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

    mat = bpy.data.materials.new("Native Shelf")
    obj.data.materials.append(mat)
    ctx.view_layer.update()
    op = bpy.ops.paint.native_layer
    assert op(action='START', resolution=64) == {'FINISHED'}
    assert bpy.ops.paint.native_record(region_face=0) == {'FINISHED'}
    uid = mat.native_paint.active_uid
    assert op(action='FILL', name="Upper") == {'FINISHED'}
    assert op(action='SELECT', uid=uid) == {'FINISHED'}
    assert bpy.ops.paint.native_publish(live=True) == {'FINISHED'}
    before = snapshot()
    image = mat.native_paint.entries[uid].image
    original = image.pixels[:]
    for commit in (False, False, True):
        trial = browser.preview.Trial(ctx, selected)
        trial.begin(ctx)
        candidate = obj.active_material
        assert candidate != mat and candidate.native_paint.entries[uid].image != image
        layers = [e for e in candidate.native_paint.entries if e.kind == 'LAYER']
        assert len(layers) == 3 and layers[1].name == "Steel" and layers[2].name == "Upper"
        channels = {e.role: e.value[0] for e in candidate.native_paint.entries if e.parent_uid == layers[1].uid}
        assert channels['roughness'] == .25 and channels['metallic'] == 1
        trial.finish(ctx, commit)
        if not commit:
            assert obj.active_material == mat and snapshot() == before, (snapshot(), before)
        else:
            assert obj.active_material == candidate
        assert mat.native_paint.active_uid == uid and original == image.pixels[:]
        assert image['_gu_native_dabs']['count'] == 1
    print("PASS native browser insertion, published material isolation, repeated cancellation and apply")


def test_sources(folder):
    ctx = bpy.context
    index = browser.catalog()
    index.remember = browser.io.remember
    root = folder / 'Älvsjö Drive'
    root.mkdir()
    item, _ = make_pack(root)
    library = material_shelf.register_library(ctx, root)
    key = index.entries[str(root) + '/' + item['id']].key
    if key not in index.favorites:
        index.toggle(key)
    archive = folder / 'Étude sample.zip'
    with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED) as out:
        for path in root.rglob('*'):
            if path.is_file():
                out.write(path, path.relative_to(root))
    relocated = folder / 'älvsjö drive'
    root.rename(relocated)
    browser.refresh(ctx)
    assert len(index.search(filters={'Availability': 'Missing'})) == 2
    # Fresh session while the drive is disconnected.
    browser._catalog = index = catalog.Catalog(index.directory)
    index.remember = browser.io.remember
    browser.refresh(ctx)
    missing = index.entries[str(root) + '/' + item['id']]
    assert missing.status == 'Missing' and missing.key in index.favorites
    parent = folder / 'Local packs'
    wrong = folder / 'preview'
    try:
        browser.io.install(ctx, wrong, parent, mode='RELINK', entry=missing)
    except ValueError:
        pass
    else:
        raise AssertionError("Relink accepted a different library")
    assert Path(library.path) == root
    browser.io.install(ctx, relocated / 'pack.json', parent, mode='RELINK', entry=missing)
    assert Path(library.path) == relocated
    assert not index.search(filters={'Availability': 'Missing'})
    assert index.entries[str(relocated) + '/' + item['id']].key == missing.key
    ctx.window_manager.material_browser.location = str(parent)
    assert bpy.ops.material.browser_install(filepath=str(archive), mode='INSTALL') == {'FINISHED'}
    first = material_pack.current('shelf-test', parent)
    installed = index.entries[str(first) + '/' + item['id']]
    assert installed.installed
    (first / item['path']).write_bytes(b"damaged")
    browser.refresh(ctx)
    damaged = index.entries[installed.token]
    assert damaged.status == 'Damaged'
    assert bpy.ops.material.browser_install(filepath=str(archive), mode='REPAIR', token=damaged.token) == {'FINISHED'}
    second = material_pack.current('shelf-test', parent)
    assert first != second and installed.token not in index.entries
    assert (first / item['path']).read_bytes() == b"damaged"
    assert index.entries[str(second) + '/' + item['id']].key == missing.key
    assert len(index.search('Installed')) == 2
    for i, bad in enumerate(('../escape', '/absolute', 'PACK.JSON', 'assets/../asset.blend',
                             'assets\\x\\asset.blend', 'assets/x/asset.blend')):
        invalid = folder / f"bad{i}.zip"
        with zipfile.ZipFile(invalid, 'w') as out:
            out.writestr('pack.json', '{}')
            info = zipfile.ZipInfo(bad)
            if i == 5:
                info.external_attr = 0o120777 << 16
            out.writestr(info, "bad member")
        try:
            with browser.io.source_folder(invalid):
                raise AssertionError("Unsafe pack member accepted")
        except ValueError:
            pass
    print("PASS ZIP, removable media, Unicode path, damaged payload repair and unsafe archives")
    roots, shared = browser.io.footprint(index)
    expected = sum(f.stat().st_size for f in second.rglob('*') if f.is_file())
    assert roots[second] == expected and not shared
    queued = folder / 'Queue'
    ctx.window_manager.material_browser.location = str(queued)
    storage = bpy.ops.material.browser_storage
    for _ in range(2):
        assert bpy.ops.material.browser_enqueue(directory=str(folder), files=[dict(name=archive.name)]) == {'FINISHED'}
    assert browser.io._queue == [(archive, queued)]
    assert storage(action='CANCEL') == {'FINISHED'}
    assert not browser.io._queue and not queued.is_dir()
    browser.io.queue(archive, queued)
    assert storage(action='INSTALL') == {'FINISHED'}
    assert not browser.io._queue and material_pack.current('shelf-test', queued)
    simulated = folder / 'offline thumb'
    simulated.mkdir()
    content = b'Test image payload'
    source = simulated / 'detail.png'
    source.write_bytes(content)
    entry = catalog.Entry.create(simulated, installed.pack, dict(item, path='asset.blend'), False, 'Available')
    info = dict(sha256=material_pack.file_digest(source), bytes=len(content))
    cache = browser.io.preview_path(index, entry, info)
    assert cache != source and cache.read_bytes() == content
    other = cache.parent / "personal.blend"
    other.write_bytes(b'Not a cache')
    wrong = cache.parent / ('preview-' + '0'*64 + '.png')
    wrong.write_bytes(b'Wrong digest')
    link = cache.parent / ('preview-' + '1'*64 + '.png')
    if sys.platform != 'win32':
        link.symlink_to(source)
    assert storage(action='CLEAR') == {'FINISHED'}
    assert not cache.exists() and other.exists() and wrong.exists()
    assert source.read_bytes() == content and (sys.platform == 'win32' or link.is_symlink())
    assert material_pack.current('shelf-test', parent) == second
    print("PASS used space, queue, cancellation and ownership-safe cache cleanup")
    assert storage(action='REMOVE', token=installed.token) == {'CANCELLED'}
    assert storage(action='REMOVE', token=str(relocated) + '/' + item['id']) == {'CANCELLED'}
    token = str(second) + '/' + item['id']
    assert storage(action='REMOVE', token=token) == {'FINISHED'}
    assert material_pack.current('shelf-test', parent) is None
    assert token not in index.entries and missing.key in index.favorites
    assert second.exists() and material_pack.current('shelf-test', queued)
    assert Path(library.path) == relocated
    print("PASS remove one installed revision and retain favorites, local sources and other installations")


def main():
    with tempfile.TemporaryDirectory() as output:
        test_builtin(Path(output))
        bpy.ops.wm.read_factory_settings()
        browser._catalog = None
        test_search_terms(Path(output))
        test_views(Path(output))
        test_preview(Path(output))
        test_sources(Path(output))


if __name__ == '__main__':
    main()
