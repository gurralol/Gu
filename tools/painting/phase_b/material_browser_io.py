# SPDX-License-Identifier: GPL-2.0-or-later
"""Local folders and bounded ZIP import into the existing transactional pack installer."""
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import stat
import tempfile
import zipfile

import bpy
from bpy.props import EnumProperty, StringProperty

from . import material_pack as packs, material_shelf


def record(index, root):
    key = hashlib.sha256(str(root).encode()).hexdigest()
    return index.directory / "catalog" / (key + ".json")


def remember(index, root, report):
    """Keep local metadata for offline browsing. The native action always verifies the real source."""
    target = record(index, root)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=target.parent, delete=False) as file:
            json.dump(dict(id=report['id'], items=report['items']), file, ensure_ascii=False)
        Path(file.name).replace(target)
    except OSError:
        index.message = "Check access to the material catalog in your user configuration"


def restore(index, root, status):
    target = record(index, root)
    try:
        if not target.is_file() or target.stat().st_size > 64 * 1024**2:
            return
        data = json.loads(target.read_text(encoding="utf-8"))
        packs._identifier(data['id'])
        packs.validate_items(data['items'], app_version=bpy.app.version)
        index.add(root, data, status=status)
    except (ValueError, KeyError, TypeError, OSError):
        index.message = "Invalid saved material catalog. Refresh with the library connected"


def unzip(source, destination):
    """Require pack.json at the root and exactly the same shape and limits as a folder import."""
    seen = set()
    budget = packs.MAX_BYTES
    with zipfile.ZipFile(source) as archive:
        for info in archive.infolist():
            name = info.orig_filename
            key = name.rstrip('/').casefold()
            if key in seen or len(seen) >= packs.MAX_FILES + packs.MAX_ITEMS + 1:
                raise ValueError("Duplicate or too many archive entries")
            seen.add(key)
            parts = name.removesuffix('/').split('/')
            if not all(parts) or name != info.filename or '\\' in name:
                raise ValueError("Invalid archive path")
            if info.is_dir():
                valid = parts == ['assets'] or (len(parts) == 2 and parts[0] == 'assets' and packs._identifier(parts[1]))
                mode = stat.S_IFDIR
            else:
                valid = (parts in (['pack.json'], [packs.CATALOG]) or (
                    len(parts) == 3 and parts[0] == 'assets' and packs._identifier(parts[1]) and
                    parts[2] in {'asset.blend', 'manifest.json', 'detail.png', 'example.png'}))
                mode = stat.S_IFREG
            if (not valid or stat.S_IFMT(info.external_attr >> 16) not in (0, mode) or
                    info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) or info.flag_bits & 1):
                raise ValueError("Unsupported archive member. Choose a local Material Paint ZIP")
            if info.is_dir():
                continue
            if info.file_size > budget or parts[-1] != 'asset.blend' and info.file_size > packs.MAX_METADATA:
                raise ValueError("Pack exceeds byte limit")
            path = destination.joinpath(*parts)
            path.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info) as src, path.open('xb') as out:
                while data := src.read(1024**2):
                    budget -= len(data)
                    if budget < 0:
                        raise ValueError("Pack exceeds byte limit")
                    out.write(data)
            if path.stat().st_size != info.file_size:
                raise ValueError("Truncated archive member")


@contextmanager
def source_folder(source):
    if source.is_dir():
        yield source
    elif source.name == 'pack.json':
        yield source.parent
    else:
        with tempfile.TemporaryDirectory() as temp:
            unzip(source, Path(temp))
            yield Path(temp)


def location(state):
    if state.location:
        return Path(bpy.path.abspath(state.location)).resolve()
    return Path(bpy.utils.user_resource('DATAFILES')) / 'material_libraries'


def install(context, source, parent, *, mode='INSTALL', entry=None):
    from .material_browser import catalog
    index = catalog()
    with source_folder(source) as root:
        report = packs.validate_pack(root, app_version=bpy.app.version)
        uid = report['id']
        if mode != 'INSTALL' and (not entry or uid != entry.pack):
            raise ValueError("Choose the matching material library")
        if mode == 'RELINK':
            if source != root and source.name != 'pack.json':
                raise ValueError("Choose pack.json in the new location")
            updated = root
            old = entry.root
        else:
            if mode == 'REPAIR':
                if not entry.installed:
                    raise ValueError("Only installed material packs can be repaired")
                parent = entry.root.parent.parent
            parent.mkdir(parents=True, exist_ok=True)
            container = parent / ('.material-pack-' + uid)
            old = next((e.root for e in index.entries.values() if e.root.parent == container), None)
            updated = (packs.repair if mode == 'REPAIR' else packs.install)(root, parent)
    # Verify before retargeting the existing library so the name and weak references survive.
    library = next((lib for lib in context.preferences.filepaths.asset_libraries
                    if not lib.use_remote_url and lib.path and Path(lib.path) == old), None)
    if library:
        data = material_shelf.checked_pack(updated, refresh=True)
        library.path = str(updated)
        if Path(library.path) != updated:
            library.path = str(old)
            raise ValueError("Check the length and permissions of the selected library path")
        index.add(updated, data, status="Available" if library.enabled else "Disabled")
    else:
        material_shelf.register_library(context, updated)
    if old and updated != old:
        index.entries = {key: value for key, value in index.entries.items() if value.root != old}
        index.rebuild()
    return updated


