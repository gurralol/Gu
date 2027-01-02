# SPDX-License-Identifier: GPL-2.0-or-later
"""Local Material Paint packs. Manifest validation is also usable outside Blender.

The pilot format places all images, tips and graphs inside one standalone blend
per item. No loose resources, relative library links, plugins or install scripts.
"""
from contextlib import contextmanager
import hashlib
import json
import math
from pathlib import Path
import re
import uuid

SCHEMA = 1
KINDS = {'base', 'procedural', 'smart', 'mask', 'generator', 'brush',
         'stamp', 'grunge', 'decal', 'filter', 'pattern', 'environment', 'template'}
ID_TYPES = {'MATERIAL', 'BRUSH', 'NODETREE', 'IMAGE', 'WORLD'}
CATALOG = "blender_assets.cats.txt"
MAX_ITEMS = 10000
MAX_FILES = MAX_ITEMS * 4 + 2
VIEWS = ('detail', 'example')
MAX_BYTES = 4 * 1024**3
MAX_METADATA = 8 * 1024 * 1024


def _check(test, reason):
    if not test:
        raise ValueError(reason)


def _identifier(value):
    _check(isinstance(value, str) and re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,95}', value) and
           not re.fullmatch(r'con|prn|aux|nul|com\d|lpt\d', value), f"Invalid ID {value!r}")
    return value


def _text(value):
    return isinstance(value, str) and value.isprintable() and value.strip() == value and 0 < len(value) <= 1024


def _keys(data, fields):
    _check(isinstance(data, dict) and set(data) == set(fields.split()), f"Expected fields {fields}")


def _strings(items):
    return isinstance(items, list) and all(_text(v) for v in items) and len(items) == len(set(items))


def _positive(value):
    return type(value) is int and value > 0


def _digest(value):
    return isinstance(value, str) and re.fullmatch('[a-f0-9]{64}', value)


def _header(data):
    _check(type(data['schema']) is int and data['schema'] == SCHEMA, "Unsupported schema")
    _identifier(data['id'])
    _check(_positive(data['version']), "Invalid version")


def _refs(refs):
    _check(isinstance(refs, list), "Expected dependency list")
    seen = set()
    for ref in refs:
        _keys(ref, "id version sha256")
        uid = _identifier(ref['id'])
        _check(uid not in seen and _positive(ref['version']) and _digest(ref['sha256']),
               f"Invalid dependency {uid}")
        seen.add(uid)


def _finite(value):
    try:
        return type(value) in (float, int) and math.isfinite(value)
    except OverflowError:
        return False


def _range(value):
    _keys(value, "min default max unit")
    bounds = [value[key] for key in ('min', 'default', 'max')]
    return _text(value['unit']) and all(_finite(n) for n in bounds) and bounds == sorted(bounds)


