# SPDX-License-Identifier: GPL-2.0-or-later
"""Author controls on native Action layers without adding channels to the animated slot."""

import uuid

import bpy
from bpy.props import EnumProperty, FloatProperty, IntProperty, StringProperty
from bpy.types import Operator


def current(context):
    action = getattr(context, "active_action", None)
    if action:
        return action
    obj = context.active_object
    return obj.animation_data.action if obj and obj.animation_data else None


def metadata(action, layer):
    return action.get("_gu_layers", {}).get(layer.name)


def action_time(context, action):
    adt = context.active_object.animation_data if context.active_object else None
    t = context.scene.frame_current_final
    if adt and adt.action == action and adt.use_tweak_mode:
        return adt.nla_tweak_strip_time_to_scene(t, invert=True)
    return t


class ANIM_OT_layer_control(Operator):
    bl_idname = "anim.layer_control"
    bl_label = "Layer Controls"
    bl_options = {'UNDO'}

    mode: EnumProperty(items=[(x, x.replace('_', ' ').title(), "") for x in (
        'BONES', 'PROPERTY', 'CLEAR_MASK', 'WEIGHT_KEY', 'DELETE_KEY', 'REFERENCE')])
    value: FloatProperty(name="Weight", min=0, max=1, default=1)
    channel: StringProperty(name="Property", default="location", description="RNA property name")

    @classmethod
    def poll(cls, context):
        action = current(context)
        return bool(action and action.is_editable and action.layers and
                    action.layers[action.layers.active_index].identifier)

    def invoke(self, context, event):
        action = current(context)
        if self.mode == 'WEIGHT_KEY':
            self.value = action.layers[action.layers.active_index].influence
        if self.mode in {'BONES', 'PROPERTY', 'WEIGHT_KEY'}:
            return context.window_manager.invoke_props_dialog(self)
        return self.execute(context)

    def draw(self, context):
        if self.mode == 'PROPERTY':
            self.layout.prop(self, "channel")
        self.layout.prop(self, "value", slider=True)

    def execute(self, context):
        action = current(context)
        layer = action.layers[action.layers.active_index]
        if layer.lock:
            self.report({'WARNING'}, "Unlock this layer to edit controls")
            return {'CANCELLED'}
        meta = metadata(action, layer)
        frame = action_time(context, action)
        if self.mode == 'BONES':
            bones = context.selected_pose_bones
            if not bones:
                self.report({'WARNING'}, "Select pose bones to include in this layer")
                return {'CANCELLED'}
            if "bones" not in meta:
                meta["bones"] = {}
            for bone in bones:
                if "_gu_mask_id" not in bone:
                    bone["_gu_mask_id"] = uuid.uuid4().hex
                meta["bones"][bone["_gu_mask_id"]] = self.value
            context.active_object.update_tag()
        elif self.mode == 'PROPERTY':
            if "properties" not in meta:
                meta["properties"] = {}
            meta["properties"][self.channel] = self.value
        elif self.mode == 'CLEAR_MASK':
            for key in ("bones", "properties"):
                if key in meta:
                    del meta[key]
        elif self.mode == 'REFERENCE':
            meta["reference"] = local_time(meta, frame)
        elif self.mode == 'WEIGHT_KEY':
            if "weights" not in meta:
                meta["weights"] = {}
            meta["weights"][str(float(frame))] = self.value
        elif self.mode == 'DELETE_KEY':
            key = str(float(frame))
            if key in meta.get("weights", {}):
                del meta["weights"][key]
        action.update_tag()
        return {'FINISHED'}


def new_layer(action, name):
    layer = action.layers.new(name, allow_multiple=True)
    strip = layer.strips.new(type='KEYFRAME')
    for slot in action.slots:
        strip.channelbags.new(slot)
    return layer


def copy_keys(source, target, mirror=False):
    for bag in source.strips[0].channelbags:
        dst = target.strips[0].channelbag(bag.slot, ensure=True)
        for curve in bag.fcurves:
            path = curve.data_path
            sign = 1
            if mirror:
                if path.startswith('pose.bones["'):
                    bone = path.split('"')[1]
                    path = path.replace('"' + bone + '"', '"' + bpy.utils.flip_name(bone) + '"', 1)
                channel = path.rsplit('.', 1)[-1]
                if curve.array_index in {'location': (0,), 'rotation_euler': (1, 2),
                                         'rotation_quaternion': (2, 3)}.get(channel, ()):
                    sign = -1
            copied = dst.fcurves.new_from_fcurve(curve, data_path=path)
            if sign < 0:
                for p in copied.keyframe_points:
                    p.co.y *= -1
                    p.handle_left.y *= -1
                    p.handle_right.y *= -1
                copied.update()


