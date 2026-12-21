# SPDX-License-Identifier: GPL-2.0-or-later
"""Curves grooming commands. Persistent channels live on the source geometry."""

import bpy
import numpy as np
from bpy.props import EnumProperty, FloatProperty, IntProperty, StringProperty
from bpy.types import Operator


STACK = "_gu_groom"
BASE = ".groom_base_position"
IDS = ".groom_id"


def ranges(data):
    return [slice(c.first_point_index, c.first_point_index + c.points_length) for c in data.curves]


def read(data, name):
    attr = data.attributes[name]
    vector = attr.data_type == 'FLOAT_VECTOR'
    dtype = {'INT': np.int32, 'BOOLEAN': bool}.get(attr.data_type, np.float32)
    a = np.empty((len(attr.data), 3) if vector else len(attr.data), dtype=dtype)
    attr.data.foreach_get("vector" if vector else "value", a.ravel())
    return a


def write(data, name, values, domain='POINT'):
    a = np.asarray(values)
    kind = 'FLOAT_VECTOR' if a.ndim == 2 else ('INT' if a.dtype.kind in "iu" else 'FLOAT')
    attr = data.attributes.get(name) or data.attributes.new(name, kind, domain)
    attr.data.foreach_set("vector" if a.ndim == 2 else "value", a.astype(
        np.int32 if kind == 'INT' else np.float32, copy=False).ravel())


def selection(data):
    if ".selection" not in data.attributes:
        return np.ones(len(data.points), dtype=np.float32)
    mask = read(data, ".selection").astype(np.float32)
    if data.attributes[".selection"].domain == 'CURVE':
        mask = np.repeat(mask, [r.stop - r.start for r in ranges(data)])
    return np.clip(mask, 0, 1)


def unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


def basis(p):
    z = unit(p[1] - p[0])
    x = unit(np.cross(z, np.eye(3)[np.argmin(abs(z))]))
    return np.array((x, np.cross(z, x), z))


def local(data, delta, inverse=False):
    base = read(data, BASE)
    result = np.zeros_like(delta)
    for r in ranges(data):
        frame = basis(base[r])
        result[r] = delta[r] @ (frame if inverse else frame.T)
        result[r.start:r.start + 2] = 0
    return result


def constrain(data, points, base, matrix):
    # Rebuild from the bound tangent, preserving each rest length in solver space.
    for r in ranges(data):
        p, b = points[r], base[r]
        if np.array_equal(p, b):
            continue
        p[:2] = b[:2]
        edges = np.diff(p, axis=0)
        rest = np.diff(b, axis=0)
        lengths = np.linalg.norm(edges, axis=1)
        edges[lengths < 1e-9] = rest[lengths < 1e-9]
        edges *= (np.linalg.norm(rest @ matrix.T, axis=1) /
                  np.maximum(np.linalg.norm(edges @ matrix.T, axis=1), 1e-12))[:, None]
        p[2:] = p[1] + np.cumsum(edges[1:], axis=0)
    return points


def channel(i):
    return ".groom_delta_%d" % i


def mask_name(i):
    return ".groom_mask_%d" % i


def layer(stack, i):
    return stack["layer_%d" % i]


def allocate(data, stack, name, delta, mask):
    i = stack["next"]
    stack["next"] = i + 1
    stack["layer_%d" % i] = {"name": name, "strength": 1.0, "mute": False, "solo": False}
    write(data, channel(i), delta)
    write(data, mask_name(i), mask)
    stack["active"] = i
    return i


def evaluate(data, matrix):
    stack = data[STACK]
    base = read(data, BASE)
    delta = np.zeros_like(base)
    solo = any(layer(stack, i)["solo"] for i in stack["order"])
    for i in stack["order"]:
        item = layer(stack, i)
        if not item["mute"] and (not solo or item["solo"]):
            delta += read(data, channel(i)) * (read(data, mask_name(i)) * item["strength"])[:, None]
    return constrain(data, base + local(data, delta, True), base, matrix)


