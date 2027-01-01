# SPDX-License-Identifier: GPL-2.0-or-later
"""Collect an independent material project with content-addressed image sources."""
import hashlib
import json
from pathlib import Path
import shutil
import tempfile

import bpy
from bpy.props import EnumProperty, StringProperty


def digest(path):
    with path.open('rb') as file:
        return hashlib.file_digest(file, 'sha256').hexdigest()


def audit():
    images = []
    issues = []
    paths = set()
    for image in bpy.data.images:
        if not image.users or image.type in {'RENDER_RESULT', 'COMPOSITING'}:
            continue
        if image.packed_files:
            if image.source == 'TILED':
                packed = sorted(file.tile_number for file in image.packed_files)
                if packed != sorted(tile.number for tile in image.tiles):
                    issues.append(f"{image.name}: pack every UV tile before collecting")
            continue
        if image.source == 'GENERATED':
            if image.is_dirty:
                issues.append(f"{image.name}: pack generated edits before collecting")
            continue
        if image.source not in {'FILE', 'TILED'} or image.library or image.is_dirty:
            issues.append(f"{image.name}: pack or localize this image first")
            continue
        paths.add(image.filepath)
        paths.add(bpy.path.abspath(image.filepath))
        tiles = [t.number for t in image.tiles] if image.source == 'TILED' else [0]
        if len(tiles) > 1 and '<UDIM>' not in image.filepath:
            issues.append(f"{image.name}: use <UDIM> or pack all tiles")
            continue
        files = {}
        for tile in tiles:
            path = Path(bpy.path.abspath(image.filepath.replace('<UDIM>', str(tile))))
            paths.add(str(path))
            if not path.is_file():
                issues.append(f"{image.name}: missing {path.name}")
            else:
                files[tile] = path
        images.append((image, files))
    essentials = Path(bpy.utils.system_resource("DATAFILES"))/'assets'/'brushes'
    for path in bpy.utils.blend_paths(packed=False, local=False):
        if Path(path).parent == essentials and Path(path).suffix == '.blend':
            continue
        if path and path not in paths and not path.startswith('<builtin>'):
            issues.append(f"Pack or localize external dependency {Path(path).name}")
    return images, list(dict.fromkeys(issues))


def collect(parent):
    parent = Path(parent)
    dst = parent/'MaterialProject'
    if dst.exists() or dst.is_symlink():
        raise ValueError("MaterialProject exists. Choose a new directory")
    images, issues = audit()
    if issues:
        raise ValueError(issues[0])
    # Check every native material, including inactive and hidden sources.
    # This decodes the stored tiles without evicting current brush edits.
    for material in bpy.data.materials:
        stack = getattr(material, 'native_paint', None)
        if material.users and stack and stack.version:
            if bpy.ops.paint.native_check_sources(material_uid=material.session_uid) != {'FINISHED'}:
                raise ValueError(f"{material.name}: check the stored paint sources")
    records, restore = [], []
    with tempfile.TemporaryDirectory(prefix='.collect-', dir=parent) as tmp:
        folder = Path(tmp)/dst.name
        textures = folder/'Textures'
        textures.mkdir(parents=True)
        try:
            for image, files in images:
                hashes = {str(tile): digest(path) for tile, path in files.items()}
                uid = hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()[:32]
                ext = Path(image.filepath).suffix.lower()
                if not ext[1:].isascii() or not ext[1:].isalnum() or len(ext) > 10:
                    raise ValueError(f"{image.name}: choose a portable extension")
                name = uid + ('.<UDIM>' if '<UDIM>' in image.filepath else '') + ext
                for tile, path in files.items():
                    target = textures/name.replace('<UDIM>', str(tile))
                    if not target.exists():
                        shutil.copyfile(path, target)
                    if digest(target) != hashes[str(tile)]:
                        raise ValueError(f"{image.name}: file changed while collecting")
                restore.append((image, image.filepath_raw))
                image.filepath_raw = '//Textures/'+name
                records.append(dict(image=image.name, path=image.filepath, hashes=hashes))
            result = bpy.ops.wm.save_as_mainfile(filepath=str(folder/'Project.blend'), copy=True,
                                                  relative_remap=False, compress=True)
            if result != {'FINISHED'}:
                raise RuntimeError("Could not save project copy")
        finally:
            for image, path in restore:
                image.filepath_raw = path
        (folder/'dependencies.json').write_text(json.dumps(records, indent=2)+'\n', encoding='utf-8')
        if dst.exists() or dst.is_symlink():
            raise ValueError("Choose a new directory")
        folder.rename(dst)
    return dst


