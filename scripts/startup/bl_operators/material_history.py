# SPDX-License-Identifier: GPL-2.0-or-later
"""Paint history belongs to a canvas. A mask and the layer it covers have separate originals."""
import hashlib
import bpy
from .paint_stack import layer_canvas, new_canvas, tile_buffer, tile_numbers
from .material_stack_v2 import binding_error

KEY = "_gu_history"
VERSION = 1


def pixels(image, number=1001):
    import numpy as np
    tile = tile_buffer(image, number)
    data = np.empty(len(tile.pixels), np.float32)
    tile.pixels.foreach_get(data)
    return data.reshape(tile.size[1], tile.size[0], 4)


def signature(image):
    digest = hashlib.blake2b(digest_size=16)
    for tile in image.tiles if image.source == 'TILED' else (None,):
        number = tile.number if tile else 1001
        data = pixels(image, number)
        digest.update(str((number, data.shape)).encode())
        digest.update(data)
    return digest.hexdigest()


def snapshot(stack, image, name):
    """Image.copy() can lose changes still in the paint buffer. Read all tiles explicitly."""
    copy = new_canvas(stack, name, floating=image.is_float)
    try:
        copy.colorspace_settings.name = image.colorspace_settings.name
        copy.alpha_mode = image.alpha_mode
        for n in tile_numbers(stack):
            data = pixels(image, n)
            if data.shape != (stack.resolution, stack.resolution, 4):
                raise ValueError("Check canvas dimensions before recording")
            tile_buffer(copy, n).pixels.foreach_set(data.ravel())
        copy.update()
        copy.pack()
        copy["_gu_paint_lock"] = 1
        return copy
    except Exception:
        bpy.data.images.remove(copy)
        raise


def active(context):
    mat = getattr(context.object, "active_material", None)
    if not mat or mat.paint_stack.version != 2 or not mat.is_editable:
        raise ValueError("Select an editable paint stack")
    stack = mat.paint_stack
    error = binding_error(stack, context.object)
    if error or not stack.active:
        raise ValueError(error or "Select a paint layer")
    layer = stack.active
    canvas = layer_canvas(layer)
    if not canvas or not canvas.is_editable or layer.locked or canvas.get("_gu_paint_lock"):
        raise ValueError("Select an unlocked paint canvas")
    if layer.get("gu_surface_tool") and canvas == layer.coverage:
        raise ValueError("Paint a mask or use a separate layer for corrections")
    if layer.fill and canvas == layer.coverage:
        raise ValueError("Disable Fill or select a mask to paint")
    return stack, layer, canvas


def source(layer):
    image = layer_canvas(layer)
    if not image or (image == layer.coverage and (layer.get("gu_surface_tool") or layer.fill)):
        return "Procedural" if layer.pattern.kind != 'NONE' or layer.get("graph_source") or layer.get(
            "gu_surface_tool") or layer.fill else "Missing canvas"
    history = image.get(KEY)
    if history:
        if history.get('version') != VERSION or not history.get("base"):
            return "Missing or incompatible history"
        return "Recorded" if history.get("record") else "Paused"
    return "Raster only"


class MATERIAL_OT_paint_record(bpy.types.Operator):
    """Keep the original pixels in this file and record on this canvas, or pause recording"""
    bl_idname = "material.paint_record"
    bl_label = "Record Strokes"
    bl_options = {'UNDO'}

    def execute(self, context):
        try:
            stack, layer, image = active(context)
            history = image.get(KEY)
            if history:
                if history.get('version') != VERSION or not history.get("base"):
                    raise ValueError("The original or its reader is missing")
                history["record"] = not history["record"]
            else:
                token = signature(image)
                original = snapshot(stack, image, image.name + " Original")
                image[KEY] = dict(version=VERSION, base=original, record=True, count=0,
                                  start=token, result=token)
            return {'FINISHED'}
        except (RuntimeError, ValueError) as ex:
            self.report({'WARNING'}, str(ex))
            return {'CANCELLED'}


def draw(layout, layer):
    state = source(layer)
    head, body = layout.panel("gu_canvas_history", default_closed=True)
    head.label(text="Strokes")
    head.label(text=state, icon='REC' if state == 'Recorded' else 'NONE')
    if body is None:
        return
    if state == "Procedural":
        body.label(text="Select a mask or paint layer")
        return
    if layer.locked or state.startswith("Missing"):
        body.label(text="Unlock this layer" if layer.locked else state, icon='INFO')
        return
    history = layer_canvas(layer).get(KEY)
    if history:
        body.label(text="Original · %d × %d" % tuple(history["base"].size))
    body.operator("material.paint_record", text="Pause Recording" if state == "Recorded" else
                  "Resume Recording" if history else "Record Strokes", icon='PAUSE' if state == "Recorded" else 'REC')


classes = (MATERIAL_OT_paint_record,)
