# SPDX-License-Identifier: GPL-2.0-or-later
"""Browse ready-made materials, stamps, brushes and lights, and use them on the painted model.

The pictures, search and categories are a native asset shelf in a popover. Everything used from it is
copied into the file, so a project never depends on the library.
"""
from contextlib import contextmanager
import json
from pathlib import Path
import tempfile

import bpy
import bpy.utils.previews
from bpy.app.translations import pgettext_rpt as rpt_
from bpy.props import BoolProperty, EnumProperty, FloatProperty, StringProperty

from . import material_pack as packs, paint_images, paint_own, paint_packs, paint_smart, paint_view

# What each kind is stored as. Other kinds need the Designer and stay hidden until it exists.
TYPES = {'base': 'MATERIAL', 'smart': 'MATERIAL', 'mask': 'MATERIAL', 'stamp': 'IMAGE', 'decal': 'IMAGE', 'grunge': 'IMAGE',
         'brush': 'BRUSH', 'environment': 'WORLD'}
GROUPS = {'MATERIAL': ('Material', 'materials'), 'IMAGE': ('Image', 'images'), 'BRUSH': ('Brush', 'brushes'),
          'WORLD': ('World', 'worlds')}
ICONS = {'base': 'MATERIAL', 'smart': 'MATERIAL', 'mask': 'MOD_MASK', 'stamp': 'IMAGE_ALPHA', 'decal': 'IMAGE_DATA', 'grunge': 'TEXTURE',
         'brush': 'BRUSH_DATA', 'environment': 'WORLD'}
MAPS = {'color', 'roughness', 'height'}
# The height maps of a material store this much relief around a middle gray.
RELIEF = .065
SHELF = "VIEW3D_AST_paint_library"
_LIBRARIES = [(item.identifier, item.name, "", item.value) for item in
              bpy.types.AssetWeakReference.bl_rna.properties['asset_library_type'].enum_items]


# Favorites and recent items

_saved = None
_icons = None


def storage():
    return Path(bpy.utils.user_resource('CONFIG')) / 'material_library.json'


def choices():
    """Favorite and recent items as lists of "pack/item"."""
    global _saved
    if _saved is None:
        _saved = dict(favorites=[], recent=[])
        try:
            data = json.loads(storage().read_text(encoding='utf-8'))
            for key in _saved:
                _saved[key] = [value for value in data[key] if isinstance(value, str)]
        except (OSError, ValueError, KeyError, TypeError):
            pass
    return _saved


def save():
    path = storage()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix('.part')
        part.write_text(json.dumps(choices()), encoding='utf-8')
        part.replace(path)
    except OSError:
        pass  # Kept until Gu closes.


def used(key):
    data = choices()
    data['recent'] = [key] + [value for value in data['recent'] if value != key][:11]
    save()


# Finding items

def painted(context):
    obj = context.object
    mat = obj.active_material if obj and obj.type == 'MESH' else None
    return mat if mat and mat.native_paint.version else None


def find(context, key):
    """The library, folder and description of "pack/item"."""
    uid, _, name = key.partition('/')
    for library, root, pack in paint_packs.libraries(context):
        if pack == uid and library.enabled:
            packs._identifier(name)
            path = root / 'assets' / name / 'manifest.json'
            if not path.is_file():
                break
            item = packs.validate_item(packs._load(path), bpy.app.version)
            packs._check(item['id'] == name, "This item is damaged. Repair its pack")
            return library, root, item
    raise ValueError("This item is not in the library anymore")


def reference_key(library_name, identifier):
    """Turn what the shelf sends into "pack/item"."""
    parts = identifier.replace('\\', '/').split('/')
    for library, _, uid in paint_packs.libraries(bpy.context):
        if library.name == library_name and len(parts) >= 3 and parts[0] == 'assets':
            return uid + '/' + parts[1]
    raise ValueError("This item is not in the library anymore")


