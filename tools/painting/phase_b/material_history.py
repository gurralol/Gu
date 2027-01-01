# SPDX-License-Identifier: GPL-2.0-or-later
"""Paint history belongs to a canvas. A mask and the layer it covers have separate originals."""
import hashlib
import bpy
from bpy.props import EnumProperty, FloatProperty, IntProperty
from . import material_strokes as strokes
from .paint_stack import layer_canvas, new_canvas, tile_buffer, tile_numbers
from .material_stack_v2 import binding_error

KEY = "_gu_history"
VERSION = 1
MAX_STROKES = 2048
MAX_CHECKPOINTS = 8
MAX_STORAGE = 1024**3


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
                if not history["record"]:
                    verify(image)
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
    material_transfer.draw(layout, layer.id_data)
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
    if history:
        body.operator("material.stroke_checkpoint", text="Capture Raster Edits", icon='IMAGE_DATA')
    draw_records(body, layer_canvas(layer), history)
    if history and history["count"]:
        body.operator("material.stroke_compact", icon='PACKAGE')
    if state == 'Recorded':
        body.label(text=("Draw · Ctrl erases" if supported(bpy.context) else "Raster brush · capture after use"),
                   icon='BRUSH_DATA' if supported(bpy.context) else 'INFO')
    body.operator("material.paint_record", text="Pause Recording" if state == "Recorded" else
                  "Resume Recording" if history else "Record Strokes", icon='PAUSE' if state == "Recorded" else 'REC')


classes = (MATERIAL_OT_paint_record,)

def target(layer, image):
    for item in layer.canvases:
        if item.image == image:
            return item, "image"
    for key in ("coverage", "pigment", "mask"):
        if getattr(layer, key) == image:
            return layer, key
    for effect in layer.effects:
        if effect.kind == 'PAINT' and effect.frozen == image:
            return effect, "frozen"
    raise ValueError("Restore the active canvas")


def attach(image, history):
    image[KEY] = history
    if history["count"]:
        image["gu_stroke_end"] = history["count"]
        image.id_properties_ui("gu_stroke_end").update(min=1, max=history["count"])


def publish(stack, layer, image, history, render):
    """Render into a fresh buffer. Swapping the image pointer gives Blender a normal undo step."""
    from .paint_stack import select_canvas
    owner, key = target(layer, image)
    nodes = [n for n in stack.id_data.node_tree.nodes if n.type == 'TEX_IMAGE' and n.image == image]
    copy = new_canvas(stack, image.name, floating=image.is_float)
    try:
        copy.colorspace_settings.name = image.colorspace_settings.name
        copy.alpha_mode = image.alpha_mode
        changed = False
        for n in tile_numbers(stack):
            data, touched = render(n)
            changed |= touched
            tile_buffer(copy, n).pixels.foreach_set(data.ravel())
        if not changed:
            raise ValueError("Stroke missed this canvas")
        copy.update()
        copy.pack()
        history["result"] = signature(copy)
        attach(copy, history)
        if copy.source == 'TILED':
            copy.tiles.active_index = image.tiles.active_index
    except Exception:
        bpy.data.images.remove(copy)
        raise
    owner[key] = copy
    for node in nodes:
        node.image = copy
    stack.id_data.update_tag()
    bpy.context.view_layer.update()
    select_canvas(stack.id_data)
    if not image.users and image.get(KEY):
        bpy.data.images.remove(image)
    return copy


def verify(image, *, allow_dirty=False):
    if not (history := image.get(KEY)) or history.get('version') != VERSION or not history.get("base"):
        raise ValueError("Restore the original image first")
    if not allow_dirty and history["result"] != signature(image):
        raise ValueError("Capture the new raster edits before replaying")
    if history["start"] != signature(history["base"]):
        raise ValueError("The original changed. Restore it before replaying")
    return history.to_dict()


def entry(index):
    return "stroke_%06d" % index


def footprint(history):
    total = 0
    count = 0
    for index in range(history["count"]):
        record = history[entry(index)]
        if "checkpoint" in record:
            count += 1
            base = record["checkpoint"]
            if not base:
                raise ValueError("Restore the missing raster checkpoint")
            total += image_bytes(base)
        else:
            total += record["length"]
    return count, total


def image_bytes(image):
    from .paint_stack import image_tiles
    return sum(len(tile_buffer(image, n).pixels) for n in image_tiles(image))*(4 if image.is_float else 1)


