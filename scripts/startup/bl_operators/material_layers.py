# SPDX-License-Identifier: GPL-2.0-or-later
"""Folder membership, selection and moves in a bottom-to-top material stack."""
from uuid import uuid4

import bpy
from bpy.props import EnumProperty, IntProperty, StringProperty


def ancestors(layer):
    stack = layer.id_data.paint_stack
    group = stack.groups.get(layer.group)
    seen = set()
    while group and group.uid not in seen:
        yield group
        seen.add(group.uid)
        group = next((g for g in stack.groups if g.uid == group.parent_uid), None) if group.parent_uid else None


def opacity(layer):
    stack = layer.id_data.paint_stack
    if not layer.visible or (stack.solo and stack.solo != layer.uid):
        return 0.
    value = layer.opacity
    for group in ancestors(layer):
        if not group.visible:
            return 0.
        value *= group.opacity
    return value


def resync(item, context):
    from .paint_stack import sync_layer
    for layer in item.id_data.paint_stack.layers:
        sync_layer(layer, context)


def lock(layer, context):
    # The managed images are private to the layer. The native image tools consult the same flag.
    from .material_anchors import paint_images
    for image in (layer.coverage, layer.mask, layer.pigment, *paint_images(layer)):
        if image and image.is_editable:
            if layer.locked or layer.id_data.paint_stack.delivery.locked:
                image["_gu_paint_lock"] = 1
            elif "_gu_paint_lock" in image:
                del image["_gu_paint_lock"]


def chosen(stack):
    marked = [l.uid for l in stack.layers if l.marked] if stack.select_many else []
    return marked or [stack.active.uid]


def validate_order(stack, order):
    pos = {key: i for i, key in enumerate(order)}
    if len(pos) != len(stack.layers) or set(pos) != {l.uid for l in stack.layers}:
        raise ValueError("The stack changed, select the layers again")
    for i, layer in enumerate(stack.layers):
        if layer.clip and (not i or pos[layer.uid] != pos[stack.layers[i-1].uid]+1):
            raise ValueError("Move the clipped layer and its base together")
        for effect in layer.effects:
            if effect.anchor_uid and pos.get(effect.anchor_uid, len(pos)) >= pos[layer.uid]:
                raise ValueError(f"{layer.name} needs its reference below it")


def move(stack, keys, destination):
    from .paint_stack import reorder_layers
    others = [l.uid for l in stack.layers if l.uid not in keys]
    start = min(len(others), max(0, destination))
    order = others[:start] + keys + others[start:]
    validate_order(stack, order)
    if not reorder_layers(stack.id_data, stack.active_index, start, order_override=order):
        raise ValueError("Restore the managed links before moving layers")
    stack.active_index = order.index(keys[-1])


def duplicate(stack, keys):
    from . import material_recipe
    remap = {}
    indices = [i for i, l in enumerate(stack.layers) if l.uid in keys]
    for i in indices:
        if stack.layers[i].clip and (i-1) not in indices:
            raise ValueError("Select the base of the clipping chain as well")
    for uid in keys:
        stack.active_index = next(i for i, item in enumerate(stack.layers) if item.uid == uid)
        if bpy.ops.material.paint_layer_edit(action='COPY') != {'FINISHED'}:
            raise ValueError("Cannot duplicate this layer")
        remap[uid] = stack.active.uid
        for effect in stack.active.effects:
            if effect.anchor_uid in remap:
                effect.anchor_uid = remap[effect.anchor_uid]
        if stack.active.effects:
            material_recipe.sync_effects(stack.active)
    if len(keys) > 1:
        from .paint_stack import reorder_layers
        base = [l.uid for l in stack.layers if l.uid not in remap.values()]
        end = base.index(keys[-1])+1
        order = base[:end]+list(remap.values())+base[end:]
        reorder_layers(stack.id_data, stack.active_index, end+len(keys)-1, order_override=order)
    for layer in stack.layers:
        layer.marked = layer.uid in remap.values()


