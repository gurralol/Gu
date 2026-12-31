# SPDX-License-Identifier: GPL-2.0-or-later
"""Only allow references to earlier layers. Names are labels, never link targets."""
import bpy
from bpy.props import EnumProperty, StringProperty

from . import material_recipe, material_runtime, material_stack_v2 as v2


def paint_images(layer):
    yield from (item.image for item in layer.canvases)
    yield from (e.frozen for e in layer.effects if e.kind == 'PAINT')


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
            label = layer.anchor_name + " · " + layer.name if layer.anchor_name else layer.name
            key = (layer.uid, label, i)
            result.append(_titles.setdefault(key, (layer.uid, label, "Use this layer", i + 1)))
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
            v2.add_effect(layer, self.name.strip() or src.anchor_name or src.name, anchor_uid=src.uid, anchor_channel=self.channel)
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
                from .material_effects import finish, remove
                remove(layer, self.uid)
                finish(context, layer)
                return {'FINISHED'}
        return {'CANCELLED'}


_jobs = material_runtime.Scheduler()
_geometry_updates = set()
_geometry_keys = {}


def geometry_changed(graph, obj, mat):
    """Shader publication can tag an object for geometry updates without changing the mesh."""
    from .paint_maps import fingerprint
    mesh = obj.evaluated_get(graph).data
    slots = {i for i, slot in enumerate(obj.material_slots) if slot.material == mat}
    key = (obj.session_uid, fingerprint(mesh, slots, mat.paint_stack.resolution))
    if _geometry_keys.get(mat.session_uid) == key:
        return False
    _geometry_keys[mat.session_uid] = key
    return True


def _refresh_geometry(stack):
    """Rebuild shared automatic crease maps only after evaluated geometry has changed."""
    from . import material_generators
    obj = stack.source_object
    if obj.mode == 'EDIT' or v2.binding_error(stack, obj):
        return
    roles = {material_generators.GENERATORS[e.generator].maps[0]
             for layer in stack.layers for e in layer.effects
             if e.enabled and e.kind == 'GENERATOR' and e.generator in material_generators.CREASE_GENERATORS}
    automatic = [role for role in roles if not material_generators.manual_map(stack.maps.get(role))]
    if automatic and stack.tile_count == 1:
        with bpy.context.temp_override(object=obj):
            material_recipe.bind_maps(bpy.context, stack, automatic)


def queue(mat, *, effect_uid=None, strokes=False):
    from .material_effects import live_paint
    if not mat.is_editable or mat.paint_stack.version != 2:
        return
    stack = mat.paint_stack
    if not stack.source_object:
        return
    changed = set()
    for layer in stack.layers:
        live = live_paint(layer) if strokes else set()
        if not any((not effect_uid and ((e.kind == 'PAINT' and e.enabled and e.uid not in live) or
                                        e.target == 'LAYER')) or
                   (effect_uid and e.uid == effect_uid) or
                   (e.anchor_uid and (not effect_uid or e.anchor_uid in changed)) for e in layer.effects):
            continue
        changed.add(layer.uid)
        _jobs.submit(mat.session_uid, stack.source_object.session_uid, stack.uid, layer.uid,
                     brush=not effect_uid, mip=material_runtime.preview_mip(stack, layer))
    if _jobs.pending and not bpy.app.background and not bpy.app.timers.is_registered(_tick):
        bpy.app.timers.register(_tick, first_interval=.01)


def _step(*, force=False):
    from . import material_eval
    obj = getattr(bpy.context, "object", None)
    active = obj.session_uid if obj else None
    job = _jobs.next(active, force=force)
    if not job:
        return False
    layer = material_runtime.resolve(job)
    if layer and job.material in _geometry_updates:
        _geometry_updates.discard(job.material)
        try:
            _refresh_geometry(layer.id_data.paint_stack)
        except (ValueError, RuntimeError, MemoryError) as ex:
            print(f"Material Paint · {layer.id_data.name} · {ex}")
            _jobs.cancel(job)
            return True
    if not layer or next(v2.issues(layer.id_data.paint_stack), None):
        if layer:
            material_recipe.restore_effects(layer)
        _jobs.cancel(job)
        return True
    stack = layer.id_data.paint_stack
    mip = job.mip if not force and active == job.owner else 0
    try:
        # Keep the new field private until its generation and target have been rechecked.
        if v2.tile_ids(stack) != (1001,):
            alpha, mip = None, 0  # sync_effects updates every bound tile, including a leading gap.
        else:
            alpha = material_eval.effective_mask(stack, layer, obj=stack.source_object, mip=mip, pad_creases=True, live_shader=True)
        if _jobs.current(job) and material_runtime.resolve(job) == layer:
            material_recipe.sync_effects(layer, alpha=alpha, preview=bool(mip))
        _jobs.complete(job, preview=bool(mip))
    except (ValueError, RuntimeError, MemoryError) as ex:
        _jobs.cancel(job)
        material_recipe.restore_effects(layer)
        print(f"Material Paint · {layer.id_data.name} · {ex}")
    return True


def _tick():
    # One layer per callback. Allow the window to repaint between jobs.
    if _step():
        return .001 if _jobs.pending else None
    return .02 if _jobs.pending else None


def flush():
    """Publish all final results before saving or explicit synchronous evaluation."""
    while _step(force=True):
        pass