@contextmanager
def loaded(root, item):
    """A temporary copy of the asset. Everything that came with it is removed again."""
    try:
        packs._record(root, item)
    except (ValueError, OSError):
        raise ValueError("This item is damaged. Repair its pack") from None
    collection = GROUPS[item['type']][1]
    before = set(bpy.data.user_map())
    with bpy.data.libraries.load(str(root / item['path']), assets_only=True) as (source, target):
        if item['title'] not in getattr(source, collection):
            raise ValueError("This item is damaged. Repair its pack")
        setattr(target, collection, [item['title']])
    created = set(bpy.data.user_map()) - before
    try:
        yield getattr(target, collection)[0]
    finally:
        bpy.data.batch_remove(ids=[block for block in created if block in set(bpy.data.user_map())])


# Using items

def tried(stack):
    """The selected layer, if it is a library material that was not masked or changed yet.

    Another material would hide it completely, so a click swaps it instead of piling up layers.
    """
    layer = selected_layer(stack)
    if not layer or layer.kind != 'LAYER' or not layer.fill or layer.locked or layer.hidden or layer.opacity < 1:
        return None
    parts = [entry for entry in stack.entries if entry.parent_uid == layer.uid]
    effects = [entry for entry in parts if entry.kind == 'EFFECT']
    if any(entry.kind not in {'EFFECT', 'CHANNEL'} for entry in parts) or \
            {entry.role for entry in effects} != {role + '.UV_FILL' for role in MAPS} or len(effects) != len(MAPS):
        return None
    images = [paint_images.image_entry(stack, entry) for entry in effects]
    return layer if all(entry and entry.image and entry.image.get("gu_library") for entry in images) else None


def selected_layer(stack):
    layer = stack.entries.get(stack.active_uid)
    while layer and layer.kind not in {'LAYER', 'GROUP'}:
        layer = stack.entries.get(layer.parent_uid)
    return layer


def set_metallic(stack, layer, value):
    for entry in stack.entries:
        if entry.parent_uid == layer and entry.kind == 'CHANNEL':
            entry.locked = False
            if entry.role == 'metallic':
                entry.value = (value,)*3 + (1,)


def insert_material(context, root, item, *, swap=False):
    """Show the maps of the material in a fill layer above the selected one. Swap keeps the placement."""
    import numpy as np
    mat = painted(context)
    stack = mat.native_paint
    if stack.locked:
        raise ValueError("Unlock the material first")
    known = {entry.uid for entry in stack.entries}
    stored = []
    try:
        with loaded(root, item) as source:
            maps = {node.label: node.image for node in source.node_tree.nodes if node.type == 'TEX_IMAGE'}
            if set(maps) != MAPS or not all(image and image.packed_file for image in maps.values()):
                raise ValueError("This item is damaged. Repair its pack")
            images = {}
            for role in ('color', 'roughness'):
                images[role] = paint_images.stored_image(maps[role], data=role != 'color')
                stored.append(images[role])
            height = maps['height']
            pixels = np.empty(len(height.pixels), np.float32)
            height.pixels.foreach_get(pixels)
            pixels = pixels.reshape(-1, height.channels)
            values = np.ones((len(pixels), 4), np.float32)
            values[:, :3] = (pixels[:, :1]*2-1)*RELIEF
            images['height'] = bpy.data.images.new(
                item['title'], *height.size, alpha=True, float_buffer=True, is_data=True)
            stored.append(images['height'])
            images['height'].pixels.foreach_set(values.ravel())
            images['height'].update()
            images['height'].pack()
            metallic = source.metallic
        for role, image in images.items():
            image.name = f"{item['title']} {role.title()}"
            image.use_fake_user = False
            image.asset_clear()
            image["gu_library"] = item['id']
        selected = selected_layer(stack)
        if swap and (old := tried(stack)):
            layer = old.uid
            for role, image in images.items():
                effect = next(entry for entry in stack.entries
                              if entry.parent_uid == layer and entry.role == role + '.UV_FILL')
                paint_images.replace_image(mat, effect, image)
            bpy.ops.paint.native_layer('EXEC_DEFAULT', False, action='RENAME', uid=layer, name=item['title'][:63])
            set_metallic(stack, layer, metallic)
            bpy.ops.paint.native_layer('EXEC_DEFAULT', False, action='SELECT', uid=layer)
            return layer
        bpy.ops.paint.native_layer('EXEC_DEFAULT', False, action='FILL', name=item['title'][:63],
                                   uid=selected.uid if selected and selected.kind == 'GROUP' else "")
        layer = next(entry.uid for entry in stack.entries if entry.kind == 'LAYER' and entry.uid not in known)
        for role, image in images.items():
            paint_images.add_image(stack, layer, 'CHANNEL', role, image)
        set_metallic(stack, layer, metallic)
        bpy.ops.paint.native_layer('EXEC_DEFAULT', False, action='SELECT', uid=layer)
        if mat.get("_gu_native_live_v1"):
            # The height channel needs a normal map in the shader.
            bpy.ops.paint.native_publish(live=True)
    except Exception:
        for uid in reversed([entry.uid for entry in stack.entries if entry.uid not in known]):
            stack.remove(stack.entries[uid])
        for image in stored:
            if not image.users:
                bpy.data.images.remove(image)
        raise
    return layer