def validate_item(item, app_version=None):
    """Validate metadata independently of the payload and its dependency closure."""
    _keys(item, "schema id version kind title catalog catalog_id tags synonyms style dimensions_m tiling "
          "minimum features type inputs outputs required_maps optional_maps mapping path bytes sha256 "
          "dependencies source review preview images")
    _header(item)
    uid = item['id']
    _check(_text(item['kind']) and item['kind'] in KINDS and _text(item['type']) and
           item['type'] in ID_TYPES and _text(item['title']), f"{uid}: invalid type or title")
    _check(item['path'] == f"assets/{uid}/asset.blend" and _positive(item['bytes']) and _digest(item['sha256']),
           f"{uid}: invalid payload")
    _check(_text(item['catalog']) and ':' not in item['catalog'] and '\\' not in item['catalog'] and
           all(_text(p) and p not in {'.', '..'} for p in item['catalog'].split('/')), f"{uid}: invalid catalog")
    _check(_text(item['catalog_id']) and str(uuid.UUID(item['catalog_id'])) == item['catalog_id'] and
           uuid.UUID(item['catalog_id']).int, f"{uid}: invalid catalog ID")
    for field in ('tags', 'synonyms', 'features', 'outputs', 'required_maps', 'optional_maps'):
        _check(_strings(item[field]), f"{uid}: invalid {field}")
    _check(set(item['required_maps']).isdisjoint(item['optional_maps']), f"{uid}: ambiguous map roles")
    _check(_text(item['style']) and _text(item['mapping']) and item['tiling'] in ('NONE', 'X', 'Y', 'XY'),
           f"{uid}: invalid surface metadata")
    size = item['dimensions_m']
    _check(size is None or (isinstance(size, list) and len(size) == 2 and
           all(_finite(v) and v > 0 for v in size)), f"{uid}: invalid dimensions")
    version = item['minimum']
    _check(isinstance(version, list) and len(version) == 3 and all(type(n) is int and n >= 0 for n in version),
           f"{uid}: invalid application version")
    _check(app_version is None or tuple(version) <= tuple(app_version), f"{uid}: requires a newer application")
    _check(isinstance(item['inputs'], dict), f"{uid}: expected input dictionary")
    for key, value in item['inputs'].items():
        _check(_identifier(key) and _range(value), f"{uid}: invalid parameter {key}")
    _refs(item['dependencies'])
    source = item['source']
    _keys(source, "origin author record acquired license credit permissions evidence")
    _check(source['origin'] in ('original', 'existing', 'third_party', 'community') and
           _strings(source['permissions']), f"{uid}: invalid provenance")
    for key in ('author', 'record', 'acquired', 'license', 'credit', 'evidence'):
        _check(source[key] is None or _text(source[key]), f"{uid}: invalid {key}")
    review = item['review']
    _keys(review, "status reviewer evidence validator")
    _check(review['status'] == 'local' and review['validator'] == SCHEMA and
           all(review[k] is None or _text(review[k]) for k in ('reviewer', 'evidence')),
           f"{uid}: pilot packs are local only")
    preview = item['preview']
    _check(isinstance(preview, dict), f"{uid}: expected preview dictionary")
    _keys({k: v for k, v in preview.items() if k not in VIEWS}, "camera rig settings seed sha256")
    for key in VIEWS:
        if key in preview:
            _keys(preview[key], "sha256 bytes")
            _check(_digest(preview[key]['sha256']) and _positive(preview[key]['bytes']) and
                   preview[key]['bytes'] <= MAX_METADATA, f"{uid}: invalid {key} image")
    _check(all(preview[k] is None or _text(preview[k]) for k in ('camera', 'rig', 'settings')) and
           type(preview['seed']) is int and (preview['sha256'] is None or _digest(preview['sha256'])),
           f"{uid}: invalid preview")
    _check(isinstance(item['images'], list), f"{uid}: invalid images")
    sizes = {}
    for image in item['images']:
        _keys(image, "name role size tile color_space normal alpha sha256")
        _check(all(_text(image[k]) for k in ('name', 'role', 'color_space')) and
               image['normal'] in ('NONE', 'OPENGL', 'DIRECTX') and
               image['alpha'] in ('STRAIGHT', 'PREMUL', 'CHANNEL_PACKED', 'NONE') and
               _digest(image['sha256']), f"{uid}: invalid image encoding")
        size = image['size']
        _check(isinstance(size, list) and len(size) == 2 and all(_positive(n) for n in size)
               and type(image['tile']) is int and 1001 <= image['tile'] <= 2000 and
               sizes.setdefault(image['name'], size) == size, f"{uid}: invalid map dimensions")
    return item


def validate_items(items, app_version=None):
    _check(isinstance(items, list) and 0 < len(items) <= MAX_ITEMS, "Invalid item count")
    lookup = {}
    for item in items:
        uid = validate_item(item, app_version)['id']
        _check(uid not in lookup, f"Duplicate ID {uid}")
        lookup[uid] = item
    # TopologicalSorter is iterative, including for large cycles.
    from graphlib import TopologicalSorter, CycleError
    graph = TopologicalSorter()
    for uid, item in lookup.items():
        for ref in item['dependencies']:
            dep = ref['id']
            _check(dep in lookup, f"{uid}: missing dependency {dep}")
            _check(all(lookup[dep][k] == v for k, v in ref.items()), f"{uid}: incompatible dependency {dep}")
            graph.add(uid, dep)
    try:
        graph.prepare()
    except CycleError as exc:
        raise ValueError("Dependency cycle") from exc