def folder(stack, keys, name, parent):
    if not name or name in stack.groups:
        raise ValueError("Choose an unused folder name")
    if parent and parent not in stack.groups:
        raise ValueError("Choose an existing parent folder")
    indices = [i for i, layer in enumerate(stack.layers) if layer.uid in keys]
    if indices[-1]-indices[0]+1 != len(indices):
        move(stack, keys, indices[0])
    entry = stack.groups.add()
    entry.uid = uuid4().hex
    entry.name = name
    if parent:
        entry.parent_uid = stack.groups[parent].uid
    for layer in stack.layers:
        if layer.uid in keys:
            layer.group = entry.name


class MATERIAL_OT_organize(bpy.types.Operator):
    """Organize selected layers while preserving references and clipped pairs"""
    bl_idname = "material.paint_organize"
    bl_label = "Organize Paint Layers"
    bl_options = {'UNDO', 'BLOCKING'}

    action: EnumProperty(items=[(a, b, "") for a, b in (
        ('UP', "Move Up"), ('DOWN', "Move Down"), ('DRAG', "Drag Layers"), ('DUPLICATE', "Duplicate"),
        ('FOLDER', "New Folder"), ('REPARENT', "Move to Folder"), ('SELECT', "Select Folder"),
        ('SOLO', "Toggle Solo"), ('CLEAR', "Clear Selection"))])
    name: StringProperty(name="Folder", options={'SKIP_SAVE'})
    parent: StringProperty(name="Parent", options={'SKIP_SAVE'})
    index: IntProperty(default=-1)
    destination: IntProperty(default=0)

    @classmethod
    def description(cls, _context, properties):
        values = bpy.ops.material.paint_organize.get_rna_type().properties["action"].enum_items
        return values[properties.action].name

    @classmethod
    def poll(cls, context):
        from .paint_stack import MATERIAL_OT_paint_layer_edit
        return MATERIAL_OT_paint_layer_edit.poll(context) and context.object.active_material.paint_stack.version == 2

    def draw(self, context):
        stack = context.object.active_material.paint_stack
        if self.action == 'FOLDER':
            self.layout.prop(self, "name")
        self.layout.prop_search(self, "parent", stack, "groups", text="Parent" if self.action == 'FOLDER' else "Folder")
        self.layout.label(text="Leave empty for the top level")

    def invoke(self, context, event):
        stack = context.object.active_material.paint_stack
        if self.action in {'FOLDER', 'REPARENT'}:
            self.parent = stack.active.group
            return context.window_manager.invoke_props_dialog(self, title="New Folder" if self.action == 'FOLDER'
                                                               else "Move to Folder")
        if self.action == 'DRAG':
            if event.type != 'LEFTMOUSE':
                return {'CANCELLED'}
            if self.index >= 0 and stack.layers[self.index].uid not in chosen(stack):
                for l in stack.layers:
                    l.marked = False
                stack.active_index = self.index
            self.start_y = event.mouse_y
            self.target = stack.uid
            self.destination = min(i for i, l in enumerate(stack.layers) if l.uid in chosen(stack))
            self.start = self.destination
            context.window_manager.modal_handler_add(self)
            return {'RUNNING_MODAL'}
        return self.execute(context)

    def modal(self, context, event):
        mat = getattr(context.object, 'active_material', None)
        if not mat or mat.paint_stack.uid != self.target or event.type in {'ESC', 'RIGHTMOUSE', 'WINDOW_DEACTIVATE'}:
            context.workspace.status_text_set(None)
            return {'CANCELLED'}
        stack = mat.paint_stack
        if event.type == 'MOUSEMOVE':
            rest = [l for l in stack.layers if l.uid not in chosen(stack)]
            delta = round((event.mouse_y-self.start_y)/(20*context.preferences.system.ui_scale))
            self.destination = max(0, min(len(rest), self.start+delta))
            place = "Above " + rest[self.destination-1].name if self.destination else "Bottom of stack"
            context.workspace.status_text_set(f"Move layers   ·   {place}   ·   Esc to cancel")
        if event.type == 'LEFTMOUSE' and event.value == 'RELEASE':
            context.workspace.status_text_set(None)
            if self.destination == self.start:
                return {'CANCELLED'}
            return self.execute(context)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        stack = context.object.active_material.paint_stack
        keys = chosen(stack)
        try:
            if self.action == 'SOLO':
                stack.solo = '' if stack.solo else stack.active.uid
            elif self.action in {'SELECT', 'CLEAR'}:
                stack.select_many = True
                for layer in stack.layers:
                    layer.marked = self.action == 'SELECT' and any(g.name == self.name for g in ancestors(layer))
            elif self.action == 'FOLDER':
                folder(stack, keys, self.name.strip(), self.parent)
            elif self.action == 'REPARENT':
                if self.parent and self.parent not in stack.groups:
                    raise ValueError("Select an existing folder")
                for layer in stack.layers:
                    if layer.uid in keys:
                        layer.group = self.parent
            elif self.action == 'DUPLICATE':
                duplicate(stack, keys)
            else:
                start = next(i for i, layer in enumerate(stack.layers) if layer.uid in keys)
                move(stack, keys, self.destination if self.action == 'DRAG' else start + (1 if self.action == 'UP' else -1))
        except (ValueError, RuntimeError) as ex:
            self.report({'WARNING'}, str(ex))
            return {'CANCELLED'}
        return {'FINISHED'}


