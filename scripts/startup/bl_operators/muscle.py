# SPDX-License-Identifier: GPL-2.0-or-later
"""Muscle controls on the active tetrahedral body."""

import bpy
from bpy.props import EnumProperty, IntProperty, StringProperty
from bpy.types import Operator


def body(context):
    return next((m for m in context.object.modifiers if m.type == 'TETRAHEDRAL_SOFT_BODY'), None)


def writable(context):
    from bl_ui.properties_physics_common import physics_group
    obj = context.object
    return bool(obj and obj.type == 'MESH' and obj.is_editable and obj.data.is_editable and
                body(context) and body(context).use_activation and
                not physics_group(context.scene, obj).point_cache.is_baked)


def activation_weights(obj, modifier):
    """Normalize overlaps above unit coverage. Preserve fractional coverage elsewhere."""
    import numpy as np
    if not modifier.activation_regions:
        return np.ones(len(obj.data.vertices))
    regions = {}
    for region in modifier.activation_regions:
        group = obj.vertex_groups.get(region.vertex_group)
        if group:
            regions.setdefault(group.index, []).append(region.activation)
    result = np.zeros(len(obj.data.vertices))
    for vertex in obj.data.vertices:
        total = drive = 0.0
        for assignment in vertex.groups:
            for value in regions.get(assignment.group, ()):
                total += assignment.weight
                drive += assignment.weight * value
        result[vertex.index] = drive / max(1.0, total)
    return result


class OBJECT_OT_muscle_region(Operator):
    """Use applied tetrahedra for volume painting. X-Ray reveals interior points"""
    bl_idname = "object.muscle_region"
    bl_label = "Activation Region"
    bl_options = {'UNDO'}

    operation: EnumProperty(items=[(key, key.title(), "") for key in ('ADD', 'REMOVE', 'PAINT')])
    index: IntProperty(default=-1)
    name: StringProperty(name="Name", default="Region", maxlen=63)

    @classmethod
    def poll(cls, context):
        return writable(context)

    def invoke(self, context, event):
        if self.operation == 'ADD':
            return context.window_manager.invoke_props_dialog(self)
        return self.execute(context)

    def draw(self, context):
        self.layout.prop(self, "name")

    def execute(self, context):
        obj = context.object
        regions = body(context).activation_regions
        if self.operation == 'ADD':
            region = regions.new(name=self.name.strip() or "Region")
            region.vertex_group = obj.vertex_groups.new(name=region.name).name
            return {'FINISHED'}
        if not 0 <= self.index < len(regions):
            return {'CANCELLED'}
        region = regions[self.index]
        if self.operation == 'REMOVE':
            regions.remove(region)
            return {'FINISHED'}
        group = obj.vertex_groups.get(region.vertex_group)
        if not group or not any(key in obj.data.attributes for key in
                                (".blendphys_tet_center", ".blendphys_tet_ab")):
            self.report({'WARNING'}, "Apply Tetrahedralize and select a vertex group before painting")
            return {'CANCELLED'}
        if context.mode not in {'OBJECT', 'PAINT_WEIGHT'}:
            self.report({'WARNING'}, "Switch to Object or Weight Paint mode first")
            return {'CANCELLED'}
        obj.vertex_groups.active_index = group.index
        if context.mode == 'OBJECT':
            bpy.ops.object.mode_set(mode='WEIGHT_PAINT')
        brush = context.tool_settings.weight_paint.brush
        if brush and brush.is_editable:
            brush.falloff_shape = 'VOLUME'
        else:
            self.report({'WARNING'}, "Select a weight brush and choose Volume falloff")
        for area in context.screen.areas:
            if area.type == 'VIEW_3D':
                area.spaces.active.shading.show_xray = True
        self.report({'INFO'}, "Painting " + group.name)
        return {'FINISHED'}


classes = (OBJECT_OT_muscle_region,)
