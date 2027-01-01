# SPDX-License-Identifier: GPL-2.0-or-later
"""Material Paint's local Asset Browser library and contextual shelf."""
from pathlib import Path
from uuid import uuid4

import bpy
from bpy.props import EnumProperty, StringProperty

from . import material_shelf_io as io
from .material_shelf_io import save_recipe, apply_recipe  # noqa: F401


# Use the actual enum numbers as the native asset shelf sends a weak reference.
_LIBRARIES = [(item.identifier, item.name, "", item.value) for item in
              bpy.types.AssetWeakReference.bl_rna.properties['asset_library_type'].enum_items]
_TYPES = {'base': 'MATERIAL', 'smart': 'MATERIAL', 'brush': 'BRUSH', 'grunge': 'IMAGE',
          'procedural': 'NODETREE', 'template': 'MATERIAL',
          'decal': 'IMAGE', 'pattern': 'MATERIAL', 'filter': 'MATERIAL',
          'stamp': 'IMAGE', 'generator': 'MATERIAL', 'mask': 'MATERIAL', 'environment': 'WORLD'}
_GROUPS = {'MATERIAL': 'Material', 'IMAGE': 'Image', 'BRUSH': 'Brush', 'WORLD': 'World', 'NODETREE': 'NodeTree'}


def accepts(kind, id_type):
    return (_TYPES.get(kind) == id_type or
            (kind in {'mask', 'filter', 'brush', 'generator', 'pattern'} and id_type == 'NODETREE'))


_inspected = {}


# Blender deliberately keeps active brush selection across scene undo. Restore only
# selection changes initiated here, never a later manual switch on the brush shelf.
_brush_changes = {}
_before_history = None


def brush_ref(context):
    paint = context.tool_settings.image_paint
    ref = paint.brush_asset_reference
    if ref and paint.brush:
        textures = (paint.brush.mask_texture, paint.brush.texture)
        return (dict(asset_library_type=ref.asset_library_type,
                     asset_library_identifier=ref.asset_library_identifier or "",
                     relative_asset_identifier=ref.relative_asset_identifier),
                tuple(tex.name if tex and not tex.library else None for tex in textures))


def remember_brush(context, previous):
    current = brush_ref(context)
    if previous and current and previous != current:
        key = uuid4().hex
        _brush_changes[key] = (previous, current)
        context.scene.material_paint_brush_step = key


@bpy.app.handlers.persistent
def history_pre(_unused):
    global _before_history
    ctx = bpy.context
    _before_history = None
    if _brush_changes and getattr(ctx, 'image_paint_object', None):
        _before_history = ctx.scene.material_paint_brush_step, brush_ref(ctx)


@bpy.app.handlers.persistent
def history_post(_unused):
    global _before_history
    if not _before_history:
        return
    old, active = _before_history
    _before_history = None
    ctx = bpy.context
    new = ctx.scene.material_paint_brush_step
    if old == new or not getattr(ctx, 'image_paint_object', None):
        return
    target = None
    if old in _brush_changes and active == _brush_changes[old][1]:
        target = _brush_changes[old][0]
    if new in _brush_changes and active == _brush_changes[new][0]:
        target = _brush_changes[new][1]
    if target and brush_ref(ctx) != target:
        try:
            reference, textures = target
            bpy.ops.brush.asset_activate(**reference)
            brush = ctx.tool_settings.image_paint.brush
            if brush and not brush.library and brush_ref(ctx) and brush_ref(ctx)[0] == reference:
                # Brush IDs survive scene undo while their textures are restored separately.
                for key, texture in zip(('mask_texture', 'texture'), textures):
                    current = getattr(brush, key)
                    if not current or not current.library:
                        setattr(brush, key, bpy.data.textures.get((texture, None)) if texture else None)
        except RuntimeError as exc:
            print("Material Paint: unavailable previous brush", exc)


@bpy.app.handlers.persistent
def reset_history(_unused):
    _brush_changes.clear()


