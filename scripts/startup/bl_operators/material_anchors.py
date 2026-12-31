# SPDX-License-Identifier: GPL-2.0-or-later
"""Only allow references to earlier layers. Names are labels, never link targets."""
import bpy
from bpy.props import EnumProperty, StringProperty

from . import material_recipe, material_stack_v2 as v2


def consumers(stack, uid):
    return [(layer, effect) for layer in stack.layers for effect in layer.effects if effect.anchor_uid == uid]


def ordered(stack, index, destination):
    order = [layer.uid for layer in stack.layers]
    uid = order.pop(index)
    order.insert(destination, uid)
    positions = {key: i for i, key in enumerate(order)}
    return all(not e.anchor_uid or positions.get(e.anchor_uid, len(order)) < positions[layer.uid]
               for layer in stack.layers for e in layer.effects)


def check_source(stack, layer, uid):
    for candidate in stack.layers:
        if candidate.uid == layer.uid:
            break
        if candidate.uid == uid:
            return candidate
    raise ValueError(f"{layer.name}: select an existing layer below this layer")


def freeze(stack, source, channel):
    import numpy as np
    from .material_eval import reference_values
    from .paint_maps import packed_map
    signal = reference_values(stack, source, channel, obj=stack.source_object)
    data = np.zeros((*signal.shape, 4), np.float32)
    data[:, :, 3] = signal
    return packed_map(source.name + " · Frozen " + channel, data)


def remove_source(mat, mode, replacement):
    """Prepare every consumer first. Only change links after a successful managed removal."""
    from .paint_stack import reorder_layers
    stack = mat.paint_stack
    source = stack.active
    uses = consumers(stack, source.uid)
    if mode == 'CANCEL':
        raise ValueError("This layer is referenced by " + ", ".join(layer.name for layer, _ in uses))
    if mode == 'RELINK' and replacement == source.uid:
        raise ValueError("Select another source")
    changes = {}
    frozen = {}
    for layer, effect in uses:
        if mode == 'RELINK':
            check_source(stack, layer, replacement)
        else:
            role = effect.anchor_channel
            if role not in frozen:
                frozen[role] = freeze(stack, source, role)
        changes[effect.uid] = frozen.get(effect.anchor_channel)
    if not reorder_layers(mat, stack.active_index, None):
        raise ValueError("Restore the managed layer links before removing a reference")
    for layer in stack.layers:
        changed = False
        for effect in layer.effects:
            if effect.uid in changes:
                effect.frozen = changes[effect.uid]
                effect.anchor_uid = replacement if mode == 'RELINK' else ""
                changed = True
        if changed:
            material_recipe.sync_effects(layer)


# Keep RNA enum strings alive, even when layer names are edited.
_titles = {}


def sources(operator, context):
    mat = getattr(getattr(context, 'object', None), 'active_material', None)
    if not mat or not mat.paint_stack.active:
        return []
    stack = mat.paint_stack
    end = stack.active_index
    if getattr(operator, 'action', '') == 'REMOVE':
        end = min((i for i, layer in enumerate(stack.layers)
                   if any(e.anchor_uid == stack.active.uid for e in layer.effects)), default=end)
    result = []
    for i, layer in enumerate(stack.layers):
        if i >= end:
            break
        if layer.uid != stack.active.uid:
            key = (layer.uid, layer.name, i)
            result.append(_titles.setdefault(key, (layer.uid, layer.name, "Use this layer", i + 1)))
    return result[::-1]


class MATERIAL_OT_paint_reference(bpy.types.Operator):
    """Drive this layer's mask with the coverage or channel of a lower layer"""
    bl_idname = "material.paint_reference"
    bl_label = "Add Layer Reference"
    bl_options = {'UNDO'}

    source: EnumProperty(name="From Layer", items=sources, options={'SKIP_SAVE'})
    channel: EnumProperty(name="Channel", items=[('coverage', "Coverage", "Paint including masks and opacity")] + [
        (role, desc.label, "Masked channel value") for role, desc in v2.CHANNELS.items()])
    name: StringProperty(name="Name", default="Layer Reference")

    @classmethod
    def poll(cls, context):
        from .paint_stack import MATERIAL_OT_paint_layer_edit
        mat = getattr(context.object, 'active_material', None)
        return bool(MATERIAL_OT_paint_layer_edit.poll(context) and mat.paint_stack.version == 2 and
                    mat.paint_stack.tile_count == 1 and mat.paint_stack.active_index > 0)

    def invoke(self, context, _event):
        self.source = sources(self, context)[0][0]
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        stack = context.object.active_material.paint_stack
        layer = stack.active
        added = False
        try:
            v2.validate(stack, context.object)
            src = check_source(stack, layer, self.source)
            v2.add_effect(layer, self.name.strip() or src.name, anchor_uid=src.uid, anchor_channel=self.channel)
            added = True
            material_recipe.sync_effects(layer)
        except (ValueError, RuntimeError) as ex:
            if added:
                layer.effects.remove(len(layer.effects) - 1)
            self.report({'WARNING'}, str(ex))
            return {'CANCELLED'}
        return {'FINISHED'}