def equip(context, root, item):
    """Put a stamp, decal or surface texture on a copy of the draw brush."""
    paint = context.tool_settings.image_paint
    brush = paint.brush
    if not brush or brush.image_brush_type != 'DRAW':
        raise ValueError("Choose a brush that paints first")
    kind = item['kind']
    with loaded(root, item) as source:
        image = source.copy()
        image.asset_clear()
        image.use_fake_user = False
        if not image.packed_file:
            image.pack()
    texture = bpy.data.textures.new(item['title'], type='IMAGE')
    texture.image = image
    texture.use_alpha = kind == 'decal'
    texture.extension = 'REPEAT' if kind == 'grunge' else 'CLIP'
    # Keep the name and stroke of the brush that the first stamp was put on.
    name = brush.get("paint_stamp_brush", brush.name)
    method = brush.get("paint_stamp_method", brush.stroke_method)
    shared = bool(brush.get("paint_stamp_shared_color", brush.use_unified_color))
    color = tuple(brush.get("paint_stamp_color", brush.color))
    local = brush.copy()
    try:
        local.name = f"{name}, {item['title']}"
        if not local.asset_data:
            local.asset_mark()
        local["paint_stamp_brush"], local["paint_stamp_method"] = name, method
        local["paint_stamp_shared_color"], local["paint_stamp_color"] = shared, color
        # A decal has colors of its own, which the brush color would tint.
        local.use_unified_color = shared and kind != 'decal'
        local.color = (1, 1, 1) if kind == 'decal' else color
        local.texture = texture if kind == 'decal' else None
        local.mask_texture = None if kind == 'decal' else texture
        local.stroke_method = method if kind == 'grunge' else 'ANCHORED'
        if kind == 'decal':
            local.texture_slot.map_mode = 'VIEW_PLANE'
        else:
            local.mask_texture_slot.mask_map_mode = 'TILED' if kind == 'grunge' else 'VIEW_PLANE'
        if 'FINISHED' not in bpy.ops.brush.asset_activate(
                asset_library_type='LOCAL', relative_asset_identifier='Brush/' + local.name):
            raise ValueError("Could not use this on the brush")
    except Exception:
        bpy.data.brushes.remove(local)
        bpy.data.textures.remove(texture)
        bpy.data.images.remove(image)
        raise
    return local


def light(context, root, item):
    """Light the viewport with this environment. The scene and its renders stay the same."""
    space = paint_view.viewport(context)
    if not space:
        raise ValueError("Open a 3D Viewport first")
    lights = context.preferences.studio_lights
    name = "gu_" + "".join(c if c.isalnum() or c in " -" else "_" for c in item['title'])
    found = next((entry for entry in lights if Path(entry.name).stem == name), None)
    if not found:
        with loaded(root, item) as world:
            image = next((node.image for node in world.node_tree.nodes
                          if node.type == 'TEX_ENVIRONMENT' and node.image and node.image.packed_file), None)
            suffix = {'HDR': '.hdr', 'OPEN_EXR': '.exr', 'PNG': '.png'}.get(image.file_format) if image else None
            if not suffix:
                raise ValueError("This item is damaged. Repair its pack")
            path = Path(bpy.app.tempdir) / (name + suffix)
            path.write_bytes(image.packed_file.data)
        found = lights.load(str(path), 'WORLD')
        if not found:
            raise ValueError("Could not load this light")
    paint_view.use_light(space, found.name)


