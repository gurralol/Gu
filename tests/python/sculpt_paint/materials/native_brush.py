# SPDX-License-Identifier: GPL-2.0-or-later
"""Shared brush setup for native painting checks."""
from pathlib import Path
import sys
import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "stylized"))
from assets_test import activate
from strokes import paint, pixels, samples, set_view3d_context_override


def view():
    ctx = bpy.context.copy()
    set_view3d_context_override(ctx)
    return ctx


def equip_image(context, image, item):
    brush = context.tool_settings.image_paint.brush
    texture = bpy.data.textures.new(item['title'], type='IMAGE')
    texture.image = image
    decal = item['kind'] == 'decal'
    anchor = item['kind'] in {'stamp', 'decal'}
    texture.use_alpha = decal
    texture.extension = 'CLIP' if anchor else 'REPEAT'
    local = None
    try:
        # A stamp must not inherit pigment from the previous decal. Remember the
        # Draw brush's stroke method across repeated placements and undo steps.
        prior = brush.get("paint_anchor_method")
        if prior not in brush.bl_rna.properties['stroke_method'].enum_items.keys():
            prior = None
        if brush.library or anchor or prior:
            local = brush.copy()
            name = brush.get("paint_anchor_source", brush.name) if prior else brush.name
            local.name = f"{name} · {item['title']}"
            if not local.asset_data:
                local.asset_mark()
            if anchor:
                local["paint_anchor_method"] = prior or brush.stroke_method
                local["paint_anchor_source"] = name
                local.stroke_method = 'ANCHORED'
            elif prior:
                local.stroke_method = prior
                del local["paint_anchor_method"]
                if "paint_anchor_source" in local:
                    del local["paint_anchor_source"]
            if decal:
                local.texture = texture
                local.texture_slot.map_mode = 'VIEW_PLANE'
                local.mask_texture = None
            else:
                if anchor or prior:
                    local.texture = None
                local.mask_texture = texture
                if anchor:
                    local.mask_texture_slot.mask_map_mode = 'VIEW_PLANE'
            bpy.ops.brush.asset_activate(asset_library_type='LOCAL', relative_asset_identifier='Brush/' + local.name)
        else:
            brush.mask_texture = texture
        chosen = context.tool_settings.image_paint.brush
        if (chosen.texture if decal else chosen.mask_texture) != texture:
            raise ValueError("Select an editable Draw brush before adding an alpha")
    except Exception:
        if local:
            bpy.data.brushes.remove(local)
        bpy.data.textures.remove(texture)
        bpy.data.images.remove(image)
        raise