def capture(data, matrix, name="Style"):
    current = read(data, "position")
    if BASE not in data.attributes:
        write(data, BASE, current)
    if STACK not in data:
        if IDS not in data.attributes:
            write(data, IDS, np.arange(1, len(data.curves) + 1), 'CURVE')
        data[STACK] = {"next": 1, "active": 0}
        stack = data[STACK]
        i = allocate(data, stack, name, local(data, current - read(data, BASE)), np.ones(len(current)))
        stack["order"] = [i]
    else:
        stack = data[STACK]
        delta = current - evaluate(data, matrix)
        if np.max(abs(delta)) > 1e-6:
            i = allocate(data, stack, name, local(data, delta), np.ones(len(current)))
            stack["order"] = [*stack["order"], i]
    return stack


def writable(context):
    from bl_ui.properties_physics_common import physics_group
    obj = context.active_object
    if not obj or obj.type != 'CURVES' or not obj.data.is_editable or obj.data.users > 1:
        return False
    if context.mode == 'SCULPT_CURVES' and context.tool_settings.curves_sculpt.groom_state != 'OFF':
        return False
    cache = physics_group(context.scene, obj).point_cache
    return not (cache.is_baked or cache.is_baking or cache.use_external)


class SCULPT_CURVES_OT_groom_layer(Operator):
    bl_idname = "sculpt_curves.groom_layer"
    bl_label = "Groom Layer"
    bl_options = {'UNDO'}

    action: EnumProperty(items=[(s, s.title(), "") for s in (
        'CAPTURE', 'ADD', 'SELECT', 'EDIT', 'MUTE', 'SOLO', 'MASK', 'DUPLICATE', 'UP', 'DOWN', 'MERGE', 'REMOVE')])
    index: IntProperty(default=-1)
    name: StringProperty(name="Name", default="Style")
    strength: FloatProperty(name="Strength", min=0, max=1, default=1, subtype='FACTOR')

    @classmethod
    def poll(cls, context):
        return writable(context) and len(context.object.data.points) > 0

    def invoke(self, context, event):
        if self.action == 'EDIT':
            item = layer(context.object.data[STACK], self.index)
            self.name, self.strength = item["name"], item["strength"]
            return context.window_manager.invoke_props_dialog(self)
        return self.execute(context)

    def draw(self, context):
        self.layout.prop(self, "name")
        self.layout.prop(self, "strength")

    def execute(self, context):
        data = context.object.data
        if any(c.points_length < 2 for c in data.curves):
            self.report({'ERROR'}, "Each guide needs a root and a tangent")
            return {'CANCELLED'}
        matrix = np.array(context.object.matrix_world.to_3x3())
        stack = capture(data, matrix, self.name)
        order = list(stack["order"])
        i = self.index if self.index in order else stack["active"]
        item = layer(stack, i)
        k = order.index(i)
        stack["active"] = i
        action = self.action
        if action in {'SOLO', 'MUTE'}:
            key = action.lower()
            item[key] = not item[key]
        elif action == 'EDIT':
            item["name"], item["strength"] = self.name, self.strength
        elif action == 'MASK':
            write(data, mask_name(i), selection(data))
        elif action in {'UP', 'DOWN'}:
            dest = min(len(order) - 1, max(0, k + (1 if action == 'UP' else -1)))
            order.insert(dest, order.pop(k))
        elif action in {'ADD', 'DUPLICATE'}:
            copy = action == 'DUPLICATE'
            j = allocate(data, stack, item["name"] + " Copy" if copy else self.name,
                         read(data, channel(i)) if copy else np.zeros((len(data.points), 3)),
                         read(data, mask_name(i)) if copy else np.ones(len(data.points)))
            if copy:
                layer(stack, j)["strength"] = item["strength"]
            order.insert(k + 1, j)
        elif action in {'MERGE', 'REMOVE'} and len(order) > 1:
            if action == 'MERGE':
                if k == 0:
                    return {'CANCELLED'}
                j = order[k - 1]
                total = np.zeros_like(read(data, channel(i)))
                for key in (i, j):
                    entry = layer(stack, key)
                    if not entry["mute"]:
                        total += read(data, channel(key)) * (entry["strength"] * read(data, mask_name(key)))[:, None]
                write(data, channel(j), total)
                write(data, mask_name(j), np.ones(len(total)))
                layer(stack, j).update({"strength": 1.0, "mute": False})
            data.attributes.remove(data.attributes[channel(i)])
            data.attributes.remove(data.attributes[mask_name(i)])
            del stack["layer_%d" % i]
            order.remove(i)
            stack["active"] = order[max(0, k - 1)]
        stack["order"] = order
        write(data, "position", evaluate(data, matrix))
        data.update_tag()
        return {'FINISHED'}