def capacity(history, *, image=None, length=0):
    count, current = footprint(history)
    if (history["count"] >= MAX_STROKES or (image and count >= MAX_CHECKPOINTS)
            or current + length + (image_bytes(image) if image else 0) > MAX_STORAGE):
        raise ValueError("History full. Compact this canvas or start a new layer")


def commit(stack, layer, image, tx):
    history = verify(image)
    if not history["record"] or tx["target"]['set'] != stack.uid or tx["target"]['layer'] != layer.uid:
        raise ValueError("Restore the recorded layer")
    record = strokes.encode(tx)
    capacity(history, length=record["length"])
    history[entry(history['count'])] = record
    history["count"] += 1

    def render(number):
        data = pixels(image, number)
        return data, strokes.apply(tx, data, number, floating=image.is_float)

    return publish(stack, layer, image, history, render)


def replay(history, number, floating=False, *, size=None):
    from .material_channels import read_texture
    last = last_checkpoint(history)
    source = checkpoint(history[entry(last)]) if last >= 0 else history["base"]
    data = read_texture(source, size, number) if size else pixels(source, number)
    for index in range(last+1, history["count"]):
        record = history[entry(index)]
        if record["enabled"]:
            strokes.apply(strokes.decode(record), data, number, floating=floating)
    return data


def supported(context):
    paint = context.tool_settings.image_paint
    brush = paint.brush
    return (brush and brush.image_brush_type == 'DRAW' and brush.blend in {'MIX', 'ERASE_ALPHA'}
            and not (brush.texture or brush.mask_texture or paint.use_stencil_layer)
            and not any(getattr(context.object, "use_mesh_mirror_"+x, False) for x in "xyz"))


class MATERIAL_OT_record_draw(bpy.types.Operator):
    """Draw a replayable stroke on the recorded paint canvas"""
    bl_idname = "material.record_draw"
    bl_label = "Recorded Draw"
    bl_options = {'UNDO', 'BLOCKING'}

    @classmethod
    def poll(cls, context):
        if not context.area or context.area.type not in {'IMAGE_EDITOR', 'VIEW_3D'}:
            return False
        try:
            stack, layer, image = active(context)
        except ValueError:
            return False
        if source(layer) != "Recorded" or not supported(context):
            return False
        if context.area.type == 'IMAGE_EDITOR':
            return context.space_data.image == image and context.space_data.mode == 'PAINT'
        mat = stack.id_data
        images = mat.texture_paint_images
        return bool(context.image_paint_object and context.tool_settings.image_paint.mode == 'MATERIAL' and
                    images and 0 <= mat.paint_active_slot < len(images) and images[mat.paint_active_slot] == image)

    def invoke(self, context, event):
        import time
        import secrets
        stack, layer, image = active(context)
        try:
            capacity(verify(image))
        except (ValueError, KeyError) as error:
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}
        self.tx = strokes.describe(context, stack, layer, seed=secrets.randbits(31), erase=event.ctrl)
        self._start = time.monotonic()
        self._canvas = image.session_uid
        self._add(event)
        self._editor = type(context.space_data)
        self._handle = self._editor.draw_handler_add(self._preview, (context.region,), 'WINDOW', 'POST_PIXEL')
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def _preview(self, region):
        if bpy.context.region != region or len(self.tx["samples"]) < 2:
            return
        import gpu
        from gpu_extras.batch import batch_for_shader
        shader = gpu.shader.from_builtin("UNIFORM_COLOR")
        batch = batch_for_shader(shader, 'LINE_STRIP', {"pos": [s[:2]+[0.] for s in self.tx["samples"]]})
        shader.bind()
        shader.uniform_float("color", (.92, .35, .18, 1) if self.tx["erase"] else (.35, .79, 1., 1.))
        batch.draw(shader)

    def _add(self, event):
        import time
        self.tx["samples"].append(strokes.sample(
            (event.mouse_region_x, event.mouse_region_y), event.pressure if event.is_tablet else 1.,
            event.tilt, getattr(event, "rotation", 0.), time.monotonic()-self._start))

    def cancel(self, context):
        if self._handle:
            self._editor.draw_handler_remove(self._handle, 'WINDOW')
            self._handle = None
        if context.area:
            context.area.tag_redraw()

    def modal(self, context, event):
        if event.type in {'ESC', 'RIGHTMOUSE', 'WINDOW_DEACTIVATE'}:
            self.cancel(context)
            return {'CANCELLED'}
        if event.type == 'MOUSEMOVE':
            self._add(event)
            context.area.tag_redraw()
        if event.type != 'LEFTMOUSE' or event.value != 'RELEASE':
            return {'RUNNING_MODAL'}
        self.cancel(context)
        try:
            stack, layer, image = active(context)
            if image.session_uid != self._canvas:
                raise ValueError("The canvas changed")
            strokes.locate(context, self.tx)
            commit(stack, layer, image, self.tx)
        except (ValueError, RuntimeError) as error:
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}


