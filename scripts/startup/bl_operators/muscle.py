# SPDX-License-Identifier: GPL-2.0-or-later
"""Muscle controls on the active tetrahedral body."""

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty, StringProperty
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


AXIS = "muscle_fiber_axis"
TOPOLOGY = "_gu_fiber_topology"


def topology(mesh):
    from hashlib import blake2b
    from array import array
    h = blake2b(digest_size=16)
    h.update(repr((len(mesh.vertices), len(mesh.edges), len(mesh.polygons))).encode())
    data = array('i', [0]) * (len(mesh.edges) * 2)
    mesh.edges.foreach_get("vertices", data)
    h.update(data)
    for name in (".blendphys_tet_center", ".blendphys_tet_ab", ".blendphys_tet_cd"):
        if name in mesh.attributes:
            values = mesh.attributes[name].data
            width = 1 if name == ".blendphys_tet_center" else 2
            data = array('i', [0]) * (len(values) * width)
            values.foreach_get("value", data)
            h.update(data)
    return h.hexdigest()


def paint_axes(mesh, center, radius, axis, strength, smooth=False, fallback=None, falloff='LINEAR'):
    """Treat the two ends of a fiber as equivalent when mixing directions."""
    from mathutils import Vector
    attr = mesh.attributes.get(AXIS)
    if attr is None:
        attr = mesh.attributes.new(AXIS, 'FLOAT_VECTOR', 'POINT')
    data = attr.data
    changes = {}
    neighbors = {}
    if smooth:
        for edge in mesh.edges:
            a, b = edge.vertices
            neighbors.setdefault(a, []).append(b)
            neighbors.setdefault(b, []).append(a)
    for v in mesh.vertices:
        distance = (v.co - center).length
        if distance >= radius:
            continue
        old = data[v.index].vector.normalized()
        if old.length_squared < 1e-10 and fallback is not None:
            old = fallback.normalized()
        if smooth:
            target = Vector((0, 0, 0))
            for i in neighbors.get(v.index, ()):
                other = data[i].vector
                target += -other if other.dot(target) < 0 else other
            if target.length_squared < 1e-10:
                continue
            target.normalize()
        else:
            target = axis.normalized()
        if old.dot(target) < 0:
            target = -target
        factor = 1 - distance/radius
        if falloff == 'SMOOTH':
            factor = factor*factor*(3 - 2*factor)
        elif falloff == 'CONSTANT':
            factor = 1
        changes[v.index] = old.lerp(target, strength * factor).normalized()
    for i, value in changes.items():
        data[i].vector = value
    mesh.update()


def viewport(context, event):
    for area in context.screen.areas:
        if area.type != 'VIEW_3D':
            continue
        for region in area.regions:
            x, y = event.mouse_x - region.x, event.mouse_y - region.y
            if region.type == 'WINDOW' and 0 <= x < region.width and 0 <= y < region.height:
                return region, area.spaces.active.region_3d, (x, y)
    return None