def use(context, key, *, add=False):
    """Use one item of the library on the painted material. Return what happened."""
    library, root, item = find(context, key)
    kind, title = item['kind'], item['title']
    if TYPES.get(kind) != item['type']:
        raise ValueError("This item needs the Material Designer, which is not available yet")
    if kind == 'base':
        before = None if add else tried(painted(context).native_paint)
        insert_material(context, root, item, swap=bool(before))
        message = rpt_("Swapped the material for {:s}. Drag it in to add another layer") if before else \
            rpt_("Added {:s} as a layer")
    elif kind == 'smart':
        before = None if add else replaceable(painted(context))
        with loaded(root, item) as source:
            paint_smart.insert(context, painted(context), source, key, item['version'], swap=before or "")
        message = rpt_("Swapped the material for {:s}. Drag it in to add another one") if before else \
            rpt_("Added {:s}. Open the group to change its layers")
    elif kind == 'mask':
        with loaded(root, item) as source:
            paint_smart.insert_mask(context, painted(context), source)
        message = rpt_("Added the mask {:s}")
    elif kind == 'environment':
        light(context, root, item)
        message = rpt_("The viewport is lit by {:s}. Renders do not change")
    elif kind == 'brush':
        if 'FINISHED' not in bpy.ops.brush.asset_activate(
                asset_library_type='CUSTOM', asset_library_identifier=library.name,
                relative_asset_identifier=f"{item['path']}/Brush/{title}"):
            raise ValueError("Could not use this brush")
        message = rpt_("Painting with {:s}")
    else:
        equip(context, root, item)
        message = rpt_("Painting with {:s}") if kind == 'grunge' else rpt_("Click and drag to place {:s}")
    used(key)
    return message.format(title)


def replaceable(mat):
    """Smart material of the selected layer that was not changed yet, so that another can be tried."""
    uid = paint_own.used_group(mat)
    entry = mat.native_paint.entries.get(uid)
    return uid if entry and not entry.hidden and paint_smart.untouched(mat, uid) else None


def swappable(context, kind):
    """The layer or group that a click replaces."""
    mat = painted(context)
    if kind == 'base':
        return tried(mat.native_paint)
    if kind == 'smart' and (uid := replaceable(mat)):
        return mat.native_paint.entries[uid]
    return None


def destination(context, kind, *, add=False):
    """What using an item of this kind will change, in words."""
    if kind in {'base', 'smart'}:
        stack = painted(context).native_paint
        if not add and (layer := swappable(context, kind)):
            return rpt_("Swap with {:s}").format(layer.name)
        layer = selected_layer(stack)
        if layer and layer.kind == 'GROUP':
            return rpt_("Add inside {:s}").format(layer.name)
        return rpt_("Add above {:s}").format(layer.name) if layer else rpt_("Add as a layer")
    if kind == 'mask':
        layer = selected_layer(painted(context).native_paint)
        return rpt_("Mask {:s}").format(layer.name) if layer else rpt_("Mask the selected layer")
    return {'environment': rpt_("Light the viewport"), 'brush': rpt_("Paint with this brush"),
            'decal': rpt_("Place with the brush"), 'stamp': rpt_("Place with the brush"),
            'grunge': rpt_("Paint with this texture")}.get(kind, "")


class LibraryItem:
    """The shelf sends a reference to the asset. Other buttons send the key."""
    asset_library_type: EnumProperty(items=_LIBRARIES, options={'HIDDEN', 'SKIP_SAVE'})
    asset_library_identifier: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    relative_asset_identifier: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    key: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})

    def resolve(self):
        return self.key or reference_key(self.asset_library_identifier, self.relative_asset_identifier)

    @classmethod
    def poll(cls, context):
        if not painted(context):
            cls.poll_message_set("Start painting this material first")
            return False
        return True


class MATERIAL_OT_library_use(LibraryItem, bpy.types.Operator):
    """Use this on the painted material"""
    bl_idname = "material.library_use"
    bl_label = "Use from Library"
    bl_options = {'UNDO'}

    add: BoolProperty(name="Add Layer", description="Always add a new layer", options={'HIDDEN', 'SKIP_SAVE'})

    def execute(self, context):
        try:
            message = use(context, self.resolve(), add=self.add)
        except (RuntimeError, ValueError, OSError, MemoryError) as error:
            self.report({'WARNING'}, str(error).removeprefix("Error: ").strip())
            return {'CANCELLED'}
        self.report({'INFO'}, message)
        paint_packs.redraw(context)
        return {'FINISHED'}


