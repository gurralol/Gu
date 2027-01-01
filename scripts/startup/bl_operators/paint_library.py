# SPDX-License-Identifier: GPL-2.0-or-later
"""Write a standalone material asset without mutating the source file's catalog."""
from pathlib import Path
import tempfile

import bpy


def check_dependencies(material):
    # Follow the same ID links as the file writer, including ID properties,
    # embedded trees and driver targets. Invert once, even for cyclic graphs.
    dependencies = {}
    if material.native_paint.version:
        for target, owners in bpy.data.user_map().items():
            for owner in owners:
                dependencies.setdefault(owner, []).append(target)
    seen = set()
    todo = [material]
    while todo:
        datablock = todo.pop()
        if datablock in seen:
            continue
        seen.add(datablock)
        for target in dependencies.get(datablock, ()):
            if not isinstance(target, (bpy.types.Action, bpy.types.Image, bpy.types.NodeTree,
                                       bpy.types.Material, bpy.types.Text, bpy.types.Texture)):
                raise ValueError("Cannot make this dependency standalone: " + target.name_full)
            todo.append(target)
        if datablock.library:
            raise ValueError("Make linked dependencies local before exporting")
        if isinstance(datablock, bpy.types.Image):
            if (datablock.is_dirty or not datablock.packed_files or
                    (material.native_paint.version and
                     (datablock.source in {'MOVIE', 'SEQUENCE'} or
                      len(datablock.packed_files) < len(datablock.tiles)))):
                raise ValueError("Pack and save the image first: " + datablock.name)
        if isinstance(datablock, bpy.types.NodeTree):
            for node in datablock.nodes:
                if node.type in {'SCRIPT', 'TEX_IES'} and getattr(node, 'mode', None) == 'EXTERNAL':
                    raise ValueError("External shader files must be embedded first")
                for attr in ('image', 'node_tree', 'object'):
                    target = getattr(node, attr, None)
                    if isinstance(target, bpy.types.Object):
                        raise ValueError("Object-dependent shaders cannot be made standalone")
                    if target:
                        todo.append(target)
        elif isinstance(datablock, bpy.types.Material):
            if datablock.node_tree:
                todo.append(datablock.node_tree)
            if datablock.native_paint.version:
                if bpy.ops.paint.native_check_sources(material_uid=datablock.session_uid) != {'FINISHED'}:
                    raise ValueError("Check all stored paint sources")
                for entry in datablock.native_paint.entries:
                    if not entry.image:
                        continue
                    todo.append(entry.image)
                    if '_gu_native_dabs' in entry.image:
                        if bpy.ops.paint.native_record(action='VERIFY', material=datablock.name,
                                                       uid=entry.uid) != {'FINISHED'}:
                            raise ValueError("Check recorded stroke history")
                        todo.append(entry.image['_gu_native_dabs']['base'])


def write_native_asset(material, parent, revision=1):
    """Stage an independent packed revision and remove only that temporary copy."""
    from uuid import uuid4
    if material != bpy.context.object.active_material or material.library:
        raise ValueError("Select the local material to export")
    if bpy.ops.paint.native_check_sources(material_uid=material.session_uid) != {'FINISHED'}:
        raise ValueError("Check the original paint sources")
    name = "Paint " + uuid4().hex
    if bpy.ops.paint.native_layer('EXEC_DEFAULT', False, action='SNAPSHOT', name=name, asset_revision=revision) != {'FINISHED'}:
        raise ValueError("Cannot create the native paint snapshot")
    copy = bpy.data.materials[name]
    created = {entry.image for entry in copy.native_paint.entries if entry.image}
    if copy.node_tree:
        created.update(node.image for node in copy.node_tree.nodes
                       if node.type == 'TEX_IMAGE' and node.get('_gu_native_output_v1') and node.image)
    originals = set()
    try:
        for image in tuple(created):
            if '_gu_native_dabs' in image:
                originals.add(image['_gu_native_dabs']['base'])
        check_dependencies(copy)
        copy.name = material.name
        if not copy.asset_data:
            copy.asset_mark()
        copy.asset_data.description = "Editable native paint stack from " + material.name
        copy.asset_data.tags.new("Native Painting")
        with tempfile.TemporaryDirectory(prefix='.paint-', dir=parent) as staging:
            folder = Path(staging) / ('paint_asset_' + uuid4().hex)
            folder.mkdir()
            path = folder / (bpy.path.clean_name(material.name) + ".blend")
            bpy.data.libraries.write(str(path), {copy}, fake_user=True, compress=True)
            with bpy.data.libraries.load(str(path), assets_only=True) as (available, _):
                if copy.name not in available.materials:
                    raise ValueError("Asset file verification failed")
            destination = Path(parent) / folder.name
            folder.rename(destination)
            return destination / path.name
    finally:
        bpy.data.materials.remove(copy)
        # Release recorded owners before their replay originals. Skip images
        # retained by another user, even if a save handler introduced that user.
        for group in (created - originals, originals):
            for image in group:
                if not image.users:
                    bpy.data.images.remove(image)


write_asset = write_native_asset


class MATERIAL_OT_paint_write_asset(bpy.types.Operator):
    bl_idname = "material.paint_write_asset"
    bl_label = "Save Material Asset"
    bl_description = "Write an editable material and packed images to a new asset blend file"

    directory: bpy.props.StringProperty(subtype='DIR_PATH')
    revision: bpy.props.IntProperty(name="Revision", min=1, default=1)

    def draw(self, context):
        if context.object.active_material.native_paint.version:
            self.layout.prop(self, 'revision')

    @classmethod
    def poll(cls, context):
        mat = getattr(context.object, "active_material", None)
        return bool(mat and mat.native_paint.version)

    def invoke(self, context, _event):
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        if not self.directory:
            return {'CANCELLED'}
        try:
            path = write_asset(context.object.active_material, bpy.path.abspath(self.directory), self.revision)
        except (ValueError, RuntimeError, OSError) as error:
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}
        self.report({'INFO'}, "Saved material asset in " + str(path))
        return {'FINISHED'}


classes = (MATERIAL_OT_paint_write_asset,)