def register(enable):
    handlers = bpy.app.handlers
    if enable:
        bpy.types.Scene.material_paint_brush_step = StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    else:
        del bpy.types.Scene.material_paint_brush_step
        reset_history(None)
    for collection, callback in ((handlers.load_pre, reset_history), (handlers.undo_pre, history_pre),
                                 (handlers.redo_pre, history_pre), (handlers.undo_post, history_post),
                                 (handlers.redo_post, history_post)):
        if enable:
            collection.append(callback)
        else:
            collection.remove(callback)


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
    from . import material_browser
    root = Path(root).resolve()
    data = checked_pack(root, refresh=True)
    libraries = context.preferences.filepaths.asset_libraries
    for library in libraries:
        if not library.use_remote_url and library.path and Path(library.path).resolve() == root:
            if not library.enabled:
                raise ValueError(f"Enable {library.name} in Preferences → File Paths → Asset Libraries")
            material_browser.catalog().add(root, data)
            return library
    name = "Material Paint - " + data['id'].replace('-', ' ').title()
    bpy.ops.preferences.asset_library_add(directory=str(root), name=name[:60])
    library = next((lib for lib in libraries if lib.path and Path(lib.path).resolve() == root), None)
    if library is None:
        raise ValueError("Check the path and existing asset libraries in Preferences")
    material_browser.catalog().add(root, data)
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
        if not accepts(item['kind'], item['type']):
            continue
        if (item['kind'] in {'pattern', 'filter'} and item['type'] != 'NODETREE' and
                item['features'] != ['material-paint-core-v1']):
            continue
        if identifier == "/".join((item['path'], _GROUPS[item['type']], item['title'])):
            return root / item['path'], item
    raise ValueError("Asset changed or unavailable. Refresh the Asset Browser")


def stack_target(context):
    mat = context.object.active_material
    if mat and mat.native_paint.version:
        from .material_graph_paint import native_layer
        return native_layer(mat.native_paint)
    return mat.paint_stack.active if mat else None


def target_label(context, kind, replace, id_type=None):
    """Identify both the affected data and the operation before committing a drop."""
    obj = context.object
    layer = stack_target(context)
    if kind == 'brush' and id_type != 'NODETREE':
        return "Activate paint brush"
    if kind in {'stamp', 'grunge', 'decal', 'brush'}:
        brush = context.tool_settings.image_paint.brush
        if not brush or brush.image_brush_type != 'DRAW':
            raise ValueError("Select a Draw brush to use a brush alpha")
        if kind in {'decal', 'stamp'}:
            return f"Place a {kind} using {brush.name}"
        return "Set mask texture on " + brush.name
    if kind == 'environment':
        return "Preview lighting in the 3D Viewport"
    if kind == 'template':
        if not layer:
            raise ValueError("Select a paint layer before applying an export template")
        return "Set export options on " + obj.active_material.name
    if not obj.data.uv_layers.active:
        raise ValueError("Create a UV map on " + obj.name + " before painting")
    if obj.active_material and obj.active_material.native_paint.version and not replace:
        if not layer:
            raise ValueError("Select a native paint layer before inserting")
        if kind in {'mask', 'generator'}:
            if layer.locked or layer.hidden:
                raise ValueError("Show and unlock the selected native layer")
            return "Attach to " + layer.name
        if id_type == 'NODETREE' or kind == 'filter':
            return "Add above the native stack"
    if kind == 'filter':
        if not layer or obj.active_material.paint_stack.active_index != len(obj.active_material.paint_stack.layers)-1:
            raise ValueError("Select the top paint layer before filtering the visible color")
        return "Add filtered color above " + layer.name
    if kind in {'mask', 'generator'}:
        if not layer:
            raise ValueError("Select a paint layer before attaching this mask")
        group = obj.active_material.paint_stack.groups.get(layer.group)
        if not layer.visible or (group and not group.visible):
            raise ValueError("Show the layer and its group before attaching a mask")
        if all(getattr(layer, 'lock_' + channel) for channel in ('color', 'metallic', 'roughness', 'height')):
            raise ValueError("Unlock a channel on " + layer.name + " before attaching a mask")
        return "Attach to " + layer.name
    if layer and not replace:
        return "Insert above " + layer.name
    if obj.active_material:
        return "Replace " + obj.active_material.name + " on " + obj.name
    return "Create a material on " + obj.name