class MATERIAL_OT_library_drag(LibraryItem, bpy.types.Operator):
    """Click to use this, or drag it onto the model"""
    bl_idname = "material.library_drag"
    bl_label = "Use or Drop from Library"
    bl_options = {'INTERNAL'}

    def invoke(self, context, event):
        try:
            self.item_key = self.resolve()
            self.item = find(context, self.item_key)[2]
        except (ValueError, OSError) as error:
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}
        # The shelf calls this when the button goes down. Wait to see if it becomes a drag.
        if event.type != 'LEFTMOUSE' or event.value != 'PRESS':
            if event.type != 'MOUSEMOVE':
                return self.apply()
            self.origin = None
        else:
            self.origin = event.mouse_x, event.mouse_y
        self.owner = context.object, context.object.active_material
        context.window_manager.modal_handler_add(self)
        if not self.origin:
            context.window.cursor_modal_set('EYEDROPPER')
        return {'RUNNING_MODAL'}

    def apply(self, *, add=False):
        # The called operator makes the single undo step.
        bpy.ops.material.library_use('INVOKE_DEFAULT', True, key=self.item_key, add=add)
        return {'FINISHED'}

    def over_model(self, context, event):
        """True when the mouse is over the painted model in any viewport."""
        from bpy_extras.view3d_utils import region_2d_to_origin_3d, region_2d_to_vector_3d
        obj, mat = self.owner
        if context.object != obj or obj.active_material != mat:
            return False
        for area in context.screen.areas:
            if area.type != 'VIEW_3D' or not (area.x <= event.mouse_x < area.x+area.width and
                                              area.y <= event.mouse_y < area.y+area.height):
                continue
            region = next(r for r in area.regions if r.type == 'WINDOW')
            if self.item['kind'] not in {'base', 'smart', 'mask'}:
                return True
            view = area.spaces.active.region_3d
            xy = event.mouse_x-region.x, event.mouse_y-region.y
            hit, _, _, _, found, _ = context.scene.ray_cast(
                context.evaluated_depsgraph_get(), region_2d_to_origin_3d(region, view, xy),
                region_2d_to_vector_3d(region, view, xy))
            return hit and found.original == obj
        return False

    def modal(self, context, event):
        if event.type in {'ESC', 'RIGHTMOUSE', 'WINDOW_DEACTIVATE'}:
            self.cancel(context)
            return {'CANCELLED'}
        released = event.type == 'LEFTMOUSE' and event.value == 'RELEASE'
        if self.origin:
            moved = max(abs(event.mouse_x-self.origin[0]), abs(event.mouse_y-self.origin[1]))
            if moved < context.preferences.inputs.drag_threshold_mouse:
                return self.apply() if released else {'RUNNING_MODAL'}
            self.origin = None
            context.window.cursor_modal_set('EYEDROPPER')
        valid = self.over_model(context, event)
        if released:
            self.cancel(context)
            if valid:
                return self.apply(add=True)
            self.report({'INFO'}, "Drop it on the model that you are painting")
            return {'CANCELLED'}
        target = destination(context, self.item['kind'], add=True) if valid else rpt_("Drop it on the model")
        context.workspace.status_text_set(f"{self.item['title']}   {target}   " + rpt_("Esc to cancel"))
        return {'RUNNING_MODAL'}

    def cancel(self, context):
        if not self.origin:
            context.workspace.status_text_set(None)
            context.window.cursor_modal_restore()


class MATERIAL_OT_library_favorite(LibraryItem, bpy.types.Operator):
    bl_idname = "material.library_favorite"
    bl_label = "Favorite"
    bl_description = "Keep this item at the top of the Material Library section, or remove it from there"
    bl_options = {'INTERNAL'}

    def execute(self, context):
        try:
            key = self.resolve()
        except ValueError as error:
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}
        favorites = choices()['favorites']
        if key in favorites:
            favorites.remove(key)
        else:
            favorites.append(key)
        save()
        paint_packs.redraw(context)
        return {'FINISHED'}