def duplicate(action, source, mirror=False):
    if mirror and any(c.modifiers or c.sampled_points for b in source.strips[0].channelbags for c in b.fcurves):
        raise ValueError("Bake sampled or modified curves before mirroring a layer")
    layer = new_layer(action, source.name + (" Mirror" if mirror else " Copy"))
    layer.mix_mode, layer.influence = source.mix_mode, source.influence
    for key, value in metadata(action, source).to_dict().items():
        if key != "uid":
            metadata(action, layer)[key] = value
    copy_keys(source, layer, mirror)
    return layer


class ANIM_OT_layer_edit(Operator):
    bl_idname = "anim.layer_edit"
    bl_label = "Edit Animation Layer"
    bl_options = {'UNDO'}

    operation: EnumProperty(items=[(x, x.title(), "") for x in (
        'ADD', 'REMOVE', 'DUPLICATE', 'UP', 'DOWN', 'SELECT', 'NEXT', 'PREVIOUS')])
    index: IntProperty(default=-1)

    @classmethod
    def poll(cls, context):
        action = current(context)
        return bool(action and action.is_editable and not action.override_library)

    def execute(self, context):
        action = current(context)
        layers = action.layers
        op = self.operation
        i = layers.active_index
        if op == 'ADD':
            new_layer(action, "Layer")
        elif op == 'SELECT':
            layers.active_index = self.index
        elif op in {'NEXT', 'PREVIOUS'}:
            layers.active_index += 1 if op == 'NEXT' else -1
        elif not layers or layers[i].lock:
            self.report({'WARNING'}, "Select an unlocked layer")
            return {'CANCELLED'}
        elif op == 'REMOVE':
            if len(layers) <= 1:
                return {'CANCELLED'}
            layers.remove(layers[i])
        elif op == 'DUPLICATE':
            try:
                duplicate(action, layers[i])
            except ValueError as ex:
                self.report({'WARNING'}, str(ex))
                return {'CANCELLED'}
        elif op in {'UP', 'DOWN'}:
            layers.move(i, min(len(layers)-1, max(0, i + (1 if op == 'UP' else -1))))
        action.update_tag()
        return {'FINISHED'}