def _object(pairs):
    data = dict(pairs)
    _check(len(data) == len(pairs), "Duplicate JSON key")
    return data


def _load(path):
    with path.open('rb') as file:
        data = file.read(MAX_METADATA + 1)
    _check(len(data) <= MAX_METADATA, "Manifest exceeds metadata limit")
    try:
        return json.loads(data.decode('utf-8'), object_pairs_hook=_object)
    except RecursionError as exc:
        raise ValueError("Manifest nesting exceeds the parser limit") from exc


def file_digest(path):
    with Path(path).open('rb') as file:
        return hashlib.file_digest(file, 'sha256').hexdigest()


def validate_index(index):
    _keys(index, "schema id version items catalog_sha256")
    _header(index)
    _check(_digest(index['catalog_sha256']), "Invalid catalog checksum")
    _check(isinstance(index['items'], list) and 0 < len(index['items']) <= MAX_ITEMS, "Invalid index size")
    for entry in index['items']:
        _keys(entry, "id version sha256 manifest_sha256 bytes")
        _check(_digest(entry['manifest_sha256']) and _positive(entry['bytes']), "Invalid manifest record")
    _refs([{k: e[k] for k in ('id', 'version', 'sha256')} for e in index['items']])


def _write_json(path, data, *, exclusive=False):
    text = json.dumps(data, sort_keys=True, indent=2, allow_nan=False, ensure_ascii=False) + '\n'
    _check(len(text.encode()) <= MAX_METADATA, "Manifest exceeds metadata limit")
    with path.open('x' if exclusive else 'w', encoding='utf-8', newline='\n') as file:
        file.write(text)


def _export(path, block, uid, kind, catalog_id, tags):
    """Write under the original ID name. Restore even unsaved metadata on failure."""
    import bpy
    marked = bool(block.asset_data)
    fake_user = block.use_fake_user
    if not marked:
        block.asset_mark()
    meta = block.asset_data
    _check(meta is not None, "Blender cannot mark this data type")
    old_catalog = meta.catalog_id
    attrs = {'material_paint_kind': kind, 'material_paint_uid': uid}
    backup = {key: meta[key] for key in attrs if key in meta}
    extra = []
    try:
        meta.catalog_id = catalog_id
        for key, value in attrs.items():
            meta[key] = value
        for tag in tags:
            if not meta.tags.get(tag):
                extra.append(meta.tags.new(tag))
        bpy.data.libraries.write(str(path), {block}, fake_user=True, compress=True)
    finally:
        if marked:
            for tag in reversed(extra):
                meta.tags.remove(tag)
            meta.catalog_id = old_catalog
            for key in attrs:
                if key in backup:
                    meta[key] = backup[key]
                elif key in meta:
                    del meta[key]
        else:
            block.asset_clear()
        block.use_fake_user = fake_user


