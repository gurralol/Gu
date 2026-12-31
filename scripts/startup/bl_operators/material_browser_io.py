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
