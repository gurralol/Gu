# SPDX-License-Identifier: GPL-2.0-or-later
"""Add, check, repair and remove packs of ready-made materials.

A pack is copied to the user's data folder and checked by material_pack.py, and then registered as
a normal asset library. Removing a pack keeps its files, because older projects can use them.
"""
from contextlib import contextmanager
from pathlib import Path
import shutil
import stat
import tempfile
import threading
import zipfile

import bpy
from bpy.app.translations import pgettext_rpt as rpt_
from bpy.props import CollectionProperty, StringProperty

from . import material_pack as packs

ERRORS = (ValueError, RuntimeError, OSError, EOFError, KeyError, TypeError, zipfile.BadZipFile)
SOURCE = 'source.txt'

# What the panel shows, by folder. Reading the files on every redraw would be slow.
_known = {}
# Progress of the running import, as (text, factor).
_adding = None


def location():
    return Path(bpy.utils.user_resource('DATAFILES')) / 'material_libraries'


def title(uid):
    if uid.startswith('my-library-'):
        return "Shared Library"
    return uid.removeprefix('paint-').replace('-', ' ').replace('_', ' ').title()


def libraries(context):
    """Registered libraries that are installed packs, as (library, folder, pack ID)."""
    result = []
    for library in context.preferences.filepaths.asset_libraries:
        if library.use_remote_url or not library.path:
            continue
        root = Path(library.path)
        if root.parent.name.startswith('.material-pack-'):
            result.append((library, root, root.parent.name.removeprefix('.material-pack-')))
    return result


def inspect(root, *, full=False):
    """Number of items and an error. The quick check only looks for the list and the folders."""
    try:
        if full and (root.name != 'own' or any((root / 'assets').iterdir())):
            return len(packs.validate_pack(root)['items']), ""
        ids = [item['id'] for item in packs._load(root / 'pack.json')['items']]
        found = {path.name for path in (root / 'assets').iterdir()}
        return len(ids), "" if found.issuperset(ids) else "Missing files"
    except ERRORS as error:
        return 0, str(error)


def status(root):
    if root not in _known:
        _known[root] = inspect(root)
    return _known[root]


def unzip(source, destination):
    """Extract only the files a pack may have, and never outside the destination."""
    seen = set()
    budget = packs.MAX_BYTES
    with zipfile.ZipFile(source) as archive:
        for info in archive.infolist():
            name = info.orig_filename
            key = name.rstrip('/').casefold()
            packs._check(key not in seen and len(seen) <= packs.MAX_FILES + packs.MAX_ITEMS,
                         "Duplicate or too many files in the ZIP")
            seen.add(key)
            parts = name.removesuffix('/').split('/')
            packs._check(all(parts) and name == info.filename and '\\' not in name, "Invalid path in the ZIP")
            if info.is_dir():
                valid = parts == ['assets'] or (len(parts) == 2 and parts[0] == 'assets' and
                                                packs._identifier(parts[1]))
                mode = stat.S_IFDIR
            else:
                valid = (parts in (['pack.json'], [packs.CATALOG]) or (
                    len(parts) == 3 and parts[0] == 'assets' and packs._identifier(parts[1]) and
                    parts[2] in {'asset.blend', 'manifest.json', 'detail.png', 'example.png'}))
                mode = stat.S_IFREG
            packs._check(valid and stat.S_IFMT(info.external_attr >> 16) in (0, mode) and
                         info.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) and
                         not info.flag_bits & 1, "This ZIP is not a Gu material pack")
            if info.is_dir():
                continue
            packs._check(info.file_size <= (budget if parts[-1] == 'asset.blend' else packs.MAX_METADATA),
                         "Pack exceeds byte limit")
            path = destination.joinpath(*parts)
            path.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info) as src, path.open('xb') as out:
                while data := src.read(1024**2):
                    budget -= len(data)
                    packs._check(budget >= 0, "Pack exceeds byte limit")
                    out.write(data)


@contextmanager
def opened(source, parent):
    if source.is_dir():
        yield source
    else:
        with tempfile.TemporaryDirectory(dir=parent) as folder:
            unzip(source, Path(folder))
            yield Path(folder)


def sources(directory, names=()):
    """Packs among the chosen files, or else in the folder and the folders directly inside it."""
    directory = Path(directory)
    chosen = [directory / name for name in names if name]
    picked = [path for path in chosen if path.suffix.lower() == '.zip' and path.is_file()]
    folders = [path for path in chosen if path.is_dir()]
    if picked or any(path.name == 'pack.json' for path in chosen):
        return picked + ([directory] if any(path.name == 'pack.json' for path in chosen) else [])
    result = []
    for folder in folders or [directory]:
        if (folder / 'pack.json').is_file():
            result.append(folder)
        elif folder.is_dir():
            result.extend(path for path in sorted(folder.iterdir()) if (path / 'pack.json').is_file())
    if not result and directory.is_dir():
        result = [path for path in sorted(directory.glob('*.zip')) if zipped(path)]
    return result


