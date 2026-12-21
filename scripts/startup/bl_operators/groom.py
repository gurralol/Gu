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


def remap_points(values, old_arc, new_arc, discrete=False):
    """Sample point data in normalized arc length, preserving each marked attachment."""
    if discrete:
        result = np.zeros((len(new_arc), *values.shape[1:]), dtype=values.dtype)
        for i in np.flatnonzero(values):
            result[np.argmin(abs(new_arc - old_arc[i]))] = values[i]
        return result
    if values.ndim == 2:
        return np.column_stack([np.interp(new_arc, old_arc, col) for col in values.T])
    return np.interp(new_arc, old_arc, values)


class SCULPT_CURVES_OT_groom_topology(Operator):
    bl_idname = "sculpt_curves.groom_topology"
    bl_label = "Edit Guide Topology"
    bl_options = {'UNDO'}

    action: EnumProperty(items=[(s, s.title(), "") for s in ('CUT', 'GROW', 'SPLIT', 'DELETE')])
    count: IntProperty(name="Points", min=1, max=512, default=3)
    backup: bpy.props.BoolProperty(name="Keep Hidden Backup", default=True)
    spread: FloatProperty(name="Split Width", default=0.005, min=0, subtype='DISTANCE')

    @classmethod
    def poll(cls, context):
        return writable(context) and len(context.object.data.curves) > 0

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def draw(self, context):
        self.layout.prop(self, "action")
        if self.action in {'CUT', 'GROW'}:
            self.layout.prop(self, "count")
        if self.action == 'SPLIT':
            self.layout.prop(self, "spread")
        self.layout.prop(self, "backup")

    def execute(self, context):
        obj = context.object
        data = obj.data
        mask = selection(data)
        slices = ranges(data)
        chosen = [i for i, r in enumerate(slices) if mask[r].any()]
        if not chosen or (self.action == 'DELETE' and len(chosen) == len(slices)):
            self.report({'ERROR'}, "Select guides and leave at least one guide after deletion")
            return {'CANCELLED'}
        if self.backup:
            copy = obj.copy()
            copy.data = data.copy()
            copy.name = obj.name + " before " + self.action.title()
            context.collection.objects.link(copy)
            copy.hide_render = True
            copy.hide_viewport = True
            copy.hide_set(True)
        matrix = np.array(obj.matrix_world.to_3x3())
        stack = capture(data, matrix)
        ids = read(data, IDS)
        stack["next_id"] = max(stack.get("next_id", 1), int(max(ids)) + 1)
        if self.action == 'DELETE':
            data.remove_curves(indices=chosen)
        elif self.action == 'SPLIT':
            # Fork at the original binding. Never fabricate a surface UV for a detached tip.
            attrs = [a.name for a in data.attributes if a.data_type in
                     {'FLOAT', 'FLOAT_VECTOR', 'BOOLEAN', 'INT', 'FLOAT2', 'INT8'}]
            data.add_curves([slices[i].stop - slices[i].start for i in chosen])
            new_ranges = ranges(data)
            for k, i in enumerate(chosen):
                j = len(slices) + k
                src, dst = slices[i], new_ranges[j]
                for name in attrs:
                    a = data.attributes[name]
                    field = "vector" if a.data_type in {'FLOAT_VECTOR', 'FLOAT2'} else "value"
                    if a.domain == 'CURVE':
                        setattr(a.data[j], field, getattr(a.data[i], field))
                    else:
                        for x, y in zip(range(src.start, src.stop), range(dst.start, dst.stop)):
                            setattr(a.data[y], field, getattr(a.data[x], field))
                data.attributes[IDS].data[j].value = stack["next_id"]
                stack["next_id"] += 1
            for name in ("position", BASE):
                p = read(data, name)
                for dst in new_ranges[len(slices):]:
                    q = p[dst]
                    q[2:] += np.linspace(0, self.spread, len(q)-1)[1:, None] * basis(q)[0]
                write(data, name, p)
        else:
            sizes = [r.stop - r.start for r in slices]
            source = {int(ids[i]): r for i, r in enumerate(slices)}
            pins = {a.point_attribute for m in obj.modifiers if m.type == 'STRAND' for a in m.attachments}
            fields = {a.name: read(data, a.name) for a in data.attributes
                      if a.domain == 'POINT' and a.data_type in {'FLOAT', 'FLOAT_VECTOR', 'BOOLEAN', 'INT'}}
            for i in chosen:
                sizes[i] = max(3, sizes[i] + (self.count if self.action == 'GROW' else -self.count))
            data.resize_curves(sizes)
            new_ranges = ranges(data)
            for name in sorted(fields, key=lambda x: x != BASE):
                old = fields[name]
                values = read(data, name)
                for i in chosen:
                    src, dst = source[int(ids[i])], new_ranges[i]
                    if name in {"position", BASE}:
                        for k in range(src.stop - src.start, sizes[i]):
                            values[dst.start+k] = old[src.stop-1] + (k-(src.stop-src.start)+1) * (
                                old[src.stop-1] - old[src.stop-2])
                        continue
                    a, b = arc(fields[BASE][src]), arc(resized_base[dst])
                    values[dst] = remap_points(old[src], a / max(a[-1], 1e-12),
                                               b / max(b[-1], 1e-12),
                                               name in pins or name.startswith(".groom_pin"))
                if name == BASE:
                    resized_base = values
                data.attributes[name].data.foreach_set("vector" if old.ndim == 2 else "value", values.ravel())
        write(data, "position", evaluate(data, matrix))
        data.update_tag()
        return {'FINISHED'}