class MATERIAL_OT_browser_install(bpy.types.Operator):
    """Select pack.json inside a local folder or select a Material Paint ZIP file"""
    bl_idname = "material.browser_install"
    bl_label = "Install Material Pack"

    filepath: StringProperty(subtype='FILE_PATH')
    filter_glob: StringProperty(default="*.zip;pack.json", options={'HIDDEN', 'SKIP_SAVE'})
    mode: EnumProperty(items=[(v, v.title(), "") for v in ('INSTALL', 'RELINK', 'REPAIR')], options={'HIDDEN'})
    token: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})

    def invoke(self, context, _event):
        if self.mode == 'RELINK':
            self.filter_glob = "pack.json"
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        from .material_browser import catalog
        entry = catalog().entries.get(self.token)
        state = context.window_manager.material_browser
        try:
            install(context, Path(bpy.path.abspath(self.filepath)).resolve(), location(state), mode=self.mode, entry=entry)
        except (ValueError, RuntimeError, OSError, EOFError, zipfile.BadZipFile) as exc:
            self.report({'WARNING'}, str(exc))
            return {'CANCELLED'}
        self.report({'INFO'}, "Material library updated")
        return {'FINISHED'}


def preview_files(index):
    """Only private, regular, uniquely linked files with a content-derived name count as cache."""
    folder = index.directory / 'previews'
    if (folder.is_symlink() or getattr(folder, "is_junction", lambda: False)() or not folder.is_dir()):
        return
    for path in folder.glob("preview-*.png"):
        digest = path.stem.removeprefix('preview-')
        try:
            info = path.lstat()
        except OSError:
            continue
        if (packs._digest(digest) and stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and
                0 < info.st_size <= packs.MAX_METADATA):
            yield path, info.st_size


def preview_path(index, entry, data):
    """Lazy disk copies preserve previews for disconnected volumes. Stop caching at 128 MiB."""
    digest = data['sha256']
    cached = index.directory / 'previews' / ('preview-' + digest + '.png')
    source = (entry.root / entry.item['path']).with_name('detail.png')
    if not cached.parent.is_symlink() and cached.is_file() and not cached.is_symlink():
        if cached.stat().st_size == data['bytes'] and packs.file_digest(cached) == digest:
            return cached
    if entry.status != 'Available' or source.stat().st_size != data['bytes'] or source.is_symlink():
        return None
    content = source.read_bytes()
    if hashlib.sha256(content).hexdigest() != digest:
        return None
    try:
        folder = cached.parent
        folder.mkdir(parents=True, exist_ok=True)
        if folder.is_symlink() or getattr(folder, "is_junction", lambda: False)():
            return source
        if sum(size for _, size in preview_files(index))+len(content) <= 128*1024**2:
            with cached.open('xb') as file:
                file.write(content)
            return cached
    except OSError:
        pass
    return source


def clear_previews(index):
    for path, _ in preview_files(index):
        if packs.file_digest(path) == path.stem.removeprefix('preview-'):
            path.unlink()


def footprint(index):
    """Account for each available payload once, irrespective of how many assets reference it."""
    roots = {}
    lookup = {}
    refs = {}
    for entry in index.entries.values():
        if entry.status not in {'Available', 'Disabled'}:
            continue
        roots[entry.root] = roots.get(entry.root, 0) + entry.size
        lookup[(entry.root, entry.item['id'])] = entry.size
        for dependency in entry.item['dependencies']:
            key = entry.root, dependency['id']
            refs[key] = refs.get(key, 0) + 1
    for root in roots:
        for name in ('pack.json', packs.CATALOG):
            try:
                roots[root] += (root / name).stat().st_size
            except OSError:
                continue
    shared = [(root, uid, count, lookup[root, uid]) for (root, uid), count in refs.items()
              if count > 1 and (root, uid) in lookup]
    return roots, shared


_queue = []


def queue(source, parent):
    if (source, parent) not in _queue:
        _queue.append((source, parent))


class MATERIAL_OT_browser_enqueue(bpy.types.Operator):
    """Queue downloaded ZIPs or a local pack.json for installation in the selected folder"""
    bl_idname = "material.browser_enqueue"
    bl_label = "Queue Offline Packs"

    directory: StringProperty(subtype='DIR_PATH')
    filter_glob: StringProperty(default="*.zip;pack.json", options={'HIDDEN'})
    files: bpy.props.CollectionProperty(type=bpy.types.OperatorFileListElement, options={'HIDDEN', 'SKIP_SAVE'})

    def invoke(self, context, _event):
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        parent = location(context.window_manager.material_browser)
        for file in self.files:
            queue((Path(self.directory) / file.name).resolve(), parent)
        return {'FINISHED'}


