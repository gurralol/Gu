# SPDX-License-Identifier: GPL-2.0-or-later
"""Favorite brushes, saved colors and the brush target for the texture paint context menu."""
import json
import os
from pathlib import Path

import bpy
from bpy.props import EnumProperty, FloatProperty

MAX_BRUSHES = 12
_STYLIZED = "brushes/blendphys_stylized.blend/Brush/"
_TEXTURE = "brushes/essentials_brushes-mesh_texture.blend/Brush/"
DEFAULTS = tuple(('ESSENTIALS', "", path) for path in (
    _STYLIZED + "Gouache", _STYLIZED + "Oil Paint", _STYLIZED + "Flat Bristle", _STYLIZED + "Dry Brush",
    _STYLIZED + "Tapered Ink", _STYLIZED + "Soft Glaze", _STYLIZED + "Textured Smudge", _STYLIZED + "Edge Highlight",
    _TEXTURE + "Paint Hard", _TEXTURE + "Paint Soft", _TEXTURE + "Fill", _TEXTURE + "Erase Soft",
))

_favorites = None


def _config(create=False):
    folder = bpy.utils.user_resource('CONFIG', create=create)
    return Path(folder) / "paint_favorites.json" if folder else None


def favorites():
    """Brush assets in a fixed order, so each keeps its place in the menu."""
    global _favorites
    if _favorites is None:
        _favorites = list(DEFAULTS)
        path = None if bpy.app.factory_startup else _config()
        if path and path.is_file():
            try:
                items = json.loads(path.read_text(encoding='utf-8'))
                if all(len(item) == 3 and all(isinstance(value, str) for value in item) for item in items):
                    _favorites = [tuple(item) for item in items[:MAX_BRUSHES]]
            except (OSError, TypeError, ValueError) as error:
                print("Cannot read favorite brushes:", error)
    return _favorites


def _store():
    if bpy.app.factory_startup:
        return
    path = _config(create=True)
    if not path:
        raise OSError("No user configuration folder")
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(_favorites, indent=1), encoding='utf-8')
    os.replace(temporary, path)


def active_brush(context):
    """Identify the active brush asset like an entry in the favorites."""
    ref = context.tool_settings.image_paint.brush_asset_reference
    if not ref or not ref.relative_asset_identifier:
        return None
    return (ref.asset_library_type, ref.asset_library_identifier or "",
            ref.relative_asset_identifier.replace("\\", "/"))


class PAINT_OT_favorite_brush(bpy.types.Operator):
    """Keep this brush in the right-click menu, or take it out"""
    bl_idname = "paint.favorite_brush"
    bl_label = "Favorite Brush"
    bl_options = {'INTERNAL'}

    @classmethod
    def poll(cls, context):
        return active_brush(context) is not None

    def execute(self, context):
        items, brush = favorites(), active_brush(context)
        if brush in items:
            items.remove(brush)
        elif len(items) == MAX_BRUSHES:
            self.report({'WARNING'}, f"The menu holds {MAX_BRUSHES} favorites. Remove one first")
            return {'CANCELLED'}
        else:
            items.append(brush)
        try:
            _store()
        except OSError as error:
            self.report({'WARNING'}, f"Favorites last until you close Gu: {error}")
        return {'FINISHED'}


class PAINT_OT_save_color(bpy.types.Operator):
    """Add the brush color to the palette, creating a palette the first time"""
    bl_idname = "paint.save_color"
    bl_label = "Save Color"
    bl_options = {'UNDO', 'INTERNAL'}

    @classmethod
    def poll(cls, context):
        settings = context.tool_settings.image_paint
        return settings.brush and (not settings.palette or settings.palette.is_editable)

    def execute(self, context):
        settings = context.tool_settings.image_paint
        owner = settings.unified_paint_settings if settings.brush.use_unified_color else settings.brush
        if not settings.palette:
            settings.palette = bpy.data.palettes.new("Paint Colors")
        colors = settings.palette.colors
        color = next((c for c in colors if all(abs(a - b) < 1e-4 for a, b in zip(c.color, owner.color))), None)
        if not color:
            color = colors.new()
            color.color = owner.color
        colors.active = color
        return {'FINISHED'}