class VIEW3D_AST_paint_library(bpy.types.AssetShelf):
    # Only used in a popover, which ignores the type. An empty type would let this take the place of
    # the brush shelf in the viewport, so name an editor that has no shelf.
    bl_space_type = 'PREFERENCES'
    bl_options = {'STORE_ENABLED_CATALOGS_IN_PREFERENCES'}
    bl_activate_operator = "MATERIAL_OT_library_drag"
    bl_drag_operator = "MATERIAL_OT_library_drag"
    bl_default_preview_size = 96

    @classmethod
    def poll(cls, context):
        return painted(context) is not None

    @classmethod
    def asset_poll(cls, asset):
        return (asset.owner_asset_library.type == 'CUSTOM' and
                TYPES.get(asset.metadata.get("material_paint_kind")) == asset.id_type)

    @classmethod
    def draw_context_menu(cls, context, asset, layout):
        library = asset.owner_asset_library.user_library
        if not library:
            return
        path = Path(asset.full_library_path).relative_to(library.path).as_posix()
        try:
            key = reference_key(library.name, path + '/')
        except ValueError:
            return
        kind = asset.metadata['material_paint_kind']
        layout.operator("material.library_use", text=destination(context, kind), translate=False).key = key
        if swappable(context, kind):
            op = layout.operator("material.library_use", text=destination(context, kind, add=True), translate=False)
            op.key, op.add = key, True
        favorite = key in choices()['favorites']
        layout.operator("material.library_favorite", icon='SOLO_ON' if favorite else 'SOLO_OFF',
                        text="Remove from Favorites" if favorite else "Add to Favorites").key = key
        if paint_own.is_own(Path(library.path)):
            layout.separator()
            layout.operator("material.library_discard", icon='TRASH').key = key


# Panel

_items = {}


def cached(context, key):
    """Title, kind and picture of an item for the panel, or None when its pack is gone."""
    root = next((root for library, root, uid in paint_packs.libraries(context)
                 if library.enabled and uid == key.partition('/')[0]), None)
    if not root:
        return None
    if (root, key) not in _items:
        try:
            item = find(context, key)[2]
            _items[root, key] = item['title'], item['kind'], (root / item['path']).with_name('detail.png')
            _versions[key] = item['version']
        except (ValueError, OSError):
            _items[root, key] = None
    return _items[root, key]


_versions = {}


def version(context, key):
    """Newest version of an item, or None when it is not available."""
    return _versions.get(key) if cached(context, key) else None


def forget_pictures():
    """Read items and pictures again after the personal library changed."""
    global _icons
    _items.clear()
    _versions.clear()
    if _icons is not None:
        bpy.utils.previews.remove(_icons)
        _icons = None


def picture(key, path):
    global _icons
    if bpy.app.background:
        return 0
    if _icons is None:
        _icons = bpy.utils.previews.new()
    if key not in _icons:
        try:
            _icons.load(key, str(path), 'IMAGE')
        except (KeyError, RuntimeError):
            return 0
    return _icons[key].icon_id


def draw_items(layout, context, label, keys):
    found = [(key, item) for key in keys if (item := cached(context, key)) and TYPES.get(item[1])]
    if not found:
        return
    layout.label(text=label)
    grid = layout.grid_flow(row_major=True, columns=3, even_columns=True, even_rows=True, align=False)
    favorites = choices()['favorites']
    for key, (title, kind, path) in found:
        cell = grid.box().column(align=True)
        icon = picture(key, path)
        if icon:
            cell.template_icon(icon_value=icon, scale=4)
        row = cell.row(align=True)
        row.operator("material.library_use", text=title, icon='NONE' if icon else ICONS[kind],
                     translate=False).key = key
        row.operator("material.library_favorite", text="",
                     icon='SOLO_ON' if key in favorites else 'SOLO_OFF').key = key


def draw_save(layout, context):
    layer = selected_layer(painted(context).native_paint)
    row = layout.row(align=True)
    if layer:
        row.operator("material.library_save", text=rpt_("Save {:s} for Reuse...").format(layer.name),
                     icon='FILE_TICK', translate=False).kind = 'smart'
    if context.mode == 'PAINT_TEXTURE':
        row.operator("material.library_save_brush", text="Save Brush...", icon='BRUSH_DATA')