# Effective guide-bundle parameters, not measurements of individual fibers.
MATERIALS = {
    "Fine": (0.0004, 0.00025, 4, 180000, 45000, 0.28, 1.5),
    "Coarse": (0.0016, 0.0008, 7, 30000, 10000, 0.6, 3),
    "Straight": (0.001, 0.00045, 5, 80000, 20000, 0.38, 2),
    "Wavy": (0.001, 0.00055, 7, 55000, 12000, 0.42, 2.5),
    "Coily": (0.0012, 0.00065, 9, 18000, 5000, 0.55, 3),
    "Stylized": (0.002, 0.001, 12, 5000, 1000, 0.8, 5),
}
MECHANICS = ("density", "radius", "damping", "bending_compliance", "twist_compliance",
             "tip_radius_ratio", "root_stiffness", "use_rods")


def set_material(modifier, values):
    for key, value in zip(MECHANICS, values):
        setattr(modifier, key, value)


class SCULPT_CURVES_OT_groom_material(Operator):
    bl_idname = "sculpt_curves.groom_material"
    bl_label = "Compare Strand Materials"
    bl_options = {'UNDO'}

    preset: EnumProperty(items=[(key, key, "") for key in MATERIALS])
    after: bpy.props.BoolProperty(name="Preview Preset", default=True)

    @classmethod
    def poll(cls, context):
        return writable(context) and any(m.type == 'STRAND' for m in context.object.modifiers)

    def invoke(self, context, event):
        strand = next(m for m in context.object.modifiers if m.type == 'STRAND')
        self.original = [getattr(strand, k) for k in MECHANICS]
        self.check(context)
        return context.window_manager.invoke_props_dialog(self)

    def draw(self, context):
        self.layout.prop(self, "preset")
        if context.mode == 'SCULPT_CURVES':
            self.layout.prop(self, "after", toggle=True)
        self.layout.label(text="The rest shape stays unchanged.")

    def check(self, context):
        if context.mode == 'SCULPT_CURVES':
            ops = bpy.ops.sculpt_curves
            if ops.physical_groom_cancel.poll():
                ops.physical_groom_cancel()
            strand = next(m for m in context.object.modifiers if m.type == 'STRAND')
            set_material(strand, (*MATERIALS[self.preset], True) if self.after else self.original)
            context.view_layer.update()
            ops.physical_groom_toggle()
        return True

    def cancel(self, context):
        if bpy.ops.sculpt_curves.physical_groom_cancel.poll():
            bpy.ops.sculpt_curves.physical_groom_cancel()
        strand = next(m for m in context.object.modifiers if m.type == 'STRAND')
        set_material(strand, self.original)

    def execute(self, context):
        if hasattr(self, "original"):
            self.cancel(context)
        strand = next(m for m in context.object.modifiers if m.type == 'STRAND')
        set_material(strand, (*MATERIALS[self.preset], True))
        return {'FINISHED'}