def write_asset(root, uid, kind, datablock, catalog, *, tags=(), version=1, detail=None, example=None, **metadata):
    """Export a local ID into a new standalone directory in a private working pack."""
    import bpy
    import tempfile
    _identifier(uid)
    _check(datablock.id_type in ID_TYPES and not datablock.library, "Select a supported local ID")
    meta = datablock.asset_data
    catalog_id = meta.catalog_id if meta and uuid.UUID(meta.catalog_id).int else str(
        uuid.uuid5(uuid.NAMESPACE_URL, 'blendphys/materials/' + catalog))
    tags = sorted(set(tags).union(tag.name for tag in meta.tags) if meta else set(tags))
    path = Path(root) / 'assets'
    dest = path / uid
    _check(not dest.exists(), f"Duplicate ID {uid}")
    defaults = dict(synonyms=[], style='Unspecified', dimensions_m=None, tiling='NONE',
                    minimum=list(bpy.app.version), features=[], inputs={}, outputs=[],
                    required_maps=[], optional_maps=[], mapping='UV', dependencies=[],
                    source=dict(origin='existing', author=meta.author if meta and meta.author else None,
                                record=None, acquired=None, license=None, credit=None,
                                permissions=[], evidence=None),
                    preview=dict(camera=None, rig=None, settings=None, seed=0, sha256=None))
    _check(metadata.keys() <= defaults.keys(), f"Unsupported metadata {metadata.keys() - defaults.keys()}")
    defaults.update(metadata)
    supplemental = {k: v for k, v in zip(VIEWS, (detail, example)) if v is not None}
    defaults['preview'] = dict(defaults['preview'])
    for key, pixels in supplemental.items():
        _check(_preview_header(pixels), "Provide 1024 px RGB PNG previews")
        defaults['preview'][key] = dict(sha256=hashlib.sha256(pixels).hexdigest(), bytes=len(pixels))
    item = dict(schema=SCHEMA, id=uid, kind=kind, version=version, type=datablock.id_type,
                title=datablock.name, catalog=catalog, catalog_id=catalog_id, tags=tags,
                path=f"assets/{uid}/asset.blend", images=[],
                review=dict(status='local', reviewer=None, evidence=None, validator=SCHEMA), **defaults)
    resources = dependencies(datablock)
    item['images'] = resources['images']
    if kind == 'smart':
        _check(not resources['bindings'], "Remove mesh bindings before publishing a reusable recipe")
    validate_item(dict(item, bytes=1, sha256='0'*64))
    path.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path) as staging:
        folder = Path(staging) / uid
        folder.mkdir()
        payload = folder / 'asset.blend'
        _export(payload, datablock, uid, kind, catalog_id, tags)
        item.update(bytes=payload.stat().st_size, sha256=file_digest(payload))
        for key, pixels in supplemental.items():
            (folder / (key + '.png')).write_bytes(pixels)
        _write_json(folder / 'manifest.json', validate_item(item))
        folder.rename(dest)
    return item


def _portable_path(path):
    if path:
        # Blender's // is blend-relative. Windows drive, UNC and escaping paths
        # are not valid fallback locations for a self-contained library.
        name = path.removeprefix('//')
        _check(':' not in name and '\\' not in name and not name.startswith(('/', '~')) and
               '..' not in name.split('/'), "Remove absolute or escaping author paths")


def _paint_images(stack):
    """Images of the paint layers, with the channel or mesh map they belong to."""
    entries = {entry.uid: entry for entry in stack.entries}
    for entry in stack.entries:
        if not entry.image:
            continue
        parent = entries.get(entry.parent_uid)
        role = 'mask' if entry.kind == 'MASK' else (entry.role or (parent.role if parent else '') or 'paint').lower()
        yield entry.image, ('mesh:' if parent and parent.role == 'GRAPH_MAPS' else '') + role