def relink(directory):
    """Match only missing external image sources recorded beside the open project."""
    root = Path(bpy.data.filepath).parent
    records = json.loads((root/'dependencies.json').read_text(encoding='utf-8'))
    if not isinstance(records, list):
        raise ValueError("Invalid dependency manifest")
    changes = []
    for record in records:
        image = bpy.data.images.get(record['image'])
        if not image or image.filepath != record['path'] or image.packed_files or image.is_dirty:
            continue
        hashes = record['hashes']
        if not isinstance(hashes, dict) or not hashes or not all(
                t == '0' or (len(t) == 4 and t.isdecimal()) for t in hashes):
            raise ValueError("Invalid image tiles in dependency manifest")
        if all(Path(bpy.path.abspath(image.filepath.replace('<UDIM>', t))).is_file() for t in hashes):
            continue
        tile = next(iter(hashes))
        for path in Path(directory).rglob('*'):
            if path.is_symlink() or not path.is_file() or path.suffix.lower() != Path(image.filepath).suffix.lower():
                continue
            if digest(path) != hashes[tile]:
                continue
            name = path.name if tile == '0' else path.name.replace('.'+tile+'.', '.<UDIM>.')
            if all((part := path.with_name(name.replace('<UDIM>', t))).is_file() and
                   not part.is_symlink() and digest(part) == value for t, value in hashes.items()):
                changes.append((image, bpy.path.relpath(str(path.with_name(name)))))
                break
        else:
            raise ValueError(f"{image.name}: no matching content found")
    for image, path in changes:
        image.filepath = path
        image.reload()
    return len(changes)


class MATERIAL_OT_portable_project(bpy.types.Operator):
    """Save an independent project copy or recover missing images from verified copies"""
    bl_idname = "material.portable_project"
    bl_label = "Portable Project"
    bl_options = {'UNDO'}
    action: EnumProperty(items=[('COLLECT', "Collect Project", "Create a MaterialProject folder"),
                               ('RELINK', "Relink by Hash", "Search a local folder for missing image sources")])
    directory: StringProperty(name="Directory", subtype='DIR_PATH')

    def invoke(self, context, _event):
        if bpy.data.filepath:
            self.directory = str(Path(bpy.data.filepath).parent)
        return context.window_manager.invoke_props_dialog(self, width=460)

    def draw(self, context):
        layout = self.layout
        layout.prop(self, 'action', text="")
        layout.prop(self, 'directory')
        if self.action == 'COLLECT':
            images, issues = audit()
            layout.label(text=f"MaterialProject · project copy and {len(images)} external images")
            for message in issues[:6]:
                layout.label(text=message, icon='ERROR', translate=False)
        else:
            layout.label(text="Recover missing images listed in dependencies.json")

    def execute(self, context):
        try:
            if not self.directory:
                raise ValueError("Choose a directory")
            path = bpy.path.abspath(self.directory)
            if self.action == 'COLLECT':
                self.report({'INFO'}, f"Saved project to {collect(path)}")
            else:
                self.report({'INFO'}, f"Relinked {relink(path)} images")
            return {'FINISHED'}
        except (ValueError, KeyError, TypeError, OSError, RuntimeError) as error:
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}