class SCULPT_CURVES_OT_groom_cylinder(Operator):
    bl_idname = "sculpt_curves.groom_cylinder"
    bl_label = "Curling Cylinder"
    bl_options = {'UNDO'}

    radius: FloatProperty(name="Radius", min=0.00001, default=0.01, subtype='DISTANCE')
    pitch: FloatProperty(name="Pitch", min=0.00001, default=0.04, subtype='DISTANCE')
    wrap: FloatProperty(name="Wrap", min=0, max=1, default=1, subtype='FACTOR')
    length: FloatProperty(name="Affected Length", min=0.01, max=1, default=1, subtype='FACTOR')
    retention: FloatProperty(name="Retention on Release", min=0, max=1, default=0.8, subtype='FACTOR')
    hand: EnumProperty(name="Direction", items=[('RIGHT', "Right", ""), ('LEFT', "Left", "")])

    @classmethod
    def poll(cls, context):
        return writable(context)

    def geometry(self, context, release):
        data = context.object.data
        points = read(data, "position")
        mask = selection(data)
        cylinders = []
        for r in ranges(data):
            if not mask[r].any() or r.stop - r.start < 3:
                continue
            p = points[r]
            s = arc(p)
            first = min(len(p)-3, max(0, int(np.searchsorted(s, (1-self.length)*s[-1]))-1))
            lock = p[first:]
            axis = basis(lock)
            q = helix(lock, self.radius, self.pitch, 1 if self.hand == 'RIGHT' else -1)
            cylinders.append((lock[1] - self.radius * axis[0], axis, np.linalg.norm(q[-1] - q[1])))
            lock += (q-lock) * mask[r][first:, None] * self.wrap * (self.retention if release else 1)
        return points, cylinders

    def preview(self):
        import gpu
        from gpu_extras.batch import batch_for_shader
        context = bpy.context
        if context.active_object != self.owner:
            return
        points, cylinders = self.geometry(context, False)
        lines = []
        theta = np.linspace(0, np.pi * 2, 33)[:, None]
        for origin, (x, y, z), height in cylinders:
            a = origin + self.radius * (x * np.cos(theta) + y * np.sin(theta))
            b = a + z * height
            for ring in (a, b):
                lines.extend(np.stack((ring[:-1], ring[1:]), axis=1).reshape(-1, 3))
            lines.extend(np.stack((a[::8], b[::8]), axis=1).reshape(-1, 3))
        shader = gpu.shader.from_builtin('UNIFORM_COLOR')
        with gpu.matrix.push_pop():
            gpu.matrix.multiply_matrix(self.owner.matrix_world)
            shader.bind()
            if lines:
                shader.uniform_float("color", (0.25, 0.6, 1, 1))
                batch_for_shader(shader, 'LINES', {"pos": lines}).draw(shader)
            shader.uniform_float("color", (1, 0.5, 0.1, 1))
            for r in ranges(self.owner.data):
                batch_for_shader(shader, 'LINE_STRIP', {"pos": points[r]}).draw(shader)

    def invoke(self, context, event):
        self.owner = context.object
        self.handle = bpy.types.SpaceView3D.draw_handler_add(self.preview, (), 'WINDOW', 'POST_VIEW')
        context.area.tag_redraw()
        return context.window_manager.invoke_props_dialog(self, confirm_text="Release")

    def check(self, context):
        context.area.tag_redraw()
        return True

    def cancel(self, context):
        if getattr(self, "handle", None):
            bpy.types.SpaceView3D.draw_handler_remove(self.handle, 'WINDOW')
            self.handle = None
            context.area.tag_redraw()

    def execute(self, context):
        self.cancel(context)
        if self.wrap and self.retention:
            points, _ = self.geometry(context, True)
            style_write(context, points, "Cylinder")
        return {'FINISHED'}