class OBJECT_OT_muscle_axes(Operator):
    """Drag across the resting mesh in a 3D View. Shift smooths nearby axes"""
    bl_idname = "object.muscle_axes"
    bl_label = "Paint Fiber Direction"
    bl_options = {'UNDO'}

    radius: FloatProperty(name="Size", default=.025, min=.00001, subtype='DISTANCE')
    strength: FloatProperty(name="Strength", default=1, min=.01, max=1, subtype='FACTOR')
    use_pressure_size: BoolProperty(name="Size Pressure")
    use_pressure_strength: BoolProperty(name="Strength Pressure")
    falloff: EnumProperty(name="Falloff", items=[('SMOOTH', "Smooth", ""), ('LINEAR', "Linear", ""),
                                                ('CONSTANT', "Constant", "")])
    clear: BoolProperty(default=False, options={'HIDDEN'})

    @classmethod
    def poll(cls, context):
        return writable(context) and context.mode == 'OBJECT'

    def draw(self, context):
        for prop, toggle in (("radius", "use_pressure_size"), ("strength", "use_pressure_strength")):
            row = self.layout.row(align=True)
            row.prop(self, prop)
            row.prop(self, toggle, text="", icon='STYLUS_PRESSURE')
        self.layout.prop(self, "falloff")

    def invoke(self, context, event):
        if self.clear:
            return context.window_manager.invoke_confirm(self, event, title="Clear painted axes?")
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        from mathutils.bvhtree import BVHTree
        obj = context.object
        mesh = obj.data
        if self.clear:
            if AXIS in mesh.attributes:
                mesh.attributes.remove(mesh.attributes[AXIS])
            if TOPOLOGY in mesh:
                del mesh[TOPOLOGY]
            return {'FINISHED'}
        attr = mesh.attributes.get(AXIS)
        if attr and (attr.domain != 'POINT' or attr.data_type != 'FLOAT_VECTOR'):
            self.report({'ERROR'}, "Fiber attribute must be a point vector")
            return {'CANCELLED'}
        self.signature = topology(mesh)
        if attr and mesh.get(TOPOLOGY) != self.signature:
            self.report({'WARNING'}, "Topology changed. Clear the old axes before painting")
            return {'CANCELLED'}
        self.backup = [item.vector.copy() for item in attr.data] if attr else None
        self.tree = BVHTree.FromPolygons([v.co for v in mesh.vertices], [p.vertices[:] for p in mesh.polygons])
        self.previous = None
        self.pressed = False
        self.changed = False
        self.obj = obj
        if not _overlay or _overlay[1] != (obj.session_uid, 'AXES'):
            bpy.ops.object.muscle_overlay(mode='AXES')
        context.workspace.status_text_set("Drag to paint fiber direction    Shift smooth    Enter finish    Esc cancel")
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def modal(self, context, event):
        from bpy_extras import view3d_utils
        mesh = self.obj.data
        if event.type in {'ESC', 'RIGHTMOUSE', 'RET', 'NUMPAD_ENTER'}:
            context.workspace.status_text_set(None)
            if event.type in {'ESC', 'RIGHTMOUSE'}:
                if self.changed:
                    attr = mesh.attributes[AXIS]
                    if self.backup is None:
                        mesh.attributes.remove(attr)
                    else:
                        for item, value in zip(attr.data, self.backup):
                            item.vector = value
                    mesh.update()
                return {'CANCELLED'}
            if self.changed:
                mesh[TOPOLOGY] = self.signature
            return {'FINISHED'}
        if event.type == 'LEFTMOUSE':
            self.pressed = event.value == 'PRESS'
            self.previous = None
        if not self.pressed or event.type not in {'LEFTMOUSE', 'MOUSEMOVE'}:
            return {'PASS_THROUGH'} if event.type in {'MIDDLEMOUSE', 'WHEELUPMOUSE', 'WHEELDOWNMOUSE'} else {'RUNNING_MODAL'}
        view = viewport(context, event)
        if view:
            inv = self.obj.matrix_world.inverted_safe()
            origin = inv @ view3d_utils.region_2d_to_origin_3d(*view)
            ray = inv.to_3x3() @ view3d_utils.region_2d_to_vector_3d(*view)
            hit = self.tree.ray_cast(origin, ray)[0]
            if hit is not None and self.previous is not None and (hit-self.previous).length > 1e-7:
                pressure = event.pressure if event.is_tablet else 1.0
                radius = self.radius * (pressure if self.use_pressure_size else 1)
                strength = self.strength * (pressure if self.use_pressure_strength else 1)
                if radius > 0 and strength > 0:
                    paint_axes(mesh, hit, radius, hit-self.previous, strength, event.shift,
                               body(context).fiber_direction, self.falloff)
                    self.changed = True
            self.previous = hit
        return {'RUNNING_MODAL'}


_overlay = None