def dependencies(datablock):
    """Walk actual ID users, including hidden pointer properties and embedded trees."""
    import bpy
    from collections import defaultdict
    refs = defaultdict(list)
    for dependency, users in bpy.data.user_map().items():
        for user in users:
            refs[user].append(dependency)
    todo, visited = [datablock], set()
    roles = defaultdict(set)
    bindings = set()
    while todo:
        block = todo.pop()
        if block in visited:
            continue
        visited.add(block)
        _check(not (block.library or block.override_library or block.is_missing),
               f"Make linked or missing dependency local: {block.name}")
        _check(block.id_type in ID_TYPES | {'TEXTURE', 'FONT', 'PAINTCURVE', 'PALETTE'},
               f"Remove nonportable {block.id_type} reference: {block.name}")
        animation = getattr(block, 'animation_data', None)
        _check(not animation or not animation.drivers, f"Remove drivers from {block.name}")
        _portable_path(getattr(block, 'filepath', ''))
        if isinstance(block, bpy.types.Material):
            for image, role in _paint_images(block.native_paint):
                if image:
                    roles[image].add(role)
                    todo.append(image)
                    if role.startswith('mesh:'):
                        bindings.add(role)
        if isinstance(block, bpy.types.Brush):
            _portable_path(getattr(block, 'icon_filepath', ''))
            for image_type, tex in [('tip', block.texture), ('tip_mask', block.mask_texture)]:
                if tex and tex.type == 'IMAGE' and tex.image:
                    roles[tex.image].add(image_type)
        if isinstance(block, bpy.types.VectorFont):
            _check(block.packed_file or block.filepath == '<builtin>', f"Pack font {block.name}")
        if isinstance(block, bpy.types.NodeTree):
            for node in block.nodes:
                _check(node.type not in {'SCRIPT', 'UNDEFINED'}, f"Remove unsupported node: {node.name}")
                _check(not getattr(node, 'filepath', ''), f"Embed external resource: {node.name}")
                if node.type in {'UVMAP', 'ATTRIBUTE'}:
                    name = getattr(node, 'uv_map', '') or getattr(node, 'attribute_name', '')
                    if name:
                        bindings.add(node.type + ':' + name)
        tree = getattr(block, 'node_tree', None)
        if tree:
            todo.append(tree)
        todo.extend(refs[block])

    images = []
    for image in sorted((b for b in visited if isinstance(b, bpy.types.Image)), key=lambda b: b.name):
        _check(image.packed_files and not image.is_dirty, f"Pack image first: {image.name}")
        packed = {entry.tile_number: entry for entry in image.packed_files}
        _check(len(packed) == len(image.packed_files) == len(image.tiles), f"Missing packed tiles: {image.name}")
        for tile in image.tiles:
            _check(tile.number in packed, f"Missing tile {tile.number} in {image.name}")
            file = packed[tile.number]
            _portable_path(file.filepath)
            images.append(dict(name=image.name, role='|'.join(sorted(roles[image])) or 'image',
                               tile=tile.number, size=list(tile.size), color_space=image.colorspace_settings.name,
                               normal='NONE', alpha=image.alpha_mode,
                               sha256=hashlib.sha256(file.packed_file.data).hexdigest()))
    return {'images': images, 'bindings': sorted(bindings)}


def _catalog(items):
    paths = {}
    for item in items:
        cid, path = item['catalog_id'], item['catalog']
        _check(paths.setdefault(cid, path) == path, f"Conflicting catalog UUID {cid}")
    _check(len(set(paths.values())) == len(paths), "Conflicting catalog paths")
    entries = [f"{key}:{path}:{path.split('/')[-1]}\n" for key, path in sorted(paths.items())]
    return ("VERSION 1\n" + ''.join(entries)).encode('utf-8')


def _preview_header(data):
    return data.startswith(b'\x89PNG\r\n\x1a\n\0\0\0\rIHDR\0\0\x04\0\0\0\x04\0\x08\x02')


def _record(root, item):
    payload = root / item['path']
    manifest = payload.with_name('manifest.json')
    _check(not payload.is_symlink() and payload.is_file(), f"Missing or invalid asset {payload.name}")
    _check(payload.stat().st_size == item['bytes'] and file_digest(payload) == item['sha256'],
           f"Payload changed for {item['id']}")
    for key in VIEWS:
        path = payload.with_name(key + '.png')
        expected = item['preview'].get(key)
        if expected is None:
            _check(not path.exists(), f"Undeclared {key} in {item['id']}")
            continue
        _check(path.is_file() and not path.is_symlink() and path.stat().st_size == expected['bytes'] and
               file_digest(path) == expected['sha256'], f"Missing or changed {key} in {item['id']}")
        with path.open('rb') as image:
            _check(_preview_header(image.read(32)), f"Invalid {key} in {item['id']}")
    return dict(id=item['id'], version=item['version'], bytes=item['bytes'], sha256=item['sha256'],
                manifest_sha256=file_digest(manifest))


def _read_items(root, ids, app_version):
    items = []
    for uid in ids:
        path = root / 'assets' / _identifier(uid)
        _check(not path.is_symlink() and path.is_dir(), f"Invalid asset folder {uid}")
        manifest = path / 'manifest.json'
        _check(not manifest.is_symlink() and manifest.is_file(), f"Missing manifest for {uid}")
        item = validate_item(_load(manifest), app_version)
        _check(item['id'] == uid, f"Unexpected ID in {uid}")
        items.append(item)
    validate_items(items, app_version)
    return items


