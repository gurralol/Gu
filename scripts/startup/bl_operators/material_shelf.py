# SPDX-License-Identifier: GPL-2.0-or-later
"""Material Paint's local Asset Browser library and contextual shelf."""
from pathlib import Path

import bpy
from bpy.props import EnumProperty, StringProperty


# Use the actual enum numbers as the native asset shelf sends a weak reference.
_LIBRARIES = [(item.identifier, item.name, "", item.value) for item in
              bpy.types.AssetWeakReference.bl_rna.properties['asset_library_type'].enum_items]
_TYPES = {'base': 'MATERIAL', 'smart': 'MATERIAL', 'brush': 'BRUSH', 'grunge': 'IMAGE',
          'stamp': 'IMAGE', 'generator': 'MATERIAL', 'mask': 'MATERIAL', 'environment': 'WORLD'}
_GROUPS = {'MATERIAL': 'Material', 'IMAGE': 'Image', 'BRUSH': 'Brush', 'WORLD': 'World'}


_inspected = {}


def checked_pack(root, *, refresh=False):
    from .material_pack import file_digest, validate_pack
    expected = _inspected.get(root)
    report = validate_pack(root, app_version=bpy.app.version)
    digest = file_digest(root / 'pack.json')
    if refresh or not expected:
        report = validate_pack(root, app_version=bpy.app.version, inspect=True)
        if file_digest(root / 'pack.json') != digest:
            raise ValueError("The material library changed during validation. Try again")
        _inspected[root] = digest
    elif expected != digest:
        raise ValueError("The pack changed. Add Material Library again to verify this version")
    return report


def register_library(context, root):
    """Register a locally built or installed pack without rewriting preferences on disk."""
    root = Path(root).resolve()
    data = checked_pack(root, refresh=True)
    libraries = context.preferences.filepaths.asset_libraries
    for library in libraries:
        if not library.use_remote_url and library.path and Path(library.path).resolve() == root:
            if not library.enabled:
                raise ValueError(f"Enable {library.name} in Preferences → File Paths → Asset Libraries")
            return library
    name = "Material Paint - " + data['id'].replace('-', ' ').title()
    bpy.ops.preferences.asset_library_add(directory=str(root), name=name[:60])
    library = next((lib for lib in libraries if lib.path and Path(lib.path).resolve() == root), None)
    if library is None:
        raise ValueError("Check the path and existing asset libraries in Preferences")
    return library


class MATERIAL_OT_paint_library_add(bpy.types.Operator):
    """Add an installed Material Paint pack directory to the Asset Browser and paint shelf"""
    bl_idname = "material.paint_library_add"
    bl_label = "Add Material Library"

    directory: StringProperty(subtype='DIR_PATH')

    def invoke(self, context, _event):
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        try:
            library = register_library(context, bpy.path.abspath(self.directory))
        except (ValueError, RuntimeError, OSError) as exc:
            self.report({'WARNING'}, str(exc))
            return {'CANCELLED'}
        self.report({'INFO'}, f"Available in Material Assets and the Asset Browser: {library.name}")
        return {'FINISHED'}


class AssetReference:
    asset_library_type: EnumProperty(items=_LIBRARIES, options={'HIDDEN', 'SKIP_SAVE'})
    asset_library_identifier: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    relative_asset_identifier: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})

    def reference(self):
        return dict(asset_library_type=self.asset_library_type,
                    asset_library_identifier=self.asset_library_identifier,
                    relative_asset_identifier=self.relative_asset_identifier)


def resolve_asset(context, ref):
    """Only resolve exact weak references from registered and verified local packs."""
    library = context.preferences.filepaths.asset_libraries.get(ref.asset_library_identifier)
    if (ref.asset_library_type != 'CUSTOM' or not library or not library.enabled or
            library.use_remote_url or not library.path):
        raise ValueError("Add or enable this local library before using the asset")
    root = Path(library.path).resolve()
    identifier = ref.relative_asset_identifier.replace('\\', '/')
    for item in checked_pack(root)['items']:
        if _TYPES.get(item['kind']) != item['type']:
            continue
        if identifier == "/".join((item['path'], _GROUPS[item['type']], item['title'])):
            return root / item['path'], item
    raise ValueError("Asset changed or unavailable. Refresh the Asset Browser")


class MATERIAL_OT_paint_asset(AssetReference, bpy.types.Operator):
    """Use the selected resource on the active paint target"""
    bl_idname = "material.paint_asset"
    bl_label = "Use Paint Asset"
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        return bool(context.image_paint_object)

    def execute(self, context):
        try:
            _, item = resolve_asset(context, self)
            if item['kind'] == 'brush':
                return bpy.ops.brush.asset_activate(**self.reference())
            raise ValueError("Select a material brush")
        except (RuntimeError, ValueError, OSError) as exc:
            self.report({'WARNING'}, str(exc))
            return {'CANCELLED'}


class VIEW3D_AST_material_paint(bpy.types.AssetShelf):
    # Popover only, so the existing texture brush shelf stays active.
    bl_space_type = 'EMPTY'
    bl_options = {'NO_ASSET_DRAG', 'STORE_ENABLED_CATALOGS_IN_PREFERENCES'}
    bl_activate_operator = "MATERIAL_OT_paint_asset"

    @classmethod
    def poll(cls, context):
        return bool(context.image_paint_object)

    @classmethod
    def asset_poll(cls, asset):
        return (asset.owner_asset_library.type == 'CUSTOM' and
                asset.metadata.get("material_paint_kind") == 'brush' and asset.id_type == 'BRUSH')


def draw_material_shelf(layout, context):
    row = layout.row(align=True)
    picker = row.operator("wm.call_asset_shelf_popover", text="Material Assets", icon='ASSET_MANAGER')
    picker.name = "VIEW3D_AST_material_paint"
    row.operator("material.paint_library_add", text="", icon='FILE_FOLDER')


classes = (
    MATERIAL_OT_paint_library_add,
    MATERIAL_OT_paint_asset,
    VIEW3D_AST_material_paint,
)