def tissue_metrics(obj, mod, graph):
    """Compare the evaluated mesh to applied rest cells in local coordinates."""
    import numpy as np
    mesh = obj.data
    attrs = mesh.attributes
    if ".blendphys_tet_ab" in attrs and ".blendphys_tet_cd" in attrs:
        cells = [(*a.value, *b.value) for a, b in zip(attrs[".blendphys_tet_ab"].data,
                                                     attrs[".blendphys_tet_cd"].data) if a.value[0] >= 0]
    elif ".blendphys_tet_center" in attrs:
        cells = [(*p.vertices, c.value) for p, c in zip(mesh.polygons, attrs[".blendphys_tet_center"].data)
                 if c.value >= 0 and len(p.vertices) == 3]
    else:
        return None
    evaluated = obj.evaluated_get(graph).data
    if not cells or len(evaluated.vertices) != len(mesh.vertices):
        return None
    cells = np.asarray(cells)
    if cells.min() < 0 or cells.max() >= len(mesh.vertices):
        return None

    def edges(data):
        points = np.array([v.co[:] for v in data.vertices])[cells]
        return (points[:, 1:] - points[:, :1]).transpose(0, 2, 1)

    base = edges(mesh)
    determinant = np.linalg.det(base)
    if np.any(abs(determinant) < 1e-18):
        return None
    weights = abs(determinant)
    current = edges(evaluated)
    direction = np.tile(mod.fiber_direction[:], (len(cells), 1))
    attr = attrs.get(AXIS)
    if attr and attr.domain == 'POINT' and attr.data_type == 'FLOAT_VECTOR':
        axes = np.array([item.vector[:] for item in attr.data])[cells]
        total = np.zeros_like(direction)
        for corner in range(4):
            vector = axes[:, corner]
            vector = vector / np.maximum(np.linalg.norm(vector, axis=1, keepdims=True), 1e-12)
            total += np.where(np.sum(total*vector, axis=1, keepdims=True) < 0, -vector, vector)
        direction = np.where(np.linalg.norm(total, axis=1, keepdims=True) > 1e-10, total, direction)
    norm = np.linalg.norm(direction, axis=1)
    if not np.all(norm):
        return None
    change = current @ np.linalg.inv(base)
    fiber = np.einsum("ijk,ik->ij", change, direction / norm[:, None])
    target = mod.activation * mod.fiber_contraction * activation_weights(obj, mod)[cells].mean(axis=1)
    return tuple(np.average(values, weights=weights) for values in
                 (target, 1 - np.linalg.norm(fiber, axis=1), np.linalg.det(change) - 1))


def draw_metrics(uid, mode):
    import blf
    obj = bpy.context.active_object
    if not obj or obj.session_uid != uid or not body(bpy.context):
        return
    values = tissue_metrics(obj, body(bpy.context), bpy.context.evaluated_depsgraph_get())
    text = ("Target %.2f%%    Measured %.2f%%    Volume %+.2f%%" % tuple(v*100 for v in values)
            if values else "Apply valid tetrahedra and set a fiber direction")
    blf.position(0, 24, 55, 0)
    blf.size(0, 15)
    blf.color(0, 1, .85, .45, 1)
    blf.draw(0, text)


def draw_overlay(uid, mode):
    import gpu
    from gpu_extras.batch import batch_for_shader
    obj = bpy.context.active_object
    if not obj or obj.session_uid != uid:
        return
    mod = body(bpy.context)
    if not mod or not mod.use_activation:
        return
    mesh = obj.data
    attr = mesh.attributes.get(AXIS)
    if attr and (attr.domain != 'POINT' or attr.data_type != 'FLOAT_VECTOR'):
        return
    coords, colors = [], []
    weights = activation_weights(obj, mod) if mode == 'WEIGHTS' else None
    scale = max(obj.dimensions) * .023 / max(.0001, max(abs(x) for x in obj.scale))
    for v in mesh.vertices:
        if mode == 'AXES':
            axis = attr.data[v.index].vector if attr else mod.fiber_direction
            if axis.length_squared < 1e-10:
                axis = mod.fiber_direction
            offset = axis.normalized() * scale
            coords.extend((obj.matrix_world @ (v.co-offset), obj.matrix_world @ (v.co+offset)))
            colors.extend([(1, .62, .08, 1)] * 2)
        else:
            value = weights[v.index] * mod.activation
            coords.append(obj.matrix_world @ v.co)
            colors.append((value, .12, 1-value, 1))
    shader = gpu.shader.from_builtin('SMOOTH_COLOR')
    batch = batch_for_shader(shader, 'LINES' if mode == 'AXES' else 'POINTS',
                             {"pos": coords, "color": colors})
    try:
        gpu.state.point_size_set(5)
        batch.draw(shader)
    finally:
        gpu.state.point_size_set(1)