class ANIM_UL_motion_layers(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        line = layout.row(align=True)
        for key, on, off in (("mute", 'HIDE_ON', 'HIDE_OFF'), ("solo", 'SOLO_ON', 'SOLO_OFF'),
                             ("lock", 'LOCKED', 'UNLOCKED')):
            line.prop(item, key, text="", icon=on if getattr(item, key) else off, emboss=False)
        line.prop(item, "name", text="", emboss=False)
        value = line.row(align=True)
        value.enabled = not item.lock
        value.prop(item, "influence", text="", slider=True)

    def filter_items(self, context, data, propname):
        return [], list(reversed(range(len(data.layers))))


class LayerPanel:
    bl_region_type = 'UI'
    bl_category = "Action"
    bl_label = "Layers"

    @classmethod
    def poll(cls, context):
        return context.space_data.mode in {'ACTION', 'FCURVES', 'TIMELINE'} and bool(current(context))

    def draw(self, context):
        layout = self.layout
        action = current(context)
        layers = action.layers
        i = layers.active_index
        row = layout.row()
        row.template_list("ANIM_UL_motion_layers", "", action, "layers", layers, "active_index",
                          rows=4, sort_lock=True)
        buttons = row.column(align=True)
        for op, icon in (('ADD', 'ADD'), ('REMOVE', 'REMOVE'), ('DUPLICATE', 'DUPLICATE'),
                         ('UP', 'TRIA_UP'), ('DOWN', 'TRIA_DOWN')):
            buttons.operator("anim.layer_edit", text="", icon=icon).operation = op
        if not layers or i < 0:
            return
        layer = layers[i]
        layout.label(text=("Locked" if layer.lock else "Keying") + " · " + layer.name,
                     icon='LOCKED' if layer.lock else 'KEY_HLT')
        settings = layout.column()
        settings.enabled = not layer.lock
        settings.prop(layer, "mix_mode", text="Blend")
        meta = metadata(action, layer)
        if meta:
            settings.operator("anim.layer_timing", text="Timing · Local %g" %
                              local_time(meta, action_time(context, action)), icon='TIME')
            if layer.mix_mode == 'ADD':
                settings.operator("anim.layer_control", text="Set Reference (%g)" %
                                  meta.get("reference", 0)).mode = 'REFERENCE'
            row = settings.row(align=True)
            row.operator("anim.layer_control", text="Key Weight", icon='KEY_HLT').mode = 'WEIGHT_KEY'
            row.operator("anim.layer_control", text="", icon='KEY_DEHLT').mode = 'DELETE_KEY'
            if meta.get("weights"):
                settings.label(text="%d weight keys" % len(meta["weights"]))
            row = settings.row(align=True)
            row.operator("anim.layer_control", text="Bones").mode = 'BONES'
            row.operator("anim.layer_control", text="Property").mode = 'PROPERTY'
            row.operator("anim.layer_control", text="", icon='X').mode = 'CLEAR_MASK'
            if "bones" in meta or "properties" in meta:
                settings.label(text="Mask · %d bones, %d properties" % (
                    len(meta.get("bones", {})), len(meta.get("properties", {}))))
        if meta and meta.get("group"):
            layout.label(text=meta["group"], icon='FILE_FOLDER')
        layout.operator_menu_enum("anim.layer_reuse", "operation", text="Layer Tools")
        layout.operator("anim.layer_ghost", text="Clear Ghost" if ghost_handle else "Ghost Lower Pose",
                        icon='GHOST_ENABLED')
        layout.popover(panel="ANIM_PT_layer_context", text="Other Channels", icon='FCURVE')


class ANIM_PT_layer_context(bpy.types.Panel):
    bl_space_type = 'DOPESHEET_EDITOR'
    bl_region_type = 'HEADER'
    bl_label = "Other Channels"

    def draw(self, context):
        action = current(context)
        if not action:
            return
        self.layout.label(text="Other Layers · Read Only")
        for i, layer in enumerate(action.layers):
            if i == action.layers.active_index or not layer.strips:
                continue
            self.layout.label(text=layer.name, icon='ACTION')
            for bag in layer.strips[0].channelbags:
                for curve in bag.fcurves:
                    self.layout.label(text="%s [%d]" % (curve.data_path, curve.array_index))


class DOPESHEET_PT_motion_layers(LayerPanel, bpy.types.Panel):
    bl_space_type = 'DOPESHEET_EDITOR'


class GRAPH_PT_motion_layers(LayerPanel, bpy.types.Panel):
    bl_space_type = 'GRAPH_EDITOR'


ghost_handle = None


def draw_ghost(uid, vertices):
    import gpu
    from gpu_extras.batch import batch_for_shader
    obj = bpy.context.active_object
    if not obj or obj.session_uid != uid:
        return
    shader = gpu.shader.from_builtin('UNIFORM_COLOR')
    shader.bind()
    shader.uniform_float("color", (.15, .75, 1, 1))
    batch_for_shader(shader, 'LINES', {"pos": vertices}).draw(shader)


class ANIM_OT_layer_ghost(Operator):
    """Snapshot the lower pose at this frame in the 3D Viewport"""
    bl_idname = "anim.layer_ghost"
    bl_label = "Toggle Lower Pose Ghost"

    def execute(self, context):
        global ghost_handle
        action, obj = current(context), context.active_object
        if ghost_handle:
            bpy.types.SpaceView3D.draw_handler_remove(ghost_handle, 'WINDOW')
            ghost_handle = None
        elif obj and action and action.layers.active_index > 0:
            from mathutils import Vector
            old = [(layer, layer.mute, layer.solo) for layer in action.layers]
            try:
                for i, (layer, mute, solo) in enumerate(old):
                    if i >= action.layers.active_index:
                        layer.mute = True
                        layer.solo = False
                context.view_layer.update()
                evaluated = obj.evaluated_get(context.evaluated_depsgraph_get())
                m = evaluated.matrix_world.copy()
                if obj.type == 'ARMATURE':
                    vertices = [m @ p for bone in evaluated.pose.bones for p in (bone.head, bone.tail)]
                else:
                    vertices = [m @ Vector(axis) for i in range(3)
                                for axis in ((0, 0, 0), tuple(.2 if j == i else 0 for j in range(3)))]
            finally:
                for layer, mute, solo in old:
                    layer.mute, layer.solo = mute, solo
                context.view_layer.update()
            ghost_handle = bpy.types.SpaceView3D.draw_handler_add(
                draw_ghost, (obj.session_uid, vertices), 'WINDOW', 'POST_VIEW')
        else:
            self.report({'WARNING'}, "Select a layer above the base")
            return {'CANCELLED'}
        for area in context.screen.areas:
            area.tag_redraw()
        return {'FINISHED'}


def local_time(meta, t):
    time = (t - meta.get("offset", 0)) * meta.get("speed", 1)
    start, end = meta.get("start", 0), meta.get("end", 0)
    if start < end and not start <= time <= end:
        time = start + (time-start) % (end-start)
    return time


class ANIM_OT_layer_timing(Operator):
    """Retiming applies after NLA. Raw F-Curve edits stay in local frames"""
    bl_idname = "anim.layer_timing"
    bl_label = "Layer Timing"
    bl_options = {'UNDO'}

    offset: FloatProperty(name="Offset")
    speed: FloatProperty(name="Speed", default=1, min=-100, max=100)
    start: FloatProperty(name="Loop Start")
    end: FloatProperty(name="Loop End", description="Equal start and end disable looping")

    poll = classmethod(ANIM_OT_layer_control.poll.__func__)

    def invoke(self, context, event):
        action = current(context)
        meta = metadata(action, action.layers[action.layers.active_index])
        for key in ("offset", "speed", "start", "end"):
            setattr(self, key, meta.get(key, 1 if key == 'speed' else 0))
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        action = current(context)
        layer = action.layers[action.layers.active_index]
        if layer.lock or self.end < self.start:
            self.report({'WARNING'}, "Unlock the layer and use an ordered loop range")
            return {'CANCELLED'}
        meta = metadata(action, layer)
        for key in ("offset", "speed", "start", "end"):
            meta[key] = getattr(self, key)
        action.update_tag()
        return {'FINISHED'}


def sample_channels(context, action, first, last, start, end, samples):
    """Sample stack through last, recording only paths contributed by the specified range."""
    targets = {}
    for layer in action.layers[first:last+1]:
        if not layer.strips:
            continue
        for bag in layer.strips[0].channelbags:
            if not bag.fcurves:
                continue
            slot = bag.slot
            users = [user for user in slot.users() if user.animation_data and
                     user.animation_data.action == action and user.animation_data.action_slot == slot]
            if not users:
                raise ValueError("Assign slot %s directly before baking" % slot.identifier)
            user = context.active_object if context.active_object in users else users[0]
            if user.animation_data.use_tweak_mode or (
                    user.animation_data.use_nla and any(not t.mute for t in user.animation_data.nla_tracks)):
                raise ValueError("Exit tweak mode and mute NLA tracks to bake only the Action")
            for curve in bag.fcurves:
                targets[slot.identifier, curve.data_path, curve.array_index] = user
    if not targets or start > end:
        raise ValueError("Choose a nonempty layer and an ordered frame range")
    scene = context.scene
    current_frame = scene.frame_current, scene.frame_subframe
    excluded = [(layer, layer.mute) for layer in action.layers[last+1:]]
    values = {key: [] for key in targets}
    try:
        for layer, mute in excluded:
            layer.mute = True
        for tick in range(start*samples, end*samples+1):
            frame, part = divmod(tick, samples)
            scene.frame_set(frame, subframe=part/samples)
            graph = context.evaluated_depsgraph_get()
            for key, user in targets.items():
                slot, path, index = key
                value = user.evaluated_get(graph).path_resolve(path)
                if not isinstance(value, (int, float)):
                    value = value[index]
                values[key].append((tick/samples, float(value)))
    finally:
        for layer, mute in excluded:
            layer.mute = mute
        scene.frame_set(current_frame[0], subframe=current_frame[1])
    return values


def write_samples(strip, slots, values):
    for (identifier, path, index), samples in values.items():
        bag = strip.channelbag(slots[identifier], ensure=True)
        curve = bag.fcurves.new(data_path=path, index=index)
        curve.keyframe_points.add(len(samples))
        curve.keyframe_points.foreach_set("co", [v for pair in samples for v in pair])
        for point in curve.keyframe_points:
            point.interpolation = 'LINEAR'
        curve.update()


def bake_copy(context, action, start, end, samples=2, merge=False):
    last = action.layers.active_index if merge else len(action.layers)-1
    if merge and (last < 1 or any(l.solo for l in action.layers)):
        raise ValueError("Choose a layer above the base and clear solo before merging")
    first = last-1 if merge else 0
    values = sample_channels(context, action, first, last, start, end, samples)
    if merge:
        result = action.copy()
        result.name = action.name + " Merged"
        for i in (last, first):
            result.layers.remove(result.layers[i])
        layer = new_layer(result, "Merged")
        result.layers.move(len(result.layers)-1, first)
        strip = layer.strips[0]
    else:
        result = bpy.data.actions.new(action.name + " Baked")
        for slot in action.slots:
            dst = result.slots.new(slot.target_id_type, slot.name_display)
            dst.identifier = slot.identifier
        strip = result.layers.new("Base").strips.new(type='KEYFRAME')
    try:
        write_samples(strip, {s.identifier: s for s in result.slots}, values)
    except Exception:
        bpy.data.actions.remove(result)
        raise
    result.use_fake_user = True
    return result


class ANIM_OT_layer_reuse(Operator):
    """Create reusable motion without replacing the assigned Action"""
    bl_idname = "anim.layer_reuse"
    bl_label = "Layer Tools"
    bl_options = {'UNDO'}

    operation: EnumProperty(items=[(x, label, "") for x, label in (
        ('GROUP', "Group Layers"), ('TOGGLE', "Toggle Group Mute"), ('MIRROR', "Mirror Copy"),
        ('EXTRACT', "Extract Action"), ('MERGE', "Merge Down in Copy"), ('BAKE', "Bake New Action"))])
    group: StringProperty(name="Group", default="Motion")
    count: IntProperty(name="Layers Including Active and Below", min=1, default=2)
    start: IntProperty(name="Start", default=1)
    end: IntProperty(name="End", default=250)
    samples: IntProperty(name="Samples per Frame", min=1, max=16, default=2)

    @classmethod
    def poll(cls, context):
        action = current(context)
        return bool(action and action.is_editable and action.layers and not action.override_library)

    def invoke(self, context, event):
        if self.operation in {'BAKE', 'MERGE', 'GROUP'}:
            self.start, self.end = context.scene.frame_start, context.scene.frame_end
            return context.window_manager.invoke_props_dialog(self)
        return self.execute(context)

    def draw(self, context):
        keys = ("group", "count") if self.operation == 'GROUP' else ("start", "end", "samples")
        for key in keys:
            self.layout.prop(self, key)

    def execute(self, context):
        action = current(context)
        index = action.layers.active_index
        layer = action.layers[index]
        op = self.operation
        try:
            if op == 'GROUP':
                members = action.layers[max(0, index+1-self.count):index+1]
                if not all(metadata(action, item) for item in members):
                    raise ValueError("Add a layer before grouping")
                for item in members:
                    metadata(action, item)["group"] = self.group
            elif op == 'TOGGLE':
                group = (metadata(action, layer) or {}).get("group")
                if not group:
                    raise ValueError("Group layers first")
                mute = not layer.mute
                for item in action.layers:
                    if (metadata(action, item) or {}).get("group") == group:
                        item.mute = mute
            elif op == 'MIRROR':
                duplicate(action, layer, mirror=True)
            elif op == 'EXTRACT':
                result = action.copy()
                result.name = action.name + " " + layer.name
                for i in reversed(range(len(result.layers))):
                    if i != index:
                        result.layers.remove(result.layers[i])
                result.use_fake_user = True
                self.report({'INFO'}, "Created " + result.name)
            else:
                result = bake_copy(context, action, self.start, self.end, self.samples, op == 'MERGE')
                self.report({'INFO'}, "Created " + result.name)
        except (ValueError, TypeError, IndexError, RuntimeError) as error:
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}
        action.update_tag()
        return {'FINISHED'}


classes = (ANIM_OT_layer_reuse, ANIM_OT_layer_timing, ANIM_OT_layer_edit, ANIM_OT_layer_ghost, ANIM_UL_motion_layers, ANIM_PT_layer_context, DOPESHEET_PT_motion_layers, GRAPH_PT_motion_layers, ANIM_OT_layer_control,)