def new_mask(data, prefix):
    i = 1
    while prefix + str(i) in data.attributes:
        i += 1
    return prefix + str(i)


class SCULPT_CURVES_OT_groom_clip(Operator):
    """Attach selected pins to a collision mesh or create a small binding surface on a target"""
    bl_idname = "sculpt_curves.groom_clip"
    bl_label = "Create Clip"
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        return bpy.ops.sculpt_curves.groom_store_pins.poll()

    target: StringProperty(name="Target")
    bone: StringProperty(name="Bone")
    grip: FloatProperty(name="Grip", default=1, min=0, max=1)

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def draw(self, context):
        self.layout.prop_search(self, "target", context.scene, "objects")
        target = context.scene.objects.get(self.target)
        if target and target.type == 'ARMATURE':
            self.layout.prop_search(self, "bone", target.data, "bones")
        self.layout.prop(self, "grip")

    def execute(self, context):
        obj = context.active_object
        target = context.scene.objects.get(self.target)
        strand = next((m for m in obj.modifiers if m.type == 'STRAND'), None)
        if not strand or not target or target == obj or (self.bone and (
                target.type != 'ARMATURE' or self.bone not in target.pose.bones)):
            self.report({'ERROR'}, "Choose a separate target and a valid bone for these Strand guides")
            return {'CANCELLED'}
        name = new_mask(obj.data, ".groom_pin_clip")
        if 'FINISHED' not in bpy.ops.sculpt_curves.groom_store_pins(mask=name):
            return {'CANCELLED'}
        if not any(m.type == 'COLLISION' for m in target.modifiers):
            # A kinematic surface lets the standard attachment solver transfer release velocity.
            mesh = bpy.data.meshes.new("Clip Surface")
            pins = read(obj.data, "position")[read(obj.data, name) > 0]
            offsets = np.array([[-1, -1, 0], [1, -1, 0], [0, 1, 0]]) * 0.001
            mesh.from_pydata((pins[:, None] + offsets).reshape(-1, 3).tolist(), [],
                             [(3*i, 3*i+1, 3*i+2) for i in range(len(pins))])
            proxy = bpy.data.objects.new("Groom Clip", mesh)
            context.collection.objects.link(proxy)
            proxy.parent = target
            if self.bone:
                proxy.parent_type = 'BONE'
                proxy.parent_bone = self.bone
            context.view_layer.update()
            proxy.matrix_world = obj.matrix_world
            proxy.hide_render = True
            proxy.display_type = 'WIRE'
            proxy.modifiers.new("Binding Surface", 'COLLISION')
            proxy.collision.use = False
            target = proxy
        link = strand.attachments.new()
        link.target = target
        link.point_attribute = name
        link.strength = self.grip
        link.max_distance = 0.01
        return {'FINISHED'}