_keys = []


def listen(enable):
    if not enable:
        for km, item in _keys:
            km.keymap_items.remove(item)
        _keys.clear()
        return
    config = bpy.context.window_manager.keyconfigs.addon
    if config:
        km = config.keymaps.new(name="Image Paint", space_type='EMPTY')
        for ctrl in (False, True):
            item = km.keymap_items.new("material.record_draw", 'LEFTMOUSE', 'PRESS', ctrl=ctrl, head=True)
            _keys.append((km, item))
            if hasattr(bpy.types, "PaintStackItem"):
                item = km.keymap_items.new("paint.native_record_draw", 'LEFTMOUSE', 'PRESS',
                                           ctrl=ctrl, head=True)
                _keys.append((km, item))


classes += (MATERIAL_OT_record_draw,)


def rebuild(stack, layer, image, history):
    return publish(stack, layer, image, history, lambda n: (replay(history, n, image.is_float, size=stack.resolution), True))


class MATERIAL_OT_stroke_edit(bpy.types.Operator):
    """Update this canvas from its original and recorded inputs"""
    bl_idname = "material.stroke_edit"
    bl_label = "Edit Recorded Stroke"
    bl_options = {'UNDO'}

    action: EnumProperty(items=[('TOGGLE', "Toggle", ""), ('DELETE', "Delete", ""), ('EDIT', "Edit", "")])
    index: IntProperty(min=0)
    diameter: IntProperty(name="Diameter (px)", min=1, max=8192)
    strength: FloatProperty(name="Strength", min=0, max=1, subtype='FACTOR')
    angle: FloatProperty(name="Angle", subtype='ANGLE')
    _canvas = None

    def invoke(self, context, event):
        try:
            image = active(context)[-1]
            self._canvas = image.session_uid
            if self.action == 'EDIT':
                tx = strokes.decode(image[KEY][entry(self.index)])
                self._limit = tx.get("max_diameter")
                self.diameter, self.strength, self.angle = tx['diameter'], tx['strength'], tx['angle']
                return context.window_manager.invoke_props_dialog(self)
            if self.action == 'DELETE':
                return context.window_manager.invoke_confirm(self, event, title="Delete recorded stroke?")
        except (ValueError, KeyError) as ex:
            self.report({'WARNING'}, str(ex))
            return {'CANCELLED'}
        return self.execute(context)

    def draw(self, context):
        if getattr(self, "_limit", 0):
            self.layout.label(text=f"Captured surface · up to {self._limit} px", icon='INFO')
        for key in ("diameter", "strength", "angle"):
            self.layout.prop(self, key)

    def execute(self, context):
        try:
            stack, layer, image = active(context)
            history = verify(image)
            if (self._canvas and image.session_uid != self._canvas) or self.index >= history["count"]:
                raise ValueError("Select the stroke again")
            key = entry(self.index)
            record = history[key]
            if self.index <= last_checkpoint(history):
                raise ValueError("An exact raster checkpoint fixes this part of the history")
            if self.action == 'DELETE':
                history["count"] -= 1
                for i in range(self.index, history["count"]):
                    history[entry(i)] = history[entry(i+1)]
                del history[entry(history['count'])]
            elif self.action == 'TOGGLE':
                record['enabled'] = not record['enabled']
            else:
                tx = strokes.decode(record)
                if self.diameter > tx.get("max_diameter", 8192):
                    raise ValueError("Stay within the captured 3D diameter or draw a larger stroke")
                tx.update(diameter=self.diameter, strength=self.strength, angle=self.angle)
                history[key] = strokes.encode(tx)
                history[key]["enabled"] = record['enabled']
            rebuild(stack, layer, image, history)
            return {'FINISHED'}
        except (KeyError, RuntimeError, ValueError) as ex:
            self.report({'WARNING'}, str(ex))
            return {'CANCELLED'}