def apply_material(context, path, item, *, insert, resolution):
    kind = item["kind"]
    if item['type'] == 'NODETREE':
        from .material_publish import apply_graph
        return apply_graph(context, path, item, resolution, insert=insert)
    if kind == 'template':
        from .material_publish import apply_template
        return apply_template(context, path, item)
    if item['features'] == [material_smart.FEATURE]:
        return material_smart.apply(context, path, item, insert=insert, resolution=resolution)
    if item['features'] in (['material-paint-core-v1'], ['material-paint-maps-v1']):
        from .material_shelf_core import apply
        apply(context, path, item, insert=insert, resolution=resolution)
    elif kind == 'smart':
        io.steel_from_item(context, item, insert=insert, resolution=resolution)
    elif kind == 'base':
        from .material_recipe import apply_base
        apply_base(context, **io.base_values(path, item), resolution=resolution,
                   insert=insert)
    elif kind in {'generator', 'mask'}:
        from .material_recipe import apply_wear_mask
        values = io.parameters(item, io.EDGE, ('wear', 'scale', 'seed', 'noise'))
        apply_wear_mask(context, **values)
    else:
        raise ValueError("Preview the lighting in a 3D Viewport")


class MATERIAL_OT_paint_asset(AssetReference, bpy.types.Operator):
    """Apply the asset to the active material, paint layer or brush"""
    bl_idname = "material.paint_asset"
    bl_label = "Use Paint Asset"
    bl_options = {'UNDO'}

    action: EnumProperty(items=[
        ('ASK', "Choose", ""), ('INSERT', "Insert", "Add above the active layer"),
        ('REPLACE', "Replace", "Assign a new material to this slot")],
        options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return bool(getattr(context, 'image_paint_object', None))

    def invoke(self, context, _event):
        try:
            path, item = resolve_asset(context, self)
            kind = item['kind']
            target_label(context, kind, False, item['type'])
            if kind in {'base', 'smart', 'pattern', 'procedural'} and context.object.active_material:
                if not stack_target(context):
                    self.action = 'REPLACE'
                    return context.window_manager.invoke_props_dialog(self, title=item['title'], confirm_text="Replace")
                if kind == 'base' and self.action == 'ASK':
                    self.action = 'INSERT'
                    return context.window_manager.invoke_props_dialog(self, title=item['title'], confirm_text="Apply")
            if kind == 'environment':
                self._preview = io.LightPreview(context, path, item)
                context.workspace.status_text_set("Lighting preview    •    Esc or click to return")
                context.window_manager.modal_handler_add(self)
                return {'RUNNING_MODAL'}
        except (RuntimeError, ValueError, OSError) as exc:
            self.report({'WARNING'}, str(exc))
            return {'CANCELLED'}
        return self.execute(context)

    def draw(self, context):
        layout = self.layout
        if not stack_target(context):
            layout.label(text=target_label(context, 'base', True), icon='INFO')
            layout.label(text="Set up paint layers first to keep the shader.")
            return
        for action in ('INSERT', 'REPLACE'):
            layout.prop_enum(self, 'action', action, text=target_label(context, 'base', action == 'REPLACE'))

    def modal(self, context, event):
        if event.type in {'ESC', 'LEFTMOUSE', 'RIGHTMOUSE', 'RET', 'SPACE', 'Z', 'WINDOW_DEACTIVATE'}:
            self.cancel(context)
            return {'CANCELLED'}
        return {'RUNNING_MODAL'}

    def cancel(self, context):
        if hasattr(self, '_preview'):
            self._preview.restore()
            context.workspace.status_text_set(None)

    def execute(self, context):
        try:
            path, item = resolve_asset(context, self)
            kind = item['kind']
            target_label(context, kind, self.action == 'REPLACE', item['type'])
            insert = bool(stack_target(context))
            mat = context.object.active_material
            resolution = (mat.native_paint.resolution if mat and mat.native_paint.version else
                          mat.paint_stack.resolution if mat else 1024)
            if kind in {'brush', 'grunge', 'stamp', 'decal'}:
                previous = brush_ref(context)
                if item['type'] == 'NODETREE':
                    apply_material(context, path, item, insert=False, resolution=resolution)
                elif kind == 'brush':
                    if 'FINISHED' not in bpy.ops.brush.asset_activate(**self.reference()):
                        return {'CANCELLED'}
                else:
                    io.equip_alpha(context, path, item)
                remember_brush(context, previous)
            else:
                apply_material(context, path, item, insert=insert and self.action != 'REPLACE', resolution=resolution)
            from . import material_browser
            index = material_browser.catalog()
            entry = index.entries.get(str(path.parents[2]) + '/' + item['id'])
            if entry:
                index.used(entry.key)
        except (RuntimeError, ValueError, OSError) as exc:
            self.report({'WARNING'}, str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}


class MATERIAL_OT_paint_asset_drag(AssetReference, bpy.types.Operator):
    """Drop onto the active paint object. Hold Ctrl to replace the material with a base material"""
    bl_idname = "material.paint_asset_drag"
    bl_label = "Drop Paint Asset"
    bl_options = {'INTERNAL'}

    def invoke(self, context, event):
        # A completed click or keyboard activation has no future mouse release.
        if (event.type == 'LEFTMOUSE' and event.value in {'RELEASE', 'CLICK'} or
                event.type in {'RET', 'NUMPAD_ENTER', 'SPACE'}):
            bpy.ops.material.paint_asset('INVOKE_DEFAULT', True, **self.reference())
            return {'FINISHED'}
        try:
            _, self._item = resolve_asset(context, self)
            self._origin = (event.mouse_x, event.mouse_y) if event.type == 'LEFTMOUSE' and event.value == 'PRESS' else None
            self._object = context.object
            self._material = self._object.active_material
            self._layer = getattr(stack_target(context), 'uid', '')
            target_label(context, self._item['kind'], event.ctrl, self._item['type'])
        except (RuntimeError, ValueError, OSError) as exc:
            self.report({'WARNING'}, str(exc))
            return {'CANCELLED'}
        context.window_manager.modal_handler_add(self)
        if self._origin:
            return {'RUNNING_MODAL'}
        context.window.cursor_modal_set('EYEDROPPER')
        return {'RUNNING_MODAL'}

    def over_target(self, context, event):
        from bpy_extras.view3d_utils import region_2d_to_origin_3d, region_2d_to_vector_3d
        area = context.area
        if not area or area.type != 'VIEW_3D' or not getattr(context, 'image_paint_object', None):
            return False
        if (context.object != self._object or context.object.active_material != self._material
                or getattr(stack_target(context), 'uid', '') != self._layer):
            return False
        region = next(r for r in area.regions if r.type == 'WINDOW')
        xy = event.mouse_x - region.x, event.mouse_y - region.y
        if not (0 <= xy[0] < region.width and 0 <= xy[1] < region.height):
            return False
        if self._item['kind'] in {'brush', 'grunge', 'stamp', 'decal', 'environment'}:
            return True
        view = area.spaces.active.region_3d
        origin = region_2d_to_origin_3d(region, view, xy)
        direction = region_2d_to_vector_3d(region, view, xy)
        hit, _, _, face, obj, _ = context.scene.ray_cast(context.evaluated_depsgraph_get(), origin, direction)
        if not hit or obj != self._object:
            return False
        if len(obj.material_slots) <= 1:
            return True
        return 0 <= face < len(obj.data.polygons) and obj.data.polygons[face].material_index == obj.active_material_index

    def modal(self, context, event):
        if event.type in {'ESC', 'RIGHTMOUSE', 'WINDOW_DEACTIVATE'}:
            self.cancel(context)
            return {'CANCELLED'}
        if self._origin:
            x, y = self._origin
            delta = max(abs(event.mouse_x - x), abs(event.mouse_y - y))
            if delta < context.preferences.inputs.drag_threshold_mouse:
                if event.type == 'LEFTMOUSE' and event.value == 'RELEASE':
                    bpy.ops.material.paint_asset('INVOKE_DEFAULT', True, **self.reference())
                    return {'FINISHED'}
                return {'RUNNING_MODAL'}
            self._origin = None
            context.window.cursor_modal_set('EYEDROPPER')
        kind = self._item['kind']
        replace = kind == 'base' and event.ctrl
        valid = self.over_target(context, event)
        if event.type == 'LEFTMOUSE' and event.value == 'RELEASE':
            self.cancel(context)
            if not valid:
                self.report({'WARNING'}, "Drop on the active paint target in the 3D Viewport")
                return {'CANCELLED'}
            action = 'REPLACE' if replace else 'INSERT'
            # The invoked operator owns the single undo step.
            bpy.ops.material.paint_asset('INVOKE_DEFAULT', True, action=action, **self.reference())
            return {'FINISHED'}
        title = self._item['title']
        destination = (target_label(context, kind, replace, self._item['type'])
                       if valid else "Move over the active paint target")
        hint = "    •    Ctrl to replace" if kind == 'base' and self._layer and not replace else ""
        if valid and kind in {'smart', 'generator', 'mask'}:
            hint = "    •    Bake missing maps"
        context.workspace.status_text_set(f"{title}    •    {destination}{hint}    •    Esc to cancel")
        return {'RUNNING_MODAL'}

    def cancel(self, context):
        if not self._origin:
            context.workspace.status_text_set(None)
            context.window.cursor_modal_restore()


class VIEW3D_AST_material_paint(bpy.types.AssetShelf):
    # Popover only, so the existing texture brush shelf stays active.
    bl_space_type = 'EMPTY'
    bl_options = {'STORE_ENABLED_CATALOGS_IN_PREFERENCES'}
    # Popovers activate on mouse press. Delay the action until click or drop.
    bl_activate_operator = "MATERIAL_OT_paint_asset_drag"
    bl_drag_operator = "MATERIAL_OT_paint_asset_drag"

    @classmethod
    def poll(cls, context):
        return bool(getattr(context, 'image_paint_object', None))

    @classmethod
    def asset_poll(cls, asset):
        kind = asset.metadata.get("material_paint_kind")
        if kind in {'pattern', 'filter'} and asset.id_type != 'NODETREE':
            if not asset.metadata.get("material_paint_uid", "").startswith("offline-" + kind + "-"):
                return False
        return asset.owner_asset_library.type == 'CUSTOM' and accepts(kind, asset.id_type)

    @classmethod
    def draw_context_menu(cls, context, asset, layout):
        library = asset.owner_asset_library.user_library
        if not library:
            return
        path = Path(asset.full_library_path).relative_to(library.path).as_posix()
        kind = asset.metadata['material_paint_kind']
        choose = kind == 'base' and stack_target(context)
        for action in (('INSERT', 'REPLACE') if choose else ('INSERT',)):
            try:
                label = target_label(context, kind, action == 'REPLACE', asset.id_type)
            except ValueError as exc:
                layout.label(text=str(exc), icon='INFO')
                return
            op = layout.operator('material.paint_asset', text=label)
            op.asset_library_type = 'CUSTOM'
            op.asset_library_identifier = library.name
            op.relative_asset_identifier = f"{path}/{_GROUPS[asset.id_type]}/{asset.name}"
            op.action = action


class MATERIAL_OT_paint_save_recipe(bpy.types.Operator):
    """Save steel settings in an independent pack, excluding geometry, maps and painted scratches"""
    bl_idname = "material.paint_save_recipe"
    bl_label = "Save Steel Recipe"

    directory: StringProperty(subtype='DIR_PATH')

    def invoke(self, context, _event):
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        try:
            path = save_recipe(context, bpy.path.abspath(self.directory))
        except (OSError, ValueError, RuntimeError) as exc:
            self.report({'WARNING'}, str(exc))
            return {'CANCELLED'}
        self.report({'INFO'}, f"Saved steel recipe in {path.parent.parent.parent}")
        return {'FINISHED'}


def draw_material_shelf(layout, context):
    from . import material_browser
    browser = hasattr(context.window_manager, 'material_browser')
    shelf = not browser or material_browser.has_shelf_assets(context)
    row = layout.row(align=True)
    if shelf:
        picker = row.operator("wm.call_asset_shelf_popover", text="Material Assets", icon='ASSET_MANAGER')
        picker.name = "VIEW3D_AST_material_paint"
    if browser:
        browse = row.operator("wm.call_panel", text="" if shelf else "Material Assets",
                              icon='VIEWZOOM' if shelf else 'ASSET_MANAGER')
        browse.name = "VIEW3D_PT_material_browser"
        browse.keep_open = True
    row.operator("material.paint_library_add", text="", icon='FILE_FOLDER')
    obj = getattr(context, 'image_paint_object', None)
    mat = obj and obj.active_material
    if mat and mat.paint_stack.version == 2:
        from .material_recipe import read_steel
        if read_steel(mat.paint_stack):
            row.operator("material.paint_save_recipe", text="", icon='FILE_TICK')


from . import material_smart

classes = (
    *material_smart.classes,
    MATERIAL_OT_paint_library_add,
    MATERIAL_OT_paint_asset,
    MATERIAL_OT_paint_asset_drag,
    MATERIAL_OT_paint_save_recipe,
    VIEW3D_AST_material_paint,
)