def _report(index, items):
    from collections import Counter
    return dict(index, items=items, counts=dict(Counter(a['kind'] for a in items)),
                payload_bytes=sum(a['bytes'] for a in items))


def build_pack(root, uid='pilot', version=1):
    """Finalize a new staging folder of write_asset results. Never replace a live library."""
    root = Path(root)
    _inventory(root)
    _check(not (root / 'pack.json').exists() and not (root / CATALOG).exists(), "Use a fresh build directory")
    ids = sorted(p.name for p in (root / 'assets').iterdir())
    items = _read_items(root, ids, None)
    catalog = _catalog(items)
    index = dict(schema=SCHEMA, id=uid, version=version, catalog_sha256=hashlib.sha256(catalog).hexdigest(),
                 items=[_record(root, item) for item in items])
    validate_index(index)
    with (root / CATALOG).open('xb') as file:
        file.write(catalog)
    _write_json(root / 'pack.json', index, exclusive=True)
    return _report(index, items)


def validate_pack(root, *, app_version=None, inspect=False):
    """Verify version, dependency closure, inventory and hashes without opening Blender data."""
    root = Path(root)
    files = _inventory(root)
    index = _load(root / 'pack.json')
    validate_index(index)
    ids = [entry['id'] for entry in index['items']]
    _check(ids == sorted(ids), "Unsorted pack")
    items = _read_items(root, ids, app_version)
    views = sum(k in i['preview'] for i in items for k in VIEWS)
    _check(len(files) == 2 * len(ids) + 2 + views, "Unexpected files or missing pack contents")
    _check(index['items'] == [_record(root, item) for item in items], "Pack item or manifest changed")
    catalog = _catalog(items)
    _check(len(catalog) == (root / CATALOG).stat().st_size and (root / CATALOG).read_bytes() == catalog and
           index['catalog_sha256'] == hashlib.sha256(catalog).hexdigest(), "Catalog changed")
    if inspect:
        _isolated_inspection(root)
    return _report(index, items)


def _inventory(root):
    """Allow only the two-level embedded layout. No traversal of linked directories."""
    import os
    import stat
    import unicodedata
    root = Path(root)
    total = 0
    files = []
    directories = [root]
    nodes = set()
    while directories:
        directory = directories.pop()
        _check(stat.S_ISDIR(directory.lstat().st_mode) and not getattr(os.path, "isjunction", lambda path: False)(directory),
               f"Expected unlinked folder {directory.name}")
        count = 0
        for path in directory.iterdir():
            count += 1
            rel = path.relative_to(root)
            key = unicodedata.normalize("NFC", rel.as_posix()).casefold()
            _check(key not in nodes, f"Ambiguous duplicate path {rel}")
            nodes.add(key)
            _check(len(nodes) <= MAX_FILES + MAX_ITEMS + 1, "Too many entries")
            info = path.lstat()
            if stat.S_ISDIR(info.st_mode):
                _check(rel.parts == ('assets',) or
                       (len(rel.parts) == 2 and rel.parts[0] == 'assets' and _identifier(path.name)),
                       f"Unexpected directory {rel}")
                directories.append(path)
                continue
            _check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, f"Invalid file or link {rel}")
            _check(rel.parts in {('pack.json',), (CATALOG,)} or
                   (len(rel.parts) == 3 and rel.parts[0] == 'assets' and
                    rel.name in {'asset.blend', 'manifest.json', 'detail.png', 'example.png'}),
                   f"Unexpected file {rel}")
            total += info.st_size
            _check(len(files) < MAX_FILES and total <= MAX_BYTES, "Pack exceeds file or byte limit")
            if rel.name != 'asset.blend':
                _check(info.st_size <= MAX_METADATA, "Manifest exceeds metadata limit")
            files.append(rel)
        _check(count, f"Empty directory {directory.name}")
    return files