class PAINT_OT_pick_value(bpy.types.Operator):
    """Paint with this value"""
    bl_idname = "paint.pick_value"
    bl_label = "Use Value"
    bl_options = {'INTERNAL'}
    value: FloatProperty(min=0, max=1, options={'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return context.object and context.object.active_material

    def execute(self, context):
        context.object.active_material.paint_value = self.value
        return {'FINISHED'}


# Scene linear color, roughness, metallic and height, where 0.5 is flat.
PRESETS = {
    'WOOD': ("Warm Wood", (.34, .135, .046), .62, 0, .54),
    'LEATHER': ("Worn Leather", (.16, .052, .022), .48, 0, .52),
    'BRASS': ("Brushed Brass", (.87, .55, .19), .32, 1, .56),
    'STEEL': ("Cool Steel", (.5, .56, .65), .23, 1, .51),
    'CERAMIC': ("Glazed Ceramic", (.08, .42, .37), .16, 0, .57),
    'STONE': ("Chipped Stone", (.31, .29, .26), .89, 0, .4),
}


class PAINT_OT_channel_preset(bpy.types.Operator):
    """Load a color, roughness, metallic and height to paint together"""
    bl_idname = "paint.channel_preset"
    bl_label = "Material Preset"
    bl_options = {'INTERNAL'}
    preset: EnumProperty(name="Preset", items=[(key, values[0], "") for key, values in PRESETS.items()])

    @classmethod
    def poll(cls, context):
        return context.tool_settings.image_paint.brush

    def execute(self, context):
        settings = context.tool_settings.image_paint
        owner = settings.unified_paint_settings if settings.brush.use_unified_color else settings.brush
        channels = settings.channels
        channels.use_channels = True
        _, owner.color, channels.roughness, channels.metallic, channels.height = PRESETS[self.preset]
        channels.use_color = channels.use_roughness = channels.use_metallic = True
        return {'FINISHED'}


def paints_channels(context):
    """True when one stroke covers several channels instead of the active canvas alone."""
    settings = context.tool_settings.image_paint
    return (settings.channels.use_channels and settings.brush
            and settings.brush.image_brush_type not in {'CLONE', 'MASK'})


def brush_target(context):
    """Return what the next stroke changes as (kind, name).

    The kind is COLOR, VALUE, HEIGHT, CHANNELS, MASK or NONE. The name is empty outside native paint layers.
    """
    from .material_native import BUILTIN
    obj = context.object
    mat = obj and obj.active_material
    stack = mat.native_paint if mat and mat.native_paint.version else None
    space = context.space_data
    if space and space.type == 'IMAGE_EDITOR':
        # A pinned or separately chosen image receives the stroke, not the active canvas.
        entry = stack and space.image and next((e for e in stack.entries if e.image == space.image), None)
        if not entry:
            return 'COLOR', ""
    elif not stack or context.tool_settings.image_paint.mode == 'IMAGE':
        return 'COLOR', ""
    else:
        entry = stack.entries.get(stack.active_uid)
    if not entry or entry.kind not in {'MASK', 'TARGET'} or not entry.image:
        return 'NONE', entry.name if entry else ""
    parent = stack.entries.get(entry.parent_uid)
    layer = parent
    while layer and layer.kind != 'LAYER':
        layer = stack.entries.get(layer.parent_uid)
    prefix = f"{layer.name} · " if layer else ""
    if entry.kind == 'MASK':
        return 'MASK', prefix + "Mask"
    if paints_channels(context) and entry == stack.entries.get(stack.active_uid):
        return 'CHANNELS', prefix + "Several Channels"
    role = parent.role if parent else 'color'
    desc = BUILTIN.get('normal' if role == 'tangent_normal' else role)
    kind = ('HEIGHT' if role == 'height' else
            'VALUE' if role in {'roughness', 'metallic'} or desc and desc.components == 1 else 'COLOR')
    return kind, prefix + (desc.label if desc else role.title())


classes = (
    PAINT_OT_favorite_brush,
    PAINT_OT_save_color,
    PAINT_OT_pick_value,
    PAINT_OT_channel_preset,
)