def zipped(path):
    try:
        with zipfile.ZipFile(path) as archive:
            return 'pack.json' in archive.namelist()
    except (OSError, zipfile.BadZipFile):
        return False


def size(source):
    if source.is_dir():
        return sum(path.stat().st_size for path in source.rglob('*') if path.is_file())
    with zipfile.ZipFile(source) as archive:
        return 2 * sum(info.file_size for info in archive.infolist())


def copy(source, parent):
    """Everything that takes time. It uses no Blender data, so it can run in a thread."""
    parent.mkdir(parents=True, exist_ok=True)
    needed = size(source)
    if shutil.disk_usage(parent).free < needed + 256 * 1024**2:
        raise ValueError(rpt_("Not enough disk space. {:d} MB is needed").format(needed // 1024**2 + 256))
    with opened(source, parent) as root:
        if (parent / ('.material-pack-' + packs._identifier(packs._load(root / 'pack.json')['id'])) / 'own').exists():
            raise ValueError("This is your own library, which is already here")
        result = packs.ensure(root, parent)
    try:
        (result.parent / SOURCE).write_text(str(source), encoding='utf-8')
    except OSError:
        pass  # Only used to repair the pack without asking where it came from.
    return result


def register_pack(context, root):
    """Point the library of this pack at the new folder, or add one."""
    found = next((library for library, old, _ in libraries(context) if old.parent == root.parent), None)
    if found:
        _known.pop(Path(found.path), None)
        found.path = str(root)
        found.enabled = True
    else:
        uid = root.parent.name.removeprefix('.material-pack-')
        found = context.preferences.filepaths.asset_libraries.new(
            name=rpt_("{:s} Materials").format(title(uid)), directory=str(root))
    _known[root] = inspect(root)
    context.preferences.is_dirty = True
    return found


def redraw(context):
    for window in context.window_manager.windows:
        for area in window.screen.areas:
            area.tag_redraw()


class MATERIAL_OT_pack_add(bpy.types.Operator):
    bl_idname = "material.pack_add"
    bl_label = "Add Materials"
    bl_description = ("Choose a folder or ZIP file with Gu material packs. "
                      "They are copied, so the original can be moved afterwards")

    directory: StringProperty(subtype='DIR_PATH')
    files: CollectionProperty(type=bpy.types.OperatorFileListElement, options={'HIDDEN', 'SKIP_SAVE'})
    filter_glob: StringProperty(default="*.zip;pack.json", options={'HIDDEN'})
    repair: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def poll(cls, _context):
        return _adding is None

    @classmethod
    def description(cls, _context, properties):
        if properties.repair:
            return "Copy this pack again from where it was added"
        return cls.bl_description

    def invoke(self, context, _event):
        if self.repair:
            source = self.original()
            if source:
                return self.begin(context, [source])
            self.report({'INFO'}, "The original has moved. Choose the folder or ZIP file of this pack")
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def original(self):
        """Where the damaged pack came from, if it is still there."""
        try:
            path = Path((location() / ('.material-pack-' + packs._identifier(self.repair)) / SOURCE)
                        .read_text(encoding='utf-8'))
            return path if (path / 'pack.json').is_file() or zipped(path) else None
        except ERRORS:
            return None

    def execute(self, context):
        found = [self.original()] if self.repair and not self.directory else \
            sources(bpy.path.abspath(self.directory), [file.name for file in self.files])
        found = [path for path in found if path]
        if not found:
            self.report({'WARNING'}, "No material packs found here. Choose the folder that contains them")
            return {'CANCELLED'}
        return self.begin(context, found)

    def begin(self, context, found):
        self.found, self.index, self.added, self.failed, self.stop = found, 0, [], [], False
        self.thread = None
        if bpy.app.background:
            while self.index < len(self.found):
                self.start()
                self.thread.join()
                self.collect(context)
            return self.finish(context)
        wm = context.window_manager
        wm.progress_begin(0, len(found))
        self.timer = wm.event_timer_add(.1, window=context.window)
        wm.modal_handler_add(self)
        self.start()
        self.show(context)
        return {'RUNNING_MODAL'}

    def start(self):
        self.result = {}
        self.thread = threading.Thread(
            target=self.work, args=(self.found[self.index], location(), self.result), daemon=True)
        self.thread.start()

    @staticmethod
    def work(source, parent, result):
        try:
            result['root'] = copy(source, parent)
        except ERRORS as error:
            result['error'] = str(error) or type(error).__name__

    def collect(self, context):
        if root := self.result.get('root'):
            try:
                register_pack(context, root)
                self.added.append(root)
            except ERRORS as error:
                self.result['error'] = str(error)
        if error := self.result.get('error'):
            self.failed.append(f"{self.found[self.index].name}: {error}")
        self.index += 1

    def show(self, context):
        global _adding
        name = title(self.found[self.index].stem)
        _adding = (rpt_("Stopping after {:s}").format(name) if self.stop else
                   rpt_("Adding {:s}, {:d} of {:d}").format(name, self.index+1, len(self.found)),
                   (self.index+.5)/len(self.found))
        context.workspace.status_text_set(_adding[0] + ("" if self.stop else rpt_("   Esc to stop after this one")))
        redraw(context)

    def modal(self, context, event):
        if event.type == 'ESC' and event.value == 'PRESS':
            self.stop = True
            self.show(context)
            return {'RUNNING_MODAL'}
        if event.type != 'TIMER':
            return {'PASS_THROUGH'}
        if self.thread.is_alive():
            return {'RUNNING_MODAL'}
        self.collect(context)
        context.window_manager.progress_update(self.index)
        redraw(context)
        if self.index < len(self.found) and not self.stop:
            self.start()
            self.show(context)
            return {'RUNNING_MODAL'}
        global _adding
        _adding = None
        context.window_manager.event_timer_remove(self.timer)
        context.window_manager.progress_end()
        context.workspace.status_text_set(None)
        return self.finish(context)

    def finish(self, context):
        for message in self.failed:
            self.report({'ERROR'}, message)
        if not self.added:
            return {'CANCELLED'}
        count = sum(status(root)[0] for root in self.added)
        self.report({'INFO'}, rpt_("{:d} items are ready in the Material Library").format(count))
        return {'FINISHED'}


class MATERIAL_OT_pack_check(bpy.types.Operator):
    """Look for missing or changed files in every pack"""
    bl_idname = "material.pack_check"
    bl_label = "Check Files"

    @classmethod
    def poll(cls, context):
        return bool(libraries(context))

    def execute(self, context):
        bad = []
        for _, root, uid in libraries(context):
            _known[root] = count, error = inspect(root, full=True)
            if error:
                _known[root] = count or inspect(root)[0], error
                bad.append(title(uid))
                print("Material Library:", root, error)
        if bad:
            self.report({'WARNING'}, rpt_("Repair these packs: {:s}").format(", ".join(bad)))
        else:
            self.report({'INFO'}, "All materials are complete")
        return {'FINISHED'}


class MATERIAL_OT_pack_remove(bpy.types.Operator):
    """Remove this pack from the library. Materials that you already use stay in your projects"""
    bl_idname = "material.pack_remove"
    bl_label = "Remove Pack"

    uid: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(
            self, event, title=rpt_("Remove {:s}?").format(title(self.uid)), confirm_text="Remove",
            message="Its files stay on disk for older projects, and you can add it again")

    def execute(self, context):
        found = next(((library, root) for library, root, uid in libraries(context) if uid == self.uid), None)
        if not found:
            return {'CANCELLED'}
        library, root = found
        try:
            packs.remove(self.uid, root.parent.parent)
        except ERRORS as error:
            # A pack with a broken folder can still leave the list.
            self.report({'INFO'}, str(error))
        context.preferences.filepaths.asset_libraries.remove(library)
        context.preferences.is_dirty = True
        _known.pop(root, None)
        redraw(context)
        return {'FINISHED'}


def draw_packs(layout, context):
    found = libraries(context)
    if not found:
        layout.label_multiline(
            text="Ready-made materials, stamps and brushes. Choose a folder or ZIP file with Gu material packs",
            icon='INFO')
    for library, root, uid in found:
        count, error = status(root)
        row = layout.row(align=True)
        name = "My Library" if root.name == 'own' else title(uid)
        row.label(text=rpt_("{:s} is damaged").format(name) if error else
                  rpt_("{:s}, {:d} items").format(name, count),
                  icon='ERROR' if error else 'ASSET_MANAGER', translate=False)
        if error and root.name != 'own':
            row.operator("material.pack_add", text="Repair", icon='FILE_REFRESH').repair = uid
        elif not library.enabled:
            row.prop(library, "enabled", text="Turned Off", toggle=True)
        if root.name == 'own':
            row.operator("material.library_share", text="", icon='EXPORT')
        else:
            row.operator("material.pack_remove", text="", icon='X').uid = uid
    if _adding:
        layout.progress(text=_adding[0], factor=_adding[1], translate=False)
        return
    row = layout.row(align=True)
    row.operator("material.pack_add", text="Add Materials...", icon='ADD')
    if found:
        row.operator("material.pack_check", icon='CHECKMARK')


classes = (MATERIAL_OT_pack_add, MATERIAL_OT_pack_check, MATERIAL_OT_pack_remove)