def _inspect_blends(root):
    """Used only in a clean background Blender. No scene opening, linking or evaluation."""
    import bpy
    groups = dict(MATERIAL='materials', BRUSH='brushes', NODETREE='node_groups',
                  IMAGE='images', WORLD='worlds')
    allowed = {*groups.values(), 'textures', 'fonts', 'paint_curves', 'palettes'}
    report = validate_pack(root, app_version=bpy.app.version)
    for item in report['items']:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        path = root / item['path']
        with bpy.data.libraries.load(str(path)) as (src, dst):
            for name in dir(src):
                ids = getattr(src, name)
                if isinstance(ids, list) and ids:
                    _check(name in allowed, f"Unsupported {name} in {item['id']}")
                    setattr(dst, name, ids)
        blocks = [id_block for name in allowed for id_block in getattr(dst, name)]
        _check(all(blocks), f"Unreadable ID in {item['id']}")
        marked = [block for block in blocks if block.asset_data]
        _check(len(marked) == 1, f"Expected one marked asset in {item['id']}")
        block = marked[0]
        meta = block.asset_data
        _check(block.name == item['title'] and block.id_type == item['type'] and
               meta.catalog_id == item['catalog_id'] and sorted(t.name for t in meta.tags) == item['tags'] and
               meta.get('material_paint_uid') == item['id'] and meta.get('material_paint_kind') == item['kind'],
               f"Unexpected contents for {item['id']}")
        for resource in blocks:
            content = dependencies(resource)
            if resource == block:
                _check(content['images'] == item['images'], f"Image inventory changed for {item['id']}")
                _check(item['kind'] != 'smart' or not content['bindings'], "Unexpected mesh bindings")


def _isolated_inspection(root):
    import bpy
    import os
    import subprocess
    import tempfile
    with tempfile.TemporaryDirectory() as config:
        command = [bpy.app.binary_path, '-b', '--factory-startup', '--offline-mode', '--disable-autoexec',
                   '-noaudio', '-t', '2', '--python-exit-code', '1',
                   '-P', str(Path(__file__).resolve()), '--', str(root.resolve())]
        try:
            result = subprocess.run(command, env=dict(os.environ, BLENDER_USER_CONFIG=config),
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=180)
        except subprocess.TimeoutExpired as ex:
            raise ValueError("Material pack inspection timed out") from ex
        if result.returncode:
            lines = result.stdout.decode('utf-8', 'replace').splitlines()
            detail = next((line for line in reversed(lines) if line.startswith("ValueError:")), "")
            raise ValueError(f"Material pack failed inspection. {detail[:256]}")


@contextmanager
def stage_pack(source, parent):
    """Yield a checked, private snapshot for same-filesystem installation."""
    import os
    import tempfile
    source = Path(source)
    files = _inventory(source)
    with tempfile.TemporaryDirectory(dir=parent) as work:
        root = Path(work) / 'payload'
        budget = MAX_BYTES
        for rel in files:
            dest = root / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            with open(source / rel, 'rb', opener=lambda p, f: os.open(p, f | getattr(os, 'O_NOFOLLOW', 0))) as src:
                with dest.open('xb') as out:
                    while data := src.read(1024 * 1024):
                        budget -= len(data)
                        _check(budget >= 0, "Pack exceeds byte limit")
                        out.write(data)
        report = validate_pack(root, inspect=True)
        yield root, report


# Each pack contains its entire dependency closure. Keep immutable revisions outside
# active browser roots, so retiring a pack can never remove another pack's inputs.
def _container(uid, parent, create=False):
    import os
    parent = Path(parent)
    path = parent / ('.material-pack-' + _identifier(uid))
    if create and not path.exists():
        path.mkdir(mode=0o700)
    _check(path.is_dir() and not path.is_symlink() and
           not getattr(os.path, 'isjunction', lambda p: False)(path), "Missing or unsafe install directory")
    return path