class SCULPT_CURVES_OT_groom_tie(Operator):
    """Gather selected guides at a fraction of their length or remove their last tie"""
    bl_idname = "sculpt_curves.groom_tie"
    bl_label = "Hair Tie"
    bl_options = {'UNDO'}

    action: EnumProperty(items=[('ADD', "Add Tie", ""), ('REMOVE', "Remove Last Tie", "")])
    along: FloatProperty(name="Along Guides", min=.05, max=1, default=.65)
    radius: FloatProperty(name="Radius", min=0, default=.005, subtype='DISTANCE')
    grip: FloatProperty(name="Grip", min=0, max=1, default=.8)
    friction: FloatProperty(name="Friction", min=0, max=1, default=.25)

    @classmethod
    def poll(cls, context):
        return writable(context) and any(m.type == 'STRAND' for m in context.object.modifiers)

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def draw(self, context):
        self.layout.prop(self, "action")
        if self.action == 'ADD':
            for key in ("along", "radius", "grip", "friction"):
                self.layout.prop(self, key)

    def execute(self, context):
        obj = context.object
        data = obj.data
        links = next(m for m in obj.modifiers if m.type == 'STRAND').attachments
        prefix = ".groom_pin_tie"
        if self.action == 'REMOVE':
            for link in reversed(list(links)):
                if link.point_attribute.startswith(prefix):
                    marker, name = link.target, link.point_attribute
                    links.remove(link)
                    if name in data.attributes:
                        data.attributes.remove(data.attributes[name])
                    if marker and marker.get("_gu_tie") and marker.users == 1:
                        bpy.data.objects.remove(marker, do_unlink=True)
                    return {'FINISHED'}
            return {'CANCELLED'}
        selected = selection(data)
        world = np.array(obj.matrix_world)
        points = read(data, "position") @ world[:3, :3].T + world[:3, 3]
        mask = np.zeros(len(points))
        samples, roots, lengths = [], [], []
        for r in ranges(data):
            if not selected[r].any() or r.stop - r.start < 3:
                continue
            p = points[r]
            d = arc(p)
            samples.append([np.interp(self.along * d[-1], d, axis) for axis in p.T])
            roots.append(p[0])
            lengths.append(d[-1])
            mask[r] = 1
        if not samples:
            return {'CANCELLED'}
        center = np.mean(samples, axis=0)
        if np.any(np.linalg.norm(roots - center, axis=1) > np.array(lengths) + self.radius + 1e-6):
            self.report({'WARNING'}, "Tie beyond guide reach. Increase radius or move toward the roots")
            return {'CANCELLED'}
        marker = bpy.data.objects.new("Hair Tie", None)
        context.collection.objects.link(marker)
        marker.location = center
        marker.empty_display_type = 'SPHERE'
        marker.empty_display_size = max(self.radius, .001)
        marker["_gu_tie"] = True
        for key in ("Radius", "Grip", "Friction"):
            marker[key] = getattr(self, key.lower())
            marker.id_properties_ui(key).update(min=0., max=1000. if key == "Radius" else 1.)
        name = new_mask(data, prefix)
        write(data, name, mask)
        link = links.new()
        link.mode = 'SLIDING_EYELET'
        link.point_attribute = name
        link.target = marker
        link.max_distance = max(lengths) * 2 + self.radius
        data.update_tag()
        return {'FINISHED'}


def braid_points(obj, pitch, tightness, loose):
    """Weave three ordered root groups in a figure eight, then project lock contact."""
    data = obj.data
    mask = selection(data)
    locks = [r for r in ranges(data) if mask[r].any()]
    if len(locks) < 3 or len({r.stop-r.start for r in locks}) != 1 or locks[0].stop-locks[0].start < 8:
        raise ValueError("Select at least three guides with matching resolution (8 or more points)")
    points = read(data, "position")
    matrix = np.array(obj.matrix_world.to_3x3())
    p = np.stack([points[r] for r in locks]) @ matrix.T
    roots = p[:, 1]
    axis = unit(np.mean(p[:, -1] - roots, axis=0))
    spread = roots - roots.mean(axis=0)
    width = spread[np.argmax(np.linalg.norm(spread, axis=1))]
    depth = unit(np.cross(axis, width))
    if np.linalg.norm(depth) < .99:
        raise ValueError("Spread the roots across the braid before weaving")
    side = np.cross(depth, axis)
    order = np.argsort(spread @ side, kind='stable')
    groups = np.array_split(order, 3)
    radius = next((mod.radius for mod in obj.modifiers if mod.type == 'STRAND'), .001)
    lengths = np.linalg.norm(np.diff(p, axis=1), axis=2)
    s = np.r_[0., np.cumsum(lengths.mean(axis=0)[1:])]
    if pitch < lengths.mean() * 5:
        raise ValueError("Increase pitch or add guide points to resolve crossings")
    end = max(1, np.searchsorted(s, s[-1] * (1-loose)))
    amplitude = max(3*radius, pitch * (.06 + .05*tightness))
    angle = 2*np.pi*np.minimum(s, s[end])/pitch
    q = p.copy()
    for group, phase in zip(groups, (-2*np.pi/3, 0, 2*np.pi/3)):
        t = angle + phase
        path = (roots.mean(axis=0) + s[:, None]*axis +
                amplitude*(np.sin(t)[:, None]*side + .55*np.sin(2*t)[:, None]*depth))
        offset = roots[group] - roots[group].mean(axis=0)
        q[group, 2:] = path[1:] + offset[:, None]*(1-.7*tightness)
    # Project neighboring samples apart while retaining each guide's segment lengths.
    from mathutils.kdtree import KDTree
    for i in range(2, q.shape[1]):
        prev = q[:, i-1]
        for _ in range(4):
            q[:, i] = prev + unit(q[:, i]-prev) * lengths[:, i-1, None]
            tree = KDTree(len(q))
            for j, v in enumerate(q[:, i]):
                tree.insert(v, j)
            tree.balance()
            for j, v in enumerate(q[:, i]):
                for _, k, distance in tree.find_range(v, 2*radius):
                    if k < j:
                        delta = v - q[k, i]
                        shift = .5*(2*radius-distance)*(unit(delta) if distance else side)
                        v += shift
                        q[k, i] -= shift
        q[:, i] = prev + unit(q[:, i]-prev) * lengths[:, i-1, None]
    for r, guide in zip(locks, q @ np.linalg.inv(matrix).T):
        points[r] = guide
    return points