def draw_add(row):
    row.operator("material.paint_layer_add", text="", icon='ADD').kind = 'PAINT'
    row.menu("MATERIAL_MT_paint_layer_add", text="", icon='DOWNARROW_HLT')


def draw(layout, stack):
    def action(row, mode, icon, text="", **kwargs):
        row.operator_context = 'INVOKE_REGION_WIN'
        op = row.operator("material.paint_organize", text=text, icon=icon, **kwargs)
        op.action = mode
        return op

    row = layout.row(align=True)
    if "return_to" in stack:
        row.operator("material.paint_follow", text="Back to Reference", icon='LOOP_BACK')
        row = layout.row(align=True)
    row.prop(stack, "search", text="", icon='VIEWZOOM', placeholder="Filter layers")
    row.prop(stack, "select_many", icon='CHECKBOX_HLT', text="", toggle=True)
    action(row, 'SOLO', 'SOLO_ON' if stack.solo else 'SOLO_OFF', depress=bool(stack.solo))
    if stack.select_many:
        row = layout.row(align=True)
        action(row, 'FOLDER', 'NEWFOLDER', "Group")
        action(row, 'REPARENT', 'FILE_FOLDER', "Move to")
        action(row, 'CLEAR', 'X')
    rows = layout.box().column(align=True)
    previous = []
    query = stack.search.casefold().strip()
    for i in reversed(range(len(stack.layers))):
        layer = stack.layers[i]
        path = list(ancestors(layer))[::-1]
        if query and not any(query in item.name.casefold() for item in (layer, *path)):
            continue
        collapsed = False
        for depth, entry in enumerate(path):
            if depth >= len(previous) or entry.uid != previous[depth]:
                row = rows.row(align=True)
                row.prop(entry, "collapsed", text="", icon='TRIA_RIGHT' if entry.collapsed else 'TRIA_DOWN',
                         emboss=False)
                row.prop(entry, "visible", text="  "*depth+entry.name, icon='FILE_FOLDER', toggle=True)
                action(row, 'SELECT', 'CHECKBOX_HLT').name = entry.name
            if entry.collapsed and not query:
                collapsed = True
                break
        previous = [g.uid for g in path]
        if collapsed:
            continue
        row = rows.row(align=True)
        if stack.select_many:
            row.prop(layer, "marked", text="")
        else:
            action(row, 'DRAG', 'GRIP', emboss=False).index = i
        row.prop(layer, "visible", text="", icon='HIDE_OFF' if layer.visible else 'HIDE_ON', emboss=False)
        op = row.operator("wm.context_set_int", text=layer.name, translate=False, depress=i == stack.active_index,
                          icon_value=thumbnail(layer))
        op.data_path = "object.active_material.paint_stack.active_index"
        op.value = i
        row.prop(layer, "locked", text="", emboss=False, icon='LOCKED' if layer.locked else 'UNLOCKED')
        column = row.row(align=True)
        column.ui_units_x = 3
        column.prop(layer, "opacity", text="")
    row = layout.row(align=True)
    draw_add(row)
    action(row, 'FOLDER', 'NEWFOLDER')
    action(row, 'DUPLICATE', 'DUPLICATE')
    action(row, 'DOWN', 'TRIA_DOWN')
    action(row, 'UP', 'TRIA_UP')
    row.operator("material.paint_layer_edit", text="", icon='REMOVE').action = 'REMOVE'
    if stack.active.locked:
        layout.label(text="Paint locked on " + stack.active.name, icon='LOCKED')
    if stack.solo:
        layout.label(text="Solo · " + next((l.name for l in stack.layers if l.uid == stack.solo), "Missing"),
                     icon='SOLO_ON')