def arc(p):
    return np.r_[0., np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]


def helix(p, radius, pitch, sign):
    # Parameterize by arc length. Leave the first segment fixed.
    x, y, z = basis(p)
    s = arc(p)
    h = pitch / (2 * np.pi)
    t = ((s - s[1]) / np.hypot(radius, h))[:, None]
    q = p[1] + x * radius * (np.cos(t) - 1) + y * sign * radius * np.sin(t) + z * h * t
    q[:2] = p[:2]
    return q


def style_write(context, points, name):
    data = context.object.data
    matrix = np.array(context.object.matrix_world.to_3x3())
    capture(data, matrix)
    write(data, "position", constrain(data, points, read(data, BASE), matrix))
    capture(data, matrix, name)
    data.update_tag()


class SCULPT_CURVES_OT_groom_shape(Operator):
    bl_idname = "sculpt_curves.groom_shape"
    bl_label = "Shape Selected Guides"
    bl_options = {'REGISTER', 'UNDO'}

    tool: EnumProperty(items=[(s, s.title(), "") for s in ('CURL', 'TWIST', 'STRAIGHTEN')])
    radius: FloatProperty(name="Radius", min=0.00001, default=0.01, subtype='DISTANCE')
    pitch: FloatProperty(name="Pitch", min=0.00001, default=0.04, subtype='DISTANCE')
    hand: EnumProperty(name="Handedness", items=[('RIGHT', "Right", ""), ('LEFT', "Left", "")])
    retention: FloatProperty(name="Retention", min=0, max=1, default=1, subtype='FACTOR')

    @classmethod
    def poll(cls, context):
        return writable(context)

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def draw(self, context):
        self.layout.prop(self, "tool")
        if self.tool == 'CURL':
            self.layout.prop(self, "radius")
        if self.tool != 'STRAIGHTEN':
            self.layout.prop(self, "pitch")
            self.layout.prop(self, "hand")
        self.layout.prop(self, "retention")

    def execute(self, context):
        data = context.object.data
        points = read(data, "position")
        mask = selection(data) * self.retention
        sign = 1 if self.hand == 'RIGHT' else -1
        strand = next((m for m in context.object.modifiers if m.type == 'STRAND'), None)
        if self.tool == 'TWIST' and (not strand or not strand.use_rods):
            self.report({'ERROR'}, "Enable oriented rods in Strand to edit material twist")
            return {'CANCELLED'}
        angles = read(data, ".groom_twist") if ".groom_twist" in data.attributes else np.zeros(len(points))
        for r in ranges(data):
            p = points[r]
            if len(p) < 3 or not mask[r].any():
                continue
            s = arc(p)
            weight = mask[r]
            if self.tool == 'TWIST':
                angles[r][2:] += (sign * 2 * np.pi * (s[2:] - s[1]) / self.pitch) * weight[2:]
                continue
            if self.tool == 'CURL':
                target = helix(p, self.radius, self.pitch, sign)
            else:
                target = p[0] + unit(p[1] - p[0]) * s[:, None]
                angles[r] *= 1 - weight
            p[2:] += (target[2:] - p[2:]) * weight[2:, None]
        if self.tool != 'TWIST':
            style_write(context, points, self.tool.title())
        if self.tool != 'CURL':
            write(data, ".groom_twist", angles)
        data.update_tag()
        return {'FINISHED'}



classes = (SCULPT_CURVES_OT_groom_shape, SCULPT_CURVES_OT_groom_layer,)