def draw_library(layout, context):
    """Favorites and recent items first, and the packs in a section of their own."""
    if not paint_packs.libraries(context):
        paint_packs.draw_packs(layout, context)
        draw_save(layout, context)
        return
    row = layout.row()
    row.scale_y = 1.3
    row.operator("wm.call_asset_shelf_popover", text="Browse Materials", icon='ASSET_MANAGER').name = SHELF
    data = choices()
    draw_save(layout, context)
    draw_items(layout, context, "Favorites", data['favorites'])
    recent = [key for key in data['recent'] if key not in data['favorites']][:6]
    draw_items(layout, context, "Recent", recent)
    if not data['favorites'] and not recent:
        layout.label_multiline(text="Click a picture to use it, or drag it onto the model", icon='INFO')
    head, body = layout.panel("gu_native_packs", default_closed=True)
    head.label(text="Packs")
    if body:
        paint_packs.draw_packs(body, context)


# One size for all maps of a layer

def layer_images(stack):
    """Image fills of the selected layer that share one placement."""
    layer = stack.entries.get(stack.active_uid)
    while layer and layer.kind != 'LAYER':
        layer = stack.entries.get(layer.parent_uid)
    if not layer or layer.locked:
        return []
    return [entry for entry in stack.entries if entry.parent_uid == layer.uid and entry.kind == 'EFFECT'
            and entry.role.endswith('.UV_FILL') and entry.role != 'MASK.UV_FILL']


def get_tiles(self):
    images = layer_images(self.native_paint)
    return images[0].value[0] if images else 1


def set_tiles(self, value):
    for effect in layer_images(self.native_paint):
        # Keep the proportions when the two directions differ.
        effect.value[1] = effect.value[1]*value/effect.value[0] if effect.value[0] else value
        effect.value[0] = value


def draw_placement(layout, mat):
    """Shown when a layer has several images, such as the maps of a library material."""
    stack = mat.native_paint
    images = layer_images(stack)
    if len(images) < 2:
        return
    source = paint_images.image_entry(stack, images[0])
    layout.prop(mat, "paint_image_repeat")
    row = layout.row(align=True)
    for value, mapping, text in ((0, 'UV', "UV"), (2, 'OBJECT', "From Above"), (3, 'TRIPLANAR', "Box")):
        op = row.operator("material.library_mapping", text=text, depress=bool(source and source.value[2] == value))
        op.mapping = mapping


class MATERIAL_OT_library_mapping(bpy.types.Operator):
    """Choose how all images of this layer are placed on the model"""
    bl_idname = "material.library_mapping"
    bl_label = "Layer Mapping"
    bl_options = {'UNDO'}

    mapping: EnumProperty(items=[('UV', "UV", ""), ('OBJECT', "From Above", ""), ('TRIPLANAR', "Box", "")],
                          options={'SKIP_SAVE'})

    @classmethod
    def description(cls, _context, properties):
        return paint_images.DESCRIPTIONS[properties.mapping]

    def execute(self, context):
        mat = painted(context)
        for uid in [entry.uid for entry in layer_images(mat.native_paint)] if mat else ():
            try:
                bpy.ops.material.native_image_mapping('EXEC_DEFAULT', False, uid=uid, mapping=self.mapping)
            except RuntimeError as error:
                self.report({'WARNING'}, str(error).removeprefix("Error: ").strip())
                return {'CANCELLED'}
        return {'FINISHED'}


def register():
    bpy.types.Material.paint_image_repeat = FloatProperty(
        name="Repeat", description="How often the images of this layer repeat. Higher values make the details smaller",
        min=.01, soft_min=.25, soft_max=16, max=1000, precision=2, get=get_tiles, set=set_tiles,
        options={'SKIP_SAVE'})


def unregister():
    global _icons
    del bpy.types.Material.paint_image_repeat
    if _icons is not None:
        bpy.utils.previews.remove(_icons)
        _icons = None


classes = (MATERIAL_OT_library_use, MATERIAL_OT_library_drag, MATERIAL_OT_library_favorite,
           MATERIAL_OT_library_mapping, VIEW3D_AST_paint_library)
