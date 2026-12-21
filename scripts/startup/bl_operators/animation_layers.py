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
            meta["reference"] = frame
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


classes = (ANIM_OT_layer_control,)