class OBJECT_OT_muscle_overlay(Operator):
    """View rest axes or effective activation from blue (passive) to red (fully active)"""
    bl_idname = "object.muscle_overlay"
    bl_label = "Muscle Overlay"

    mode: EnumProperty(items=[('AXES', "Axes", ""), ('WEIGHTS', "Activation", ""), ('STATS', "Response", "")])

    def execute(self, context):
        global _overlay
        current = (context.object.session_uid, self.mode)
        previous = _overlay
        if previous:
            bpy.types.SpaceView3D.draw_handler_remove(previous[0], 'WINDOW')
            _overlay = None
        if not previous or previous[1] != current:
            metrics = self.mode == 'STATS'
            handle = bpy.types.SpaceView3D.draw_handler_add(
                draw_metrics if metrics else draw_overlay, current, 'WINDOW', 'POST_PIXEL' if metrics else 'POST_VIEW')
            _overlay = handle, current
        for area in context.screen.areas:
            if area.type == 'VIEW_3D':
                area.tag_redraw()
        return {'FINISHED'}


def reads_body(rig, obj, seen):
    """Reject explicit pose dependency paths back to the simulated mesh."""
    if rig == obj:
        return True
    if not rig or rig in seen:
        return False
    seen.add(rig)
    sources = [rig.parent]
    owners = [rig]
    if rig.pose:
        owners.extend(rig.pose.bones)
    for owner in owners:
        for constraint in owner.constraints:
            for prop in constraint.bl_rna.properties:
                if prop.type == 'POINTER' and prop.identifier != 'rna_type':
                    target = getattr(constraint, prop.identifier)
                    if isinstance(target, bpy.types.Object):
                        sources.append(target)
            for item in getattr(constraint, "targets", ()):
                sources.append(item.target)
    if rig.animation_data:
        for curve in rig.animation_data.drivers:
            for variable in curve.driver.variables:
                sources.extend(t.id for t in variable.targets if isinstance(t.id, bpy.types.Object))
    return any(reads_body(source, obj, seen) for source in sources)


class OBJECT_OT_muscle_driver(Operator):
    """Drive activation before simulation. Adjust the response curve in the Drivers editor"""
    bl_idname = "object.muscle_driver"
    bl_label = "Drive Activation"
    bl_options = {'UNDO'}

    index: IntProperty(default=-1, options={'HIDDEN'})
    source: EnumProperty(items=[('ANGLE', "Pose Angle", "Local rotation around a rest axis"),
                                ('PROPERTY', "Rig Property", "Numeric custom property on the armature object")])
    rig: StringProperty(name="Armature")
    bone: StringProperty(name="Bone")
    axis: EnumProperty(items=[(x, x, "") for x in "XYZ"])
    relaxed: FloatProperty(name="Relaxed", subtype='ANGLE')
    flexed: FloatProperty(name="Flexed", default=1.57079633, subtype='ANGLE')
    control: StringProperty(name="Property", default="Flex")

    @classmethod
    def poll(cls, context):
        return writable(context)

    def invoke(self, context, event):
        for pin in body(context).pin_groups:
            if pin.object and pin.object.type == 'ARMATURE':
                self.rig, self.bone = pin.object.name, pin.bone
        return context.window_manager.invoke_props_dialog(self)

    def draw(self, context):
        layout = self.layout
        layout.prop(self, "source")
        layout.prop_search(self, "rig", context.scene, "objects")
        rig = context.scene.objects.get(self.rig)
        if self.source == 'PROPERTY':
            layout.prop(self, "control")
        elif rig and rig.pose:
            layout.prop_search(self, "bone", rig.pose, "bones")
            layout.prop(self, "axis", expand=True)
            layout.prop(self, "relaxed")
            layout.prop(self, "flexed")

    def execute(self, context):
        rig = context.scene.objects.get(self.rig)
        obj = context.object
        mod = body(context)
        if not rig or rig.type != 'ARMATURE' or reads_body(rig, obj, set()):
            self.report({'WARNING'}, "Choose an armature independent of the simulated body")
            return {'CANCELLED'}
        if self.index >= len(mod.activation_regions):
            return {'CANCELLED'}
        target = mod if self.index < 0 else mod.activation_regions[self.index]
        path = target.path_from_id("activation")
        if obj.animation_data and obj.animation_data.drivers.find(path):
            self.report({'WARNING'}, "Remove the existing driver before adding another")
            return {'CANCELLED'}
        if self.source == 'ANGLE':
            if self.bone not in rig.pose.bones or abs(self.flexed - self.relaxed) < 1e-5:
                self.report({'WARNING'}, "Choose a bone and two distinct angles")
                return {'CANCELLED'}
        else:
            if not self.control or not isinstance(rig.get(self.control, 0), (int, float)):
                self.report({'WARNING'}, "Choose a numeric rig property")
                return {'CANCELLED'}
            if self.control not in rig:
                if not rig.is_editable:
                    self.report({'WARNING'}, "Choose an existing property on this linked rig")
                    return {'CANCELLED'}
                rig[self.control] = 0.0
                rig.id_properties_ui(self.control).update(min=0., max=1.)
                rig.update_tag()
                context.view_layer.update()
        curve = obj.driver_add(path)
        curve.driver.type = 'AVERAGE'
        var = curve.driver.variables.new()
        var.name = "flex"
        var.type = 'TRANSFORMS' if self.source == 'ANGLE' else 'SINGLE_PROP'
        source = var.targets[0]
        source.id = rig
        if self.source == 'ANGLE':
            source.bone_target = self.bone
            source.transform_type = "ROT_" + self.axis
            source.transform_space = 'LOCAL_SPACE'
            source.rotation_mode = "SWING_TWIST_" + self.axis
            lo, hi = self.relaxed, self.flexed
        else:
            source.data_path = '["%s"]' % bpy.utils.escape_identifier(self.control)
            lo, hi = 0., 1.
        for modifier in list(curve.modifiers):
            curve.modifiers.remove(modifier)
        for x, y in ((lo, 0), (hi, 1)):
            curve.keyframe_points.insert(x, y).interpolation = 'LINEAR'
        curve.extrapolation = 'CONSTANT'
        curve.update()
        obj.update_tag()
        return {'FINISHED'}