@bpy.app.handlers.persistent
def painted(_scene, graph):
    if graph.id_type_updated('NODETREE'):
        trees = {u.id.original for u in graph.updates if isinstance(u.id, bpy.types.NodeTree)}
        for mat in bpy.data.materials:
            if mat.paint_stack.version == 2:
                for layer in mat.paint_stack.layers:
                    for effect in layer.effects:
                        if effect.curve_tree in trees:
                            queue(mat, effect_uid=effect.uid)
    if not (graph.id_type_updated('IMAGE') or graph.id_type_updated('OBJECT') or graph.id_type_updated('MESH')):
        return
    images, transforms, geometry = set(), set(), set()
    for update in graph.updates:
        if isinstance(update.id, bpy.types.Image):
            images.add(update.id.original)
        elif isinstance(update.id, bpy.types.Object):
            if update.is_updated_transform:
                transforms.add(update.id.original)
            if update.is_updated_geometry:
                geometry.add(update.id.original)
        elif isinstance(update.id, bpy.types.Mesh) and update.is_updated_geometry:
            geometry.add(update.id.original)
    if not (images or transforms or geometry):
        return
    for mat in bpy.data.materials:
        stack = mat.paint_stack
        if stack.version != 2:
            continue
        obj = stack.source_object
        if obj and obj.mode != 'EDIT' and (obj in geometry or obj.data in geometry):
            from .material_generators import CREASE_GENERATORS
            creases = [e.uid for layer in stack.layers for e in layer.effects
                       if e.enabled and e.kind == 'GENERATOR' and e.generator in CREASE_GENERATORS]
            if creases and geometry_changed(graph, obj, mat):
                _geometry_updates.add(mat.session_uid)
                for uid in creases:
                    queue(mat, effect_uid=uid)
        if images and any(image in images for layer in stack.layers
                          for image in (layer.coverage, layer.mask, layer.pigment, *paint_images(layer))):
            queue(mat, strokes=True)
        if transforms or images:
            for layer in stack.layers:
                for effect in layer.effects:
                    if effect.kind == 'FILL' and effect.mapping != 'NONE' and (
                            effect.texture in images or stack.source_object in transforms):
                        queue(mat, effect_uid=effect.uid)
        if stack.source_object in transforms:
            for layer in stack.layers:
                for effect in layer.effects:
                    if getattr(effect, 'kind', 'SOURCE') == 'GENERATOR' and effect.world:
                        queue(mat, effect_uid=effect.uid)


@bpy.app.handlers.persistent
def reset(_unused):
    _jobs.reset()
    _geometry_updates.clear()
    _geometry_keys.clear()
    from . import material_eval, material_generators
    material_generators._crease_cache.clear()
    material_eval.preview_cache.clear()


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
                for image in (layer.coverage, layer.pigment, layer.mask, *paint_images(layer)):
                    if image and image.is_editable and image.is_dirty and image.packed_file:
                        # The native writer stages all sources together and only clears dirty
                        # flags after a successful file replacement. Retain older build support.
                        if not hasattr(mat, "native_paint"):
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
        if bpy.app.timers.is_registered(_tick):
            bpy.app.timers.unregister(_tick)


class _AnchorAction:
    @classmethod
    def poll(cls, context):
        mat = getattr(context.object, "active_material", None)
        return bool(mat and mat.is_editable and mat.paint_stack.version == 2 and mat.paint_stack.active)


class MATERIAL_OT_anchor(_AnchorAction, bpy.types.Operator):
    """Expose the current layer under a stable name for references above it"""
    bl_idname = "material.paint_anchor"
    bl_label = "Name Anchor"
    bl_options = {'UNDO'}

    name: StringProperty(name="Anchor", options={'SKIP_SAVE'})

    def invoke(self, context, _event):
        layer = context.object.active_material.paint_stack.active
        self.name = layer.anchor_name or layer.name
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        stack = context.object.active_material.paint_stack
        name = self.name.strip()
        if not name or any(l != stack.active and l.anchor_name == name for l in stack.layers):
            self.report({'WARNING'}, "Choose a unique anchor name")
            return {'CANCELLED'}
        stack.active.anchor_name = name
        return {'FINISHED'}


class MATERIAL_OT_follow_reference(_AnchorAction, bpy.types.Operator):
    """Reveal this source or consumer, expanding its folders"""
    bl_idname = "material.paint_follow"
    bl_label = "Go to Layer"
    bl_options = {'UNDO'}

    uid: StringProperty(options={'SKIP_SAVE'})
    channel: StringProperty(options={'SKIP_SAVE'})

    def execute(self, context):
        from .material_layers import ancestors
        stack = context.object.active_material.paint_stack
        key = self.uid or stack.get("return_to", "")
        index = next((i for i, layer in enumerate(stack.layers) if layer.uid == key), None)
        if index is None or self.channel not in ("", "coverage", *v2.ROLES):
            return {'CANCELLED'}
        if "return_to" in stack:
            stack.inspection = 'MATERIAL'
            stack.solo = stack.get("previous_solo", "")
            del stack["return_to"]
        if self.channel:
            stack["return_to"] = stack.active.uid
            stack["previous_solo"] = stack.solo
            stack.solo = key
        stack.search = ""
        stack.active_index = index
        for group in ancestors(stack.active):
            group.collapsed = False
        if self.channel:
            stack.inspection = self.channel
        return {'FINISHED'}


def draw_links(layout, stack):
    layer = stack.active
    if "return_to" in stack:
        layout.operator("material.paint_follow", text="Return to Referencing Layer", icon='LOOP_BACK')
    uses = consumers(stack, layer.uid)
    layout.operator("material.paint_anchor", text=layer.anchor_name or "Name Anchor", icon='LINKED')
    if uses:
        layout.label(text="Used By")
        for consumer, effect in uses:
            op = layout.operator("material.paint_follow", text=consumer.name + " · " + effect.name,
                                 icon='FORWARD', translate=False)
            op.uid = consumer.uid