def _state(folder, uid):
    path = folder / 'state.json'
    if not path.exists() and not path.is_symlink():
        return dict(id=uid, schema=SCHEMA, active=None, previous=None)
    _check(path.is_file() and not path.is_symlink(), "Invalid installation state")
    state = _load(path)
    _keys(state, "id schema active previous")
    _check(state['id'] == uid and state['schema'] == SCHEMA, "Unknown installation state")
    for entry in (state['active'], state['previous']):
        if entry is None:
            continue
        _keys(entry, "folder version sha256")
        _check(_positive(entry['version']) and _digest(entry['sha256']) and
               isinstance(entry['folder'], str) and re.fullmatch('rev-[a-f0-9]{32}', entry['folder']),
               "Unexpected revision record")
    return state


@contextmanager
def _transaction(folder):
    """Serialize local writers. A process crash releases the advisory lock."""
    import os
    import tempfile
    lock_path = folder / '.lock'
    _check(not lock_path.is_symlink(), "Invalid lock file")
    with lock_path.open('a+b') as lock:
        if os.name == 'nt':
            import msvcrt
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        with tempfile.TemporaryDirectory(dir=folder) as temp:
            yield Path(temp)


def _publish(folder, temp, uid, old, revision):
    """The single same-volume replacement is the commit point."""
    import os
    path = temp / "next.json"
    _write_json(path, dict(id=uid, schema=SCHEMA, active=revision, previous=old))
    os.replace(path, folder / 'state.json')


def _activate(source, parent, repair):
    import shutil
    with stage_pack(source, parent) as (stage, report):
        uid = report['id']
        folder = _container(uid, parent, create=not repair)
        with _transaction(folder) as temp:
            state = _state(folder, uid)
            old = state['active']
            digest = file_digest(stage / 'pack.json')
            version = report['version']
            if repair:
                _check(old and digest == old['sha256'], "Repair requires the exact installed pack")
            elif old:
                _check(version > old['version'], "A newer version of this pack is already installed")
            entry = dict(folder='rev-' + uuid.uuid4().hex, version=version, sha256=digest)
            revision = folder / entry['folder']
            stage.rename(revision)
            try:
                _publish(folder, temp, uid, old or state['previous'], entry)
            except OSError:
                # The revision is ours and was never published. Leave all prior files alone.
                shutil.rmtree(revision)
                raise
            return revision


def install(source, parent):
    """Install or upgrade from an offline directory. Register the returned path in Blender."""
    return _activate(source, parent, False)


def repair(source, parent):
    """Restore a broken installation from the same content without replacing user edits."""
    return _activate(source, parent, True)


def ensure(source, parent):
    """Install, upgrade, bring back or repair a pack, whichever it needs. Return the active revision."""
    report = validate_pack(source)
    uid, digest = report['id'], file_digest(Path(source) / 'pack.json')
    try:
        folder = _container(uid, parent)
    except ValueError:
        return install(source, parent)
    state = _state(folder, uid)
    for entry in (state['active'], None if state['active'] else state['previous']):
        if not entry or entry['sha256'] != digest:
            continue
        root = folder / entry['folder']
        try:
            validate_pack(root)
        except (ValueError, OSError):
            return (repair if state['active'] else install)(source, parent)
        if not state['active']:
            with _transaction(folder) as temp:
                _publish(folder, temp, uid, entry, entry)
        return root
    return install(source, parent)


def current(uid, parent):
    """Resolve and verify the active revision. Return None for a retired pack."""
    folder = _container(uid, parent)
    record = _state(folder, uid)['active']
    if not record:
        return None
    root = folder / record['folder']
    report = validate_pack(root)
    _check(report['id'] == uid and file_digest(root / 'pack.json') == record['sha256'],
           f"Use Repair to restore {uid}")
    return root


def remove(uid, parent, *, expected=None):
    """Deactivate a pack, retaining previous files and references in existing projects."""
    folder = _container(uid, parent)
    with _transaction(folder) as temp:
        old = _state(folder, uid)['active']
        _check(old, f"Pack {uid} is already inactive")
        _check(expected is None or folder / old['folder'] == expected,
               "The active revision changed. Refresh the material library")
        _publish(folder, temp, uid, old, None)
        return folder / old['folder']


if __name__ == '__main__':
    import sys
    _inspect_blends(Path(sys.argv[sys.argv.index('--') + 1]))