def remove(context, index, token):
    """Unregister the exact local revision the artist chose, retaining its data for old projects."""
    from . import material_browser
    entry = index.entries.get(token)
    if not entry or not entry.installed:
        raise ValueError("Choose an installed material pack")
    root = entry.root
    libraries = context.preferences.filepaths.asset_libraries
    matches = [lib for lib in libraries if not lib.use_remote_url and lib.path and Path(lib.path) == root]
    if len(matches) != 1 or matches[0].extension_id:
        raise ValueError("Check this pack's registration in Preferences → File Paths → Asset Libraries")
    packs.remove(entry.pack, root.parent.parent, expected=root)
    libraries.remove(matches[0])
    material_shelf._inspected.pop(root, None)
    material_browser.clear_icons()
    index.entries = {key: value for key, value in index.entries.items() if value.root != root}
    index.rebuild()
    state = context.window_manager.material_browser
    if state.selected not in index.entries:
        state.selected = ""
        state.page = 0
    # Replace any unfinished scan of the old libraries.
    material_browser.refresh(context)


class MATERIAL_OT_browser_storage(bpy.types.Operator):
    """Manage pending installs and removable copies of material previews"""
    bl_idname = "material.browser_storage"
    bl_label = "Material Storage"
    bl_options = {'INTERNAL'}

    action: EnumProperty(items=[(v, v.title(), "") for v in ('INSTALL', 'CANCEL', 'CLEAR', 'REMOVE')])
    index: bpy.props.IntProperty(default=0, min=0, options={'SKIP_SAVE'})
    token: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def description(cls, _context, properties):
        return {
            'INSTALL': "Validate and install this pack",
            'CANCEL': "Remove this file from the queue",
            'CLEAR': "Clear local preview copies. Keep libraries, favorites and project files",
            'REMOVE': "Remove this installed pack from the browser and shelf. Keep files for existing projects",
        }[properties.action]

    def invoke(self, context, event):
        if self.action == 'REMOVE':
            from .material_browser import catalog
            entry = catalog().entries.get(self.token)
            if not entry or not entry.installed:
                return {'CANCELLED'}
            return context.window_manager.invoke_confirm(
                self, event, title=f"Remove {entry.pack}?", confirm_text="Remove Pack",
                message="Keep the installed files for projects that use them.")
        return self.execute(context)

    def execute(self, context):
        from . import material_browser
        try:
            if self.action == 'CLEAR':
                clear_previews(material_browser.catalog())
                material_browser.clear_icons()
            elif self.action == 'REMOVE':
                remove(context, material_browser.catalog(), self.token)
            else:
                if self.index >= len(_queue):
                    return {'CANCELLED'}
                if self.action == 'INSTALL':
                    install(context, *_queue[self.index])
                del _queue[self.index]
        except (ValueError, RuntimeError, OSError, EOFError, zipfile.BadZipFile) as exc:
            self.report({'WARNING'}, str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}


def draw_storage(layout, state, index):
    from .material_browser_preview import human_size
    col = layout.column(align=True)
    col.label(text="Install Folder", icon='FILE_FOLDER')
    col.prop(state, 'location', text="", placeholder=str(location(state)))
    col.operator("material.browser_install", icon='IMPORT').mode = 'INSTALL'
    layout.label(text="Downloads & Installs")
    box = layout.box().column(align=True)
    if not _queue:
        box.label(text="No packs queued")
    for number, (source, parent) in enumerate(_queue):
        row = box.row(align=True)
        row.label(text=source.name, translate=False)
        op = row.operator("material.browser_storage", text="Install")
        op.index, op.action = number, 'INSTALL'
        op = row.operator("material.browser_storage", icon='X', text="")
        op.index, op.action = number, 'CANCEL'
        if parent != location(state):
            box.label(text=str(parent), icon='FILE_FOLDER', translate=False)
    box.operator("material.browser_enqueue", icon='ADD')
    roots, shared = footprint(index)
    layout.label(text=f"Active Libraries · {human_size(sum(roots.values()))}")
    box = layout.box().column(align=True)
    installed = {entry.root: entry.token for entry in index.entries.values() if entry.installed}
    for root, size in roots.items():
        name = root.parent.name.removeprefix('.material-pack-') if root.parent.name.startswith(
            '.material-pack-') else root.name
        row = box.row(align=True)
        row.label(text=f"{name} · {human_size(size)}", icon='ASSET_MANAGER', translate=False)
        if root in installed:
            row.operator_context = 'INVOKE_DEFAULT'
            op = row.operator("material.browser_storage", text="Remove Pack", icon='X')
            op.action, op.token = 'REMOVE', installed[root]
        op = box.operator("wm.path_open", text=str(root), icon='FILE_FOLDER', translate=False)
        op.filepath = str(root)
    box.label(text=f"Shared dependencies · {len(shared)}")
    for _root, uid, count, size in shared:
        box.label(text=f"{uid} × {count} · {human_size(size)}", translate=False)
    cached = sum(size for _, size in preview_files(index))
    layout.label(text=f"Preview Cache · {human_size(cached)}")
    row = layout.row()
    row.enabled = bool(cached)
    row.operator("material.browser_storage", text="Clear Preview Cache", icon='TRASH').action = 'CLEAR'