_icons = None
_stamps = {}


def thumbnail(layer):
    """Small color and coverage swatches. Avoid allocating full-sized image readbacks in draw."""
    if bpy.app.background or _icons is None:
        return 0
    key = layer.uid
    stamp = (tuple(layer.color), layer.fill, layer.use_mask, layer.invert_mask,
             layer.coverage.session_uid if layer.coverage else None, layer.mask.session_uid if layer.mask else None,
             len(layer.effects))
    if _stamps.get(key) != stamp:
        import numpy as np
        rgba = np.ones((16,16,4), np.float32)
        rgba[..., :3] = np.maximum(0, layer.color) ** (1/2.2)
        # Sample only 16 short rows, even on a large tiled canvas.
        def sample(image, alpha=True):
            from .paint_stack import tile_buffer
            data = tile_buffer(image, image.tiles.active.number if image.source == 'TILED' else 1001)
            w, h = data.size
            if not w or not h or not image.has_data:
                return None
            cols = ((np.arange(16)+.5)*w/16).astype(int)
            rows = ((np.arange(16)+.5)*h/16).astype(int)
            pixels = np.array([data.pixels[y*w*4:(y+1)*w*4] for y in rows], np.float32)
            samples = pixels.reshape(16,w,4)[:,cols]
            return samples[..., 3:] if alpha else samples[..., :3]

        if layer.paint_rgb:
            rgb = sample(layer.coverage, False)
            if rgb is not None:
                rgba[..., :3] = rgb
        elif layer.pigment:
            rgb = sample(layer.pigment, False)
            if rgb is not None:
                rgba[..., :3] = np.maximum(0, rgb) ** (1/2.2)
        sources = [] if layer.fill else [layer.coverage]
        if layer.mask and layer.use_mask:
            sources.append(layer.mask)
        if layer.effects:
            sources.extend(n.image for n in layer.id_data.node_tree.nodes
                           if n.get("paint_uid") == layer.uid and n.get("paint_role") == "effect_texture")
        y, x = np.indices((16,16))
        checks = (((x//4+y//4) % 2)*.25+.2).astype(np.float32)
        for source in sources:
            if source:
                weight = sample(source)
                if weight is not None:
                    if source == layer.mask and layer.invert_mask:
                        weight = 1 - weight
                    rgba[..., :3] = rgba[..., :3]*weight + checks[..., None]*(1-weight)
        preview = _icons.get(key) or _icons.new(key)
        preview.icon_size = (16,16)
        preview.icon_pixels_float = rgba.ravel()
        _stamps[key] = stamp
    return _icons[key].icon_id


@bpy.app.handlers.persistent
def clear(_unused):
    if _icons is not None:
        _icons.clear()
    _stamps.clear()


@bpy.app.handlers.persistent
def invalidate(_scene, graph):
    if _stamps and graph.id_type_updated('IMAGE'):
        changed = {u.id.original.session_uid for u in graph.updates if isinstance(u.id, bpy.types.Image)}
        for uid, stamp in list(_stamps.items()):
            if stamp[-1] or changed.intersection(stamp[-3:-1]):
                _stamps.pop(uid, None)


def register(enable):
    global _icons
    if bpy.app.background:
        return
    import bpy.utils.previews as previews
    if enable:
        _icons = previews.new()
        bpy.app.handlers.depsgraph_update_post.append(invalidate)
        bpy.app.handlers.load_pre.append(clear)
    else:
        bpy.app.handlers.depsgraph_update_post.remove(invalidate)
        bpy.app.handlers.load_pre.remove(clear)
        clear(None)
        previews.remove(_icons)
        _icons = None