class SCULPT_CURVES_OT_groom_braid(Operator):
    """Order selected guides across the root spread and weave three equal-sized groups"""
    bl_idname = "sculpt_curves.groom_braid"
    bl_label = "Three-Lock Braid"
    bl_options = {'UNDO'}

    pitch: FloatProperty(name="Pitch", min=.0001, default=.09, subtype='DISTANCE')
    tightness: FloatProperty(name="Tightness", min=0, max=1, default=.7)
    loose: FloatProperty(name="Loose Ends", min=0, max=.75, default=.15)

    @classmethod
    def poll(cls, context):
        return writable(context)

    def geometry(self, context, release):
        try:
            return braid_points(context.object, self.pitch, self.tightness, self.loose), []
        except ValueError:
            return read(context.object.data, "position"), []

    preview = SCULPT_CURVES_OT_groom_cylinder.preview
    check = SCULPT_CURVES_OT_groom_cylinder.check
    cancel = SCULPT_CURVES_OT_groom_cylinder.cancel

    def invoke(self, context, event):
        self.owner = context.object
        self.handle = bpy.types.SpaceView3D.draw_handler_add(self.preview, (), 'WINDOW', 'POST_VIEW')
        context.area.tag_redraw()
        return context.window_manager.invoke_props_dialog(self, confirm_text="Save Braid")

    def execute(self, context):
        self.cancel(context)
        try:
            points = braid_points(context.object, self.pitch, self.tightness, self.loose)
        except ValueError as error:
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}
        style_write(context, points, "Braid")
        return {'FINISHED'}


class SCULPT_CURVES_OT_groom_wetness(Operator):
    """Stamp the painted Curves selection onto the wetness mask"""
    bl_idname = "sculpt_curves.groom_wetness"
    bl_label = "Wetness from Selection"
    bl_options = {'REGISTER', 'UNDO'}

    value: FloatProperty(name="Wetness", default=1, min=0, max=1)

    @classmethod
    def poll(cls, context):
        return writable(context) and any(m.type == 'STRAND' for m in context.object.modifiers)

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        obj = context.object
        name = ".groom_wetness"
        mask = selection(obj.data)
        old = read(obj.data, name) if name in obj.data.attributes else np.zeros(len(mask))
        write(obj.data, name, old + mask * (self.value-old))
        if "Groom Wetness" not in obj:
            obj["Groom Wetness"] = 1.
            obj.id_properties_ui("Groom Wetness").update(min=0., max=1.)
        next(m for m in obj.modifiers if m.type == 'STRAND').use_liquid_wetness = True
        obj.data.update_tag()
        return {'FINISHED'}


classes = (
    SCULPT_CURVES_OT_groom_layer,
    SCULPT_CURVES_OT_groom_shape,
    SCULPT_CURVES_OT_groom_topology,
    SCULPT_CURVES_OT_groom_material,
    SCULPT_CURVES_OT_groom_cylinder,
    SCULPT_CURVES_OT_groom_clip,
    SCULPT_CURVES_OT_groom_tie,
    SCULPT_CURVES_OT_groom_braid,
    SCULPT_CURVES_OT_groom_wetness,
)