class MATERIAL_OT_paint_effect_remove(bpy.types.Operator):
    """Remove this mask effect, keeping the image and paint beneath it"""
    bl_idname = "material.paint_effect_remove"
    bl_label = "Remove Effect"
    bl_options = {'UNDO'}

    uid: StringProperty()

    @classmethod
    def poll(cls, context):
        from .paint_stack import MATERIAL_OT_paint_layer_edit
        return MATERIAL_OT_paint_layer_edit.poll(context) and context.object.active_material.paint_stack.version == 2

    def execute(self, context):
        layer = context.object.active_material.paint_stack.active
        for index, effect in enumerate(layer.effects):
            if effect.uid == self.uid:
                layer.effects.remove(index)
                material_recipe.sync_effects(layer)
                queue(layer.id_data)
                return {'FINISHED'}
        return {'CANCELLED'}


def draw_effects(layout, stack):
    layer = stack.active
    for effect in layer.effects:
        box = layout.box()
        header = box.row(align=True)
        header.prop(effect, "enabled", text="")
        header.prop(effect, "name", text="")
        header.operator("material.paint_effect_remove", icon='X', text="").uid = effect.uid
        if effect.anchor_uid:
            name = next((l.name for l in stack.layers if l.uid == effect.anchor_uid), "Missing layer")
            role = v2.CHANNELS.get(effect.anchor_channel)
            box.label(text=f"{name} · {role.label if role else 'Coverage'}", icon='LINKED', translate=False)
            box.prop(effect, "edge_width")
        elif effect.frozen:
            box.label(text=effect.frozen.name, icon='IMAGE_DATA', translate=False)
        elif effect.map_role:
            box.label(text=effect.map_role, icon='MESH_DATA')
        for prop in ("threshold", "width", "invert", "noise", "strength"):
            box.prop(effect, prop)
        if effect.noise:
            box.prop(effect, "scale")
            box.prop(effect, "seed")
    layout.operator("material.paint_reference", icon='LINKED')


# Queue only IDs. No RNA references survive undo, deletion or a file change.
_pending = {}


def queue(mat, *, effect_uid=None):
    if not mat.is_editable or mat.paint_stack.version != 2:
        return
    if not effect_uid and not any(e.anchor_uid for l in mat.paint_stack.layers for e in l.effects):
        return
    _pending.setdefault(mat.session_uid, set()).add(effect_uid)
    if not bpy.app.background and not bpy.app.timers.is_registered(flush):
        bpy.app.timers.register(flush, first_interval=.08)


def flush():
    """Publish after the dependency graph has finished updating. Include transitive consumers."""
    if not _pending:
        return
    work = _pending.copy()
    _pending.clear()
    for mat in bpy.data.materials:
        if mat.session_uid not in work or not mat.is_editable or mat.paint_stack.version != 2:
            continue
        targets = work[mat.session_uid]
        stack = mat.paint_stack
        if next(v2.issues(stack), None):
            continue
        for layer in stack.layers:
            if any(e.anchor_uid or e.uid in targets for e in layer.effects):
                try:
                    material_recipe.sync_effects(layer)
                except (ValueError, RuntimeError) as ex:
                    print(f"Material Paint · {mat.name} · {ex}")


@bpy.app.handlers.persistent
def painted(_scene, graph):
    if not graph.id_type_updated('IMAGE'):
        return
    images = {u.id.original for u in graph.updates if isinstance(u.id, bpy.types.Image)}
    if images:
        for mat in bpy.data.materials:
            if mat.paint_stack.version == 2 and any(
                    image in images for layer in mat.paint_stack.layers
                    for image in (layer.coverage, layer.mask, layer.pigment)):
                queue(mat)


@bpy.app.handlers.persistent
def reset(_unused):
    _pending.clear()


@bpy.app.handlers.persistent
def restored(_unused):
    reset(None)
    for mat in bpy.data.materials:
        if mat.paint_stack.version == 2:
            for layer in mat.paint_stack.layers:
                for effect in layer.effects:
                    queue(mat, effect_uid=effect.uid)


@bpy.app.handlers.persistent
def before_save(_unused):
    for mat in bpy.data.materials:
        if mat.is_editable and mat.paint_stack.version == 2:
            for layer in mat.paint_stack.layers:
                for image in (layer.coverage, layer.pigment, layer.mask):
                    if image and image.is_editable and image.is_dirty and image.packed_file:
                        image.pack()
                        queue(mat)
    flush()


def register(enable):
    handlers = bpy.app.handlers
    for collection, callback in ((handlers.depsgraph_update_post, painted), (handlers.load_pre, reset),
                                 (handlers.undo_post, restored), (handlers.redo_post, restored),
                                 (handlers.save_pre, before_save)):
        if enable:
            collection.append(callback)
        else:
            collection.remove(callback)
    if not enable:
        reset(None)
        if bpy.app.timers.is_registered(flush):
            bpy.app.timers.unregister(flush)