class OBJECT_OT_muscle_pulse(Operator):
    """Add a masked contraction with an editable fade to the object's current Action"""
    bl_idname = "object.muscle_pulse"
    bl_label = "Add Activation Layer"
    bl_options = {'UNDO'}

    start: IntProperty(name="Start", default=1)
    duration: IntProperty(name="Duration", default=16, min=2)
    strength: FloatProperty(name="Peak Activation", default=1, min=0, max=1, subtype='FACTOR')

    @classmethod
    def poll(cls, context):
        return writable(context)

    def invoke(self, context, event):
        self.start = context.scene.frame_current
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        from bl_operators.animation_layers import metadata, new_layer
        obj = context.object
        mod = body(context)
        path = mod.path_from_id("activation")
        adt = obj.animation_data
        if adt and (adt.drivers.find(path) or adt.use_tweak_mode):
            self.report({'WARNING'}, "Remove the global activation driver and exit NLA tweak mode first")
            return {'CANCELLED'}
        if adt and adt.action:
            action, slot = adt.action, adt.action_slot
            if (not action.is_editable or action.override_library or not slot or not action.layers or
                    not action.layers[0].strips or any(layer.solo for layer in action.layers)):
                self.report({'WARNING'}, "Choose an editable Action slot with a base strip and clear solo")
                return {'CANCELLED'}
            base = action.layers[0]
            bag = base.strips[0].channelbag(slot)
            if not bag or not any(c.data_path == path for c in bag.fcurves):
                if base.lock or base.mute:
                    self.report({'WARNING'}, "Key the resting activation on the base first")
                    return {'CANCELLED'}
                bag = base.strips[0].channelbag(slot, ensure=True)
                bag.fcurves.new(data_path=path).keyframe_points.insert(self.start, mod.activation)
        else:
            if not mod.keyframe_insert("activation", frame=self.start):
                return {'CANCELLED'}
            action, slot = obj.animation_data.action, obj.animation_data.action_slot
        layer = new_layer(action, "Muscle Activation")
        bag = layer.strips[0].channelbag(slot)
        curve = bag.fcurves.new(data_path=path)
        curve.keyframe_points.insert(self.start, self.strength)
        meta = metadata(action, layer)
        meta["properties"] = {"activation": 1.0}
        meta["weights"] = {str(float(self.start)): 0.,
                           str(self.start + self.duration / 2): 1.,
                           str(float(self.start + self.duration)): 0.}
        action.update_tag()
        return {'FINISHED'}


classes = (
    OBJECT_OT_muscle_pulse,
    OBJECT_OT_muscle_driver,
    OBJECT_OT_muscle_region,
    OBJECT_OT_muscle_axes,
    OBJECT_OT_muscle_overlay,
)