def draw_records(body, image, history):
    if not history or not history.get("count"):
        return
    step = 6
    first = max(0, history["count"]-step)
    if first:
        body.prop(image, '["gu_stroke_end"]', text="Through Stroke")
    end = max(1, min(history["count"], image.get("gu_stroke_end", history["count"])))
    fixed = last_checkpoint(history)
    for index in reversed(range(max(0, end-step), end)):
        record = history.get(entry(index))
        if not record:
            body.label(text="Incomplete stroke", icon='ERROR')
            return
        if index <= fixed:
            body.label(text=f"{index+1} · {record['label']}", icon='LOCKED', translate=False)
            continue
        row = body.row(align=True)
        for action, icon, text in (
                ('TOGGLE', 'HIDE_OFF' if record['enabled'] else 'HIDE_ON', ""),
                ('EDIT', 'NONE', f"{index+1} · " + ("Erase" if record["erase"] else record["label"])),
                ('DELETE', 'X', "")):
            op = row.operator("material.stroke_edit", text=text, icon=icon, translate=False)
            op.index, op.action = index, action


classes += (MATERIAL_OT_stroke_edit,)


def checkpoint(record):
    image = record.get("checkpoint")
    if not image or signature(image) != record['token']:
        raise ValueError("Restore the missing or altered raster checkpoint")
    return image


def last_checkpoint(history):
    return next((i for i in reversed(range(history["count"])) if "checkpoint" in history[entry(i)]), -1)


class MATERIAL_OT_stroke_checkpoint(bpy.types.Operator):
    """Keep the current raster result at its actual resolution and lock all earlier strokes"""
    bl_idname = "material.stroke_checkpoint"
    bl_label = "Capture Raster Edits"
    bl_options = {'UNDO'}

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(
            self, event, title="Lock earlier strokes at this resolution?",
            message="Capture pixels from clone, smudge, textured tips or other raster edits.")

    def execute(self, context):
        try:
            stack, layer, image = active(context)
            history = verify(image, allow_dirty=True)
            stamp = signature(image)
            if history["result"] == stamp:
                raise ValueError("No new raster edits on this canvas")
            brush = context.tool_settings.image_paint.brush
            capacity(history, image=image)
            base = snapshot(stack, image, image.name+" Raster")
            image.pack()
            history[entry(history['count'])] = dict(
                checkpoint=base, token=stamp, label=f"Raster · {stack.resolution} px",
                tool=brush.name_full if brush else "External", resolution=stack.resolution)
            history["count"] += 1
            history["result"] = stamp
            attach(image, history)
            return {'FINISHED'}
        except (RuntimeError, ValueError, KeyError) as error:
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}


from . import material_resolution, material_transfer

classes += (MATERIAL_OT_stroke_checkpoint,) + material_resolution.classes + material_transfer.classes


class MATERIAL_OT_stroke_compact(bpy.types.Operator):
    """Replace editable stroke records with one packed raster checkpoint, retaining the original"""
    bl_idname = "material.stroke_compact"
    bl_label = "Compact Stroke History"
    bl_options = {'UNDO'}

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(
            self, event, title="Replace editable strokes with the current pixels?",
            message="The locked original stays packed. Earlier strokes will no longer be editable.",
            confirm_text="Compact History", icon='WARNING')

    def execute(self, context):
        try:
            stack, layer, image = active(context)
            history = verify(image, allow_dirty=True)
            if not history['count']:
                raise ValueError("There are no strokes to compact")
            if image_bytes(image) > MAX_STORAGE:
                raise ValueError("This checkpoint exceeds 1 GiB. Keep painting on a new layer")
            stamp = signature(image)
            base = snapshot(stack, image, image.name+" Compact")
            previous = set()
            for i in range(history['count']):
                record = history.pop(entry(i))
                if record.get('checkpoint'):
                    previous.add(record['checkpoint'])
            image.pack()
            history.update(count=1, result=stamp)
            history[entry(0)] = dict(checkpoint=base, token=stamp, resolution=stack.resolution,
                                     label=f"Compact · {stack.resolution} px")
            attach(image, history)
            for item in previous:
                if not item.users:
                    bpy.data.images.remove(item)
            return {'FINISHED'}
        except (ValueError, KeyError, RuntimeError) as error:
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}


classes += (MATERIAL_OT_stroke_compact,)
