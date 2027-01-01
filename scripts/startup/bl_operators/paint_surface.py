# SPDX-License-Identifier: GPL-2.0-or-later
"""Toolbar tools that fill polygons and place ribbons, decals, stamps and clones on a painted mesh."""
import math

import bpy
from bpy.props import (
    BoolProperty, EnumProperty, FloatProperty, FloatVectorProperty, IntProperty, PointerProperty, StringProperty,
)
from bpy_extras import view3d_utils
from mathutils import Color, Matrix, Vector

from .material_workspace import PAINT_CHANNELS, paint_layer
from .paint_palette import paints_channels

LABELS = {
    'RIBBON': "Ribbon", 'STITCHES': "Stitches", 'TRAILS': "Trails", 'DECAL': "Decal",
    'PROJECTION': "Projection", 'STAMP': "Material Stamp", 'CLONE': "Aligned Clone",
}
STAMPS = [('BOLT', "Bolt", ""), ('SCAR', "Scar", ""), ('SEAM', "Seam", ""), ('PANEL', "Panel", "")]
TRAILS = [('RAIN', "Rain", ""), ('DRIP', "Drips", ""), ('CRACK', "Cracks", ""), ('IMPACT', "Impact Scatter", "")]
PROFILES = [('CONSTANT', "Constant", ""), ('BELL', "Bell", "Narrow ends and a full middle"),
            ('PULSE', "Pulse", "Three pulses along the path")]
CAPS = [('ROUND', "Round", ""), ('FLAT', "Flat", ""), ('SQUARE', "Square", "")]

# Settings of each tool. The first ones fit in the header, the others are in its popover.
FIELDS = {
    'RIBBON': ('width', 'smooth', 'closed', 'profile', 'cap', 'taper', 'stripe', 'spacing', 'phase'),
    'STITCHES': ('width', 'spacing', 'smooth', 'closed', 'twist', 'taper'),
    'TRAILS': ('trail', 'width', 'travel', 'particles', 'steps', 'turbulence', 'seed', 'field'),
    'DECAL': ('image', 'width', 'rotation', 'scale', 'depth', 'angle', 'wrap'),
    'PROJECTION': ('image', 'scale', 'rotation', 'flip_x', 'flip_y', 'stencil', 'invert', 'reference_opacity'),
    'STAMP': ('mark', 'width', 'rotation', 'tint', 'relief', 'pressure_height'),
    'CLONE': ('source_layer', 'width'),
}
HEADER = 3


def image_poll(_settings, image):
    return image.source in {'FILE', 'GENERATED'} and image.type not in {'RENDER_RESULT', 'COMPOSITING'}


class PaintSurfaceSettings(bpy.types.PropertyGroup):
    region: EnumProperty(name="Region", items=[
        ('FACE', "Face", "The clicked polygon"),
        ('ELEMENT', "Connected Element", "Visible polygons that share edges with the clicked one"),
        ('ISLAND', "UV Island", "Connected polygons up to the UV seams"),
        ('MATERIAL', "Material", "Visible polygons in the same material slot"),
        ('ID', "Baked ID", "Every visible texel with the clicked color of a baked ID map"),
    ])
    coverage: EnumProperty(name="Fill", items=[
        ('ADD', "Add", "Paint over the region"),
        ('REPLACE', "Replace", "Clear the visible surface first, then paint the region"),
        ('SUBTRACT', "Erase", "Remove paint from the region"),
    ])
    id_map: EnumProperty(name="ID Map", items=[('MATERIAL_ID', "Material ID", ""), ('OBJECT_ID', "Object ID", "")])
    sets: BoolProperty(name="Across Materials", description="Continue into the other painted materials of the mesh")
    strength: FloatProperty(name="Strength", min=0, max=1, default=1, subtype='FACTOR')

    width: FloatProperty(name="Width", min=.00001, default=.14, subtype='DISTANCE', precision=3)
    spacing: FloatProperty(name="Spacing", min=.00001, default=.19, subtype='DISTANCE', precision=3)
    twist: FloatProperty(name="Twist", subtype='ANGLE')
    taper: FloatProperty(name="Taper", min=0, max=1, subtype='FACTOR')
    closed: BoolProperty(name="Closed Loop")
    smooth: BoolProperty(name="Smooth", default=True)
    profile: EnumProperty(name="Width Profile", items=PROFILES)
    cap: EnumProperty(name="End Caps", items=CAPS)
    stripe: BoolProperty(name="Stripes")
    phase: FloatProperty(name="Stripe Offset", min=0, max=1)
    image: PointerProperty(name="Image", type=bpy.types.Image, poll=image_poll)
    scale: FloatProperty(name="Scale", min=.001, default=1)
    rotation: FloatProperty(name="Rotation", subtype='ANGLE')
    depth: FloatProperty(name="Depth", subtype='DISTANCE', min=.00001, default=.1,
                         description="How far the decal reaches into the surface")
    angle: FloatProperty(name="Facing Limit", subtype='ANGLE', min=0, max=math.pi, default=1.396263)
    wrap: BoolProperty(name="Wrap over Curves", default=True)
    flip_x: BoolProperty(name="Flip Horizontal")
    flip_y: BoolProperty(name="Flip Vertical")
    stencil: BoolProperty(name="Use as Stencil", description="Paint the brush color through the brightness of the image")
    invert: BoolProperty(name="Invert Stencil")
    lock_view: BoolProperty(name="Lock View", default=True)
    reference_opacity: FloatProperty(name="Overlay Opacity", subtype='FACTOR', min=0, max=1, default=.45)
    source_layer: StringProperty(name="Source", description="Layer to copy from. Leave empty to use the active layer")
    mark: EnumProperty(name="Mark", items=STAMPS)
    tint: FloatVectorProperty(name="Tint", subtype='COLOR', size=3, min=0, max=1, default=(.61, .65, .71))
    relief: FloatProperty(name="Relief", min=-1, max=1, default=.12, precision=3)
    pressure_height: BoolProperty(name="Pressure for Height", default=True,
                                  description="Pen pressure changes the height of each stamp")
    trail: EnumProperty(name="Pattern", items=TRAILS)
    particles: IntProperty(name="Particles", min=1, max=48, default=5)
    steps: IntProperty(name="Steps", min=2, max=128, default=18)
    seed: IntProperty(name="Seed", min=0, default=11)
    field: FloatVectorProperty(name="Direction", size=3, default=(0, 0, -1), min=-1, max=1)
    travel: FloatProperty(name="Travel", min=.0001, default=.65, subtype='DISTANCE')
    turbulence: FloatProperty(name="Turbulence", subtype='FACTOR', min=0, max=1, default=.46)
    stroke_page: IntProperty(name="Page", min=1, default=1, options={'SKIP_SAVE'},
                             description="Recorded strokes to show, newest first")


def painted_stack(context):
    obj = context.object
    mat = obj.active_material if obj and obj.type == 'MESH' else None
    return mat.native_paint if mat and mat.native_paint.version == 1 and mat.native_paint.active_uid else None


# -----------------------------------------------------------------------------
# Picking


class Surface:
    """Visible faces of the painted mesh. Evaluated data is fetched again for every pick."""

    def __init__(self, context, *, sets=False):
        import numpy as np
        self.obj = obj = context.object
        mesh = self.evaluated(context)[1]
        if len(mesh.vertices) != len(obj.data.vertices) or len(mesh.polygons) != len(obj.data.polygons):
            raise ValueError("Hide or apply modifiers that change the topology, such as Subdivision or Mirror")
        if not mesh.uv_layers.active:
            raise ValueError("Unwrap the mesh first")
        allowed = np.array([bool(slot.material and (sets or slot.material == obj.active_material))
                            for slot in obj.material_slots])
        slots = np.empty(len(mesh.polygons), np.int32)
        mesh.polygons.foreach_get('material_index', slots)
        hide = np.empty(len(mesh.polygons), bool)
        obj.data.polygons.foreach_get('hide', hide)
        self.visible = allowed[np.clip(slots, 0, len(allowed)-1)] & ~hide
        if not self.visible.any():
            raise ValueError("Show a face of the active material")
        self._uv = None

    def evaluated(self, context):
        obj = self.obj.evaluated_get(context.evaluated_depsgraph_get())
        return obj, obj.data

    def hit(self, mesh, matrix, polygon, corners, weights):
        uv = mesh.uv_layers.active.uv
        points = [mesh.vertices[mesh.loops[i].vertex_index].co for i in corners]
        return dict(face=polygon,
                    point=list(matrix @ sum((p*w for p, w in zip(points, weights)), Vector((0, 0, 0)))),
                    uv=list(sum((uv[i].vector*w for i, w in zip(corners, weights)), Vector((0, 0)))))

    def pick(self, context, region, mouse):
        obj, mesh = self.evaluated(context)
        if context.area.type == 'IMAGE_EDITOR':
            return self.pick_uv(obj, mesh, region.view2d.region_to_view(*mouse))
        view = context.space_data.region_3d
        inverse = obj.matrix_world.inverted()
        start = inverse @ view3d_utils.region_2d_to_origin_3d(region, view, mouse)
        ray = (inverse.to_3x3() @ view3d_utils.region_2d_to_vector_3d(region, view, mouse)).normalized()
        step = max(1e-6, max(obj.dimensions)*1e-6)
        for _ in range(1000):
            found, point, _normal, face = obj.ray_cast(start, ray)
            if not found:
                break
            if self.visible[face]:
                return self.bind(mesh, obj.matrix_world, face, point)
            start = point + ray*step
        raise ValueError("Point at the painted surface")

    def bind(self, mesh, matrix, face, point):
        from mathutils.geometry import intersect_point_tri
        from mathutils.interpolate import poly_3d_calc
        polygon = mesh.polygons[face]
        first = polygon.loop_start - 2*face
        best = None
        for index in range(first, first + polygon.loop_total - 2):
            tri = mesh.loop_triangles[index]
            coords = [mesh.vertices[i].co for i in tri.vertices]
            flat = intersect_point_tri(point, *coords)
            weights = poly_3d_calc(coords, flat or point)
            distance = (sum((c*w for c, w in zip(coords, weights)), Vector((0, 0, 0))) - point).length_squared
            if best is None or distance < best[0]:
                best = distance, tri.loops[:], weights
        return self.hit(mesh, matrix, face, *best[1:])

    def pick_uv(self, obj, mesh, co):
        import numpy as np
        if self._uv is None:
            loops = np.empty(len(mesh.loop_triangles)*3, np.int32)
            mesh.loop_triangles.foreach_get('loops', loops)
            faces = np.empty(len(mesh.loop_triangles), np.int32)
            mesh.loop_triangles.foreach_get('polygon_index', faces)
            uv = np.empty(len(mesh.loops)*2, np.float32)
            mesh.uv_layers.active.uv.foreach_get('vector', uv)
            keep = self.visible[faces]
            loops = loops.reshape(-1, 3)[keep]
            self._uv = loops, faces[keep], uv.reshape(-1, 2)[loops].astype(np.float64)
        loops, faces, uv = self._uv
        a, u, v = uv[:, 0], uv[:, 1]-uv[:, 0], uv[:, 2]-uv[:, 0]
        d = np.array(co[:2]) - a
        det = u[:, 0]*v[:, 1] - u[:, 1]*v[:, 0]
        with np.errstate(divide='ignore', invalid='ignore'):
            s = (d[:, 0]*v[:, 1] - d[:, 1]*v[:, 0])/det
            t = (u[:, 0]*d[:, 1] - u[:, 1]*d[:, 0])/det
        inside = np.flatnonzero((s >= 0) & (t >= 0) & (s+t <= 1))
        if not len(inside):
            raise ValueError("Point inside a UV island")
        i = inside[0]
        return self.hit(mesh, obj.matrix_world, int(faces[i]), loops[i].tolist(),
                        (float(1-s[i]-t[i]), float(s[i]), float(t[i])))

    def restore(self, context, handle):
        """Current position of a handle saved as a triangle and weights."""
        obj, mesh = self.evaluated(context)
        face, vertices, weights = handle['face'], handle['vertices'], handle['weights']
        if face >= len(mesh.polygons) or max(vertices) >= len(mesh.vertices):
            raise ValueError("The mesh changed since this was placed")
        corners = {mesh.loops[i].vertex_index: i for i in mesh.polygons[face].loop_indices}
        if any(v not in corners for v in vertices):
            raise ValueError("The mesh changed since this was placed")
        return self.hit(mesh, obj.matrix_world, face, [corners[v] for v in vertices], weights)


# -----------------------------------------------------------------------------
# Painting


def brush_color(context):
    paint = context.tool_settings.image_paint
    brush = paint.brush
    return (paint.unified_paint_settings if not brush or brush.use_unified_color else brush).color[:]


def channel_target(stack, layer, role):
    channel = next((e for e in stack.entries if e.kind == 'CHANNEL' and e.parent_uid == layer.uid and e.role == role),
                   None)
    return channel and next((e for e in stack.entries if e.kind == 'TARGET' and e.parent_uid == channel.uid), None)


def targets(context):
    """Canvas and color for everything that the next fill or path changes."""
    mat = context.object.active_material
    stack = mat.native_paint
    active = stack.entries.get(stack.active_uid)
    if not active or not active.image:
        raise ValueError("Choose a paint layer or mask first")
    color = brush_color(context)
    if active.kind != 'TARGET' or stack.entries[active.parent_uid].kind != 'CHANNEL':
        return [(active.uid, color)]
    if paints_channels(context):
        bpy.ops.material.native_stroke_canvases()
        channels = context.tool_settings.image_paint.channels
        layer = paint_layer(stack)
        result = []
        for role in PAINT_CHANNELS:
            target = channel_target(stack, layer, role) if getattr(channels, "use_" + role) else None
            if target:
                result.append((target.uid, color if role == 'color' else (getattr(channels, role),)*3))
        if not result:
            raise ValueError("Switch on at least one channel to paint")
        return result
    if stack.entries[active.parent_uid].role in PAINT_CHANNELS[1:]:
        color = (mat.paint_value,)*3
    return [(active.uid, color)]


def run(**settings):
    if bpy.ops.paint.native_record('EXEC_DEFAULT', False, **settings) != {'FINISHED'}:
        raise ValueError("Could not paint here")


def image_color(image, color):
    """Recorded paint stores colors the way the canvas does."""
    if image.is_float or image.colorspace_settings.name != 'sRGB':
        return color
    return Color(color).from_scene_linear_to_srgb()[:]


def record(context, **settings):
    """Paint the same region into every chosen canvas and keep the active one."""
    stack = painted_stack(context)
    active = stack.active_uid
    try:
        for uid, color in targets(context):
            if stack.active_uid != uid:
                bpy.ops.paint.native_layer(action='SELECT', uid=uid)
            run(color=image_color(stack.entries[uid].image, color), **settings)
    finally:
        if stack.active_uid != active:
            bpy.ops.paint.native_layer(action='SELECT', uid=active)


def fill_region(context, hit, *, erase=False):
    opt = context.scene.paint_surface
    record(context, action='DRAW', region_face=hit['face'], region_uv=hit['uv'], region_mode=opt.region,
           region_id_role=opt.id_map, region_sets=opt.sets and not paints_channels(context),
           region_replace=not erase and opt.coverage == 'REPLACE', strength=opt.strength,
           erase=erase or opt.coverage == 'SUBTRACT')


def handle_strokes(points):
    result = []
    for point in points:
        for handle in (point, point.get('tangent')):
            if handle:
                result.append(dict(name="Handle", location=handle['point'], is_start=handle is point,
                                   mouse=(0, 0), mouse_event=(0, 0), pressure=point.get('pressure', 1), size=1,
                                   x_tilt=0, y_tilt=0, time=0))
    return result


def path_settings(opt, tool):
    values = {'path_' + field: getattr(opt, field) for field in FIELDS[tool] if field not in {'image', 'source_layer'}}
    if tool == 'PROJECTION':
        values['path_lock_view'] = opt.lock_view
    if tool in {'DECAL', 'PROJECTION'}:
        if not opt.image:
            raise ValueError("Choose an image in the tool settings first")
        values['path_image'] = opt.image.session_uid
    return values


def place(context, tool, points, edit=None):
    """Put a path on a layer of its own, so that its handles stay editable. Masks receive it directly."""
    if not points:
        raise ValueError("Click the surface to place it")
    opt = context.scene.paint_surface
    stack = painted_stack(context)
    values = path_settings(opt, tool)
    if tool == 'PROJECTION':
        view = points[0]
        values.update(path_matrix=[x for row in view['matrix'] for x in row], path_center=view['center'],
                      path_viewport=view['size'])
    settings = dict(path_tool=tool, region_face=points[0].get('face', 0), strength=opt.strength, **values,
                    stroke=[] if tool == 'PROJECTION' else handle_strokes(points))
    active = stack.active_uid
    layer = paint_layer(stack)
    if edit and edit[0] == 'PATH':
        for target in path_targets(stack, edit[1]):
            bpy.ops.paint.native_layer(action='SELECT', uid=target.uid)
            run(action='REPATH', index=edit[1], **settings)
            remember_image(context, stack, opt, tool)
        bpy.ops.paint.native_layer(action='SELECT', uid=active)
        return
    if tool in {'STAMP', 'CLONE'}:
        if tool == 'CLONE':
            source = edit[1] if edit else None
            if not source:
                name = opt.source_layer
                found = next((e for e in stack.entries if e.kind == 'LAYER' and e.name == name), None) if name else layer
                if not found:
                    raise ValueError("Choose the layer to copy from")
                source = found.uid
            settings.update(path_source_uid=source)
        run(action='DRAW', **settings)
        if edit:
            # The mark is placed again on a new layer. Keep the previous one, but hide it.
            layer.hidden = True
        return
    if stack.entries[active].kind == 'TARGET' and stack.entries[stack.entries[active].parent_uid].kind == 'CHANNEL':
        role = stack.entries[stack.entries[active].parent_uid].role
        names = {e.name for e in stack.entries}
        name = next(n for n in (f"{LABELS[tool]} {i}" if i > 1 else LABELS[tool] for i in range(1, 10000))
                    if n not in names)
        bpy.ops.paint.native_layer(action='PAINT', name=name, uid=layer.parent_uid)
        created = paint_layer(stack).uid
        try:
            if role != 'color' and not paints_channels(context):
                bpy.ops.material.native_canvas(uid=created, channel=role)
            record(context, action='DRAW', **settings)
        except (RuntimeError, ValueError):
            bpy.ops.paint.native_layer(action='DELETE', uid=created)
            bpy.ops.paint.native_layer(action='SELECT', uid=active)
            raise
    else:
        record(context, action='DRAW', **settings)
    remember_image(context, stack, opt, tool)


def remember_image(context, stack, opt, tool):
    """Store what an edit needs besides the handles."""
    image = stack.entries[stack.active_uid].image
    if tool in {'DECAL', 'PROJECTION'}:
        image["gu_surface_image"] = opt.image
    if tool == 'PROJECTION' and context.area and context.area.type == 'VIEW_3D':
        Projector.remember(context.space_data.region_3d, image)


# -----------------------------------------------------------------------------
# Saved handles


def path_targets(stack, index):
    """Canvases of the active layer that hold the same path."""
    def holds(entry):
        history = entry.image.get('_gu_native_dabs') if entry and entry.image else None
        return hasattr(history, 'get') and history.get(f'path_{index}') is not None

    active = stack.entries[stack.active_uid]
    if active.kind != 'TARGET' or stack.entries[active.parent_uid].kind != 'CHANNEL':
        return [active]
    layer = paint_layer(stack)
    found = [channel_target(stack, layer, role) for role in PAINT_CHANNELS]
    return [target for target in found if target and holds(target)]


def bound_handle(values):
    tangent, face, a, b, c, *weights = values
    if (tangent not in (0, 1) or any(v < 0 or int(v) != v or v >= 2**31 for v in (face, a, b, c)) or
            min(weights) < -.001 or abs(sum(weights)-1) > .001):
        raise ValueError("Damaged path handles")
    return dict(face=int(face), vertices=[int(a), int(b), int(c)], weights=weights)


def decode_path(data):
    """Return the tool, handles and settings of a recorded path."""
    if (getattr(data, 'typecode', None) != 'd' or not 28 <= len(data) <= 4108 or (len(data)-12) % 8 or
            data[0] != 1 or not all(map(math.isfinite, data)) or data[1] not in range(5) or
            data[2] not in range(3) or data[3] not in range(3) or any(x not in (0, 1) for x in data[4:7]) or
            min(data[7:9]) <= 0):
        raise ValueError("Damaged path data")
    data = list(data)
    tool = ('RIBBON', 'STITCHES', 'TRAILS', 'DECAL', 'PROJECTION')[int(data[1])]
    values = dict(profile=PROFILES[int(data[2])][0], cap=CAPS[int(data[3])][0], closed=bool(data[4]),
                  stripe=bool(data[5]), smooth=bool(data[6]), width=data[7], spacing=data[8], taper=data[9],
                  twist=data[10], phase=data[11])
    start = 12
    if tool == 'PROJECTION':
        if (len(data) != 44 or min(data[28:30]) <= 0 or data[32] <= 0 or any(v not in (0, 1) for v in data[34:39])):
            raise ValueError("Damaged projection data")
        values.update(scale=data[32], rotation=data[33], flip_x=bool(data[34]), flip_y=bool(data[35]),
                      stencil=bool(data[36]), invert=bool(data[37]), lock_view=bool(data[38]),
                      reference_opacity=data[39])
        view = dict(matrix=[data[i:i+4] for i in range(12, 28, 4)], size=data[28:30], center=data[30:32])
        return tool, [view], values
    if tool == 'DECAL':
        if len(data) not in (28, 36) or data[12] <= 0 or data[14] <= 0 or data[16] not in (0, 1):
            raise ValueError("Damaged decal data")
        values.update(scale=data[12], rotation=data[13], depth=data[14], angle=data[15], wrap=bool(data[16]))
        start = 20
    if tool == 'TRAILS':
        if len(data) < 36 or data[12] not in range(4):
            raise ValueError("Damaged trail data")
        values.update(trail=TRAILS[int(data[12])][0], particles=int(data[13]), steps=int(data[14]),
                      seed=int(data[15]), travel=data[16], turbulence=data[17], field=data[18:21])
        start = 28
    points = []
    for i in range(start, len(data), 8):
        handle = bound_handle(data[i:i+8])
        if not data[i]:
            points.append(handle)
        elif points and 'tangent' not in points[-1]:
            points[-1]['tangent'] = handle
        else:
            raise ValueError("Damaged path handles")
    return tool, points, values


def decode_stamp(data):
    if (getattr(data, 'typecode', None) != 'd' or not 29 <= len(data) <= 2324 or
            not all(map(math.isfinite, data)) or (data[0], data[1]) != (1, 5) or data[7] <= 0 or
            data[12] not in range(len(STAMPS)) or data[15] not in (0, 1) or not -1 <= data[14] <= 1 or
            any(not 0 <= t <= 1 for t in data[16:19]) or data[19] not in range(1, 257) or
            len(data) != 20 + 9*data[19]):
        raise ValueError("Damaged stamp data")
    data = list(data)
    values = dict(mark=STAMPS[int(data[12])][0], width=data[7], rotation=data[13], relief=data[14],
                  pressure_height=bool(data[15]), tint=data[16:19])
    points = [dict(bound_handle(data[i:i+8]), pressure=data[i+8]) for i in range(20, len(data), 9)]
    return 'STAMP', points, values


def editable(stack):
    """Yield a label and edit key for every mark with handles on the active canvas, newest first."""
    entry = stack.entries.get(stack.active_uid)
    image = entry.image if entry else None
    if not image:
        return
    if '_gu_native_stamp' in image:
        yield "Material Stamp", -1
    elif '_gu_native_clone' in image:
        yield "Aligned Clone", -1
    history = image.get('_gu_native_dabs')
    count = history.get('count') if hasattr(history, 'get') else None
    for index in reversed(range(min(2048, count) if isinstance(count, int) else 0)):
        data = history.get(f'path_{index}')
        if data is not None and len(data) > 1 and data[1] in range(5):
            yield LABELS[('RIBBON', 'STITCHES', 'TRAILS', 'DECAL', 'PROJECTION')[int(data[1])]], index


def saved_mark(stack, index):
    """Return tool, handles, settings and the key that #place needs to update the mark."""
    image = stack.entries[stack.active_uid].image
    if index >= 0:
        history = image.get('_gu_native_dabs')
        return *decode_path(history.get(f'path_{index}') if hasattr(history, 'get') else None), ('PATH', index)
    if '_gu_native_stamp' in image:
        return *decode_stamp(image['_gu_native_stamp']), ('MARK', None)
    uid = image.get('_gu_native_clone_source')
    source = stack.entries.get(uid) if isinstance(uid, str) else None
    if not source or source.kind != 'LAYER':
        raise ValueError("The layer this was copied from is gone")
    tool, points, values = decode_path(image.get('_gu_native_clone'))
    return 'CLONE', points, dict(width=values['width'], source_layer=source.name), ('MARK', uid)


# -----------------------------------------------------------------------------
# Handles on screen


def draw_shape(primitive, coords, color):
    import gpu
    from gpu_extras.batch import batch_for_shader
    shader = gpu.shader.from_builtin('UNIFORM_COLOR')
    shader.uniform_float("color", color)
    batch_for_shader(shader, primitive, {'pos': coords}).draw(shader)


def draw_knob(center, color):
    ring = [center + Vector((math.cos(i*math.pi/8), math.sin(i*math.pi/8)))*5 for i in range(16)]
    draw_shape('TRIS', [p for i in range(16) for p in (center, ring[i-1], ring[i])], color)
    draw_shape('LINE_LOOP', ring, (.04, .04, .04, 1))


class Handles:
    """Points on the surface that can be added, dragged and removed."""

    def __init__(self, context, surface, region, tool, points):
        self.surface, self.region, self.tool, self.points = surface, region, tool, points
        self.area = context.area
        self.flat = self.area.type == 'IMAGE_EDITOR'
        self.drag = None
        self.space = type(context.space_data)
        self.callback = self.space.draw_handler_add(self.draw, (), 'WINDOW', 'POST_PIXEL')

    def close(self):
        self.space.draw_handler_remove(self.callback, 'WINDOW')

    def project(self, co):
        return view3d_utils.location_3d_to_region_2d(self.region, self.area.spaces.active.region_3d, Vector(co))

    def screen(self, point):
        if self.flat:
            return Vector(self.region.view2d.view_to_region(*point['uv'], clip=False))
        return self.project(point['point'])

    def draw(self):
        import gpu
        context = bpy.context
        if context.region != self.region:
            return
        opt = context.scene.paint_surface
        centers = [(p, self.screen(p)) for p in self.points]
        coords = [co for _, co in centers if co is not None]
        if not coords:
            return
        width = gpu.state.line_width_get()
        try:
            gpu.state.line_width_set(2)
            if not self.flat:
                right = self.area.spaces.active.region_3d.view_rotation @ Vector((opt.width*.5, 0, 0))
                for point, center in centers:
                    edge = self.project(Vector(point['point']) + right)
                    if center is not None and edge is not None:
                        radius = (edge-center).length
                        draw_shape('LINE_LOOP', [center + Vector((math.cos(i*math.pi/16), math.sin(i*math.pi/16)))*radius
                                                 for i in range(32)], (1, 1, 1, .6))
            if len(coords) > 1 and self.tool not in {'STAMP', 'TRAILS'}:
                closed = opt.closed and self.tool in {'RIBBON', 'STITCHES'}
                draw_shape('LINE_LOOP' if closed else 'LINE_STRIP', coords, (1, .49, .08, 1))
            for co in coords:
                draw_knob(co, (1, .8, .2, 1))
            for point, center in centers:
                other = self.screen(point['tangent']) if 'tangent' in point else None
                if center is not None and other is not None:
                    draw_shape('LINES', [center, other], (.3, .7, 1, 1))
                    draw_knob(other, (.3, .7, 1, 1))
        finally:
            gpu.state.line_width_set(width)

    def event(self, context, event, mouse):
        points = self.points
        if event.type == 'BACK_SPACE' and event.value == 'PRESS' and points:
            points.pop()
            self.drag = None
        elif event.type == 'LEFTMOUSE' and event.value == 'RELEASE':
            self.drag = None
        elif event.type == 'LEFTMOUSE' and event.value in {'PRESS', 'DOUBLE_CLICK'}:
            self.press(context, event, mouse)
        elif event.type in {'MOUSEMOVE', 'INBETWEEN_MOUSEMOVE'} and self.drag:
            index, part = self.drag
            hit = self.surface.pick(context, self.region, mouse)
            if part == 'stroke':
                if (Vector(hit['point']) - Vector(points[-1]['point'])).length > context.scene.paint_surface.width*.25:
                    points.append(hit)
            elif part == 'tangent':
                points[index]['tangent'] = hit
            else:
                points[index].update(hit)
                if event.is_tablet and self.tool == 'STAMP':
                    points[index]['pressure'] = max(points[index].get('pressure', 0), event.pressure)

    def press(self, context, event, mouse):
        points = self.points
        tangents = self.tool in {'RIBBON', 'STITCHES'}
        for index, point in enumerate(points):
            for part in ('tangent', 'point'):
                if part == 'tangent' and part not in point:
                    continue
                co = self.screen(point['tangent'] if part == 'tangent' else point)
                if co is not None and (mouse-co).length <= 10:
                    self.drag = (index, 'tangent' if tangents and event.shift else part)
                    return
        hit = self.surface.pick(context, self.region, mouse)
        if self.tool == 'DECAL' and len(points) == 2:
            points.pop()
        if event.is_tablet and self.tool == 'STAMP':
            hit['pressure'] = event.pressure
        points.append(hit)
        last = len(points)-1
        self.drag = (last, 'stroke' if self.tool == 'CLONE' and last else 'tangent' if tangents and event.shift else 'point')


class Projector:
    """An image held in front of the viewport."""

    def __init__(self, context, region, points, image):
        self.region, self.image = region, image
        self.area = context.area
        self.view = context.space_data.region_3d
        self.center = list(points[0]['center']) if points else [.5, .5]
        self.drag = None
        self.callback = bpy.types.SpaceView3D.draw_handler_add(self.draw, (), 'WINDOW', 'POST_PIXEL')

    @staticmethod
    def remember(view, image):
        """Keep the view, so that the projection can be aimed again from the same place."""
        image["gu_surface_view"] = [*view.view_location, *view.view_rotation, view.view_distance,
                                    float(view.view_perspective == 'ORTHO')]

    @staticmethod
    def restore(view, image):
        saved = image.get("gu_surface_view")
        if saved is not None and len(saved) == 9:
            view.view_perspective = 'ORTHO' if saved[8] else 'PERSP'
            view.view_location, view.view_rotation, view.view_distance = saved[:3], saved[3:7], saved[7]
            view.update()

    def close(self):
        bpy.types.SpaceView3D.draw_handler_remove(self.callback, 'WINDOW')

    @property
    def points(self):
        return [dict(size=(self.region.width, self.region.height), center=self.center,
                     matrix=[list(row) for row in self.view.perspective_matrix])]

    def corners(self, opt):
        """Screen corners of the image, matching the projection in the painting code."""
        x, y = self.image.size
        scale = min(self.region.width, self.region.height)*opt.scale/max(x, y, 1)
        center = Vector((self.center[0]*self.region.width, self.center[1]*self.region.height))
        turn = Matrix.Rotation(opt.rotation, 2)
        return [center + turn @ Vector(((u-.5)*x*scale, (v-.5)*y*scale))
                for u, v in ((0, 0), (1, 0), (1, 1), (0, 1))]

    def draw(self):
        import gpu
        from gpu_extras.batch import batch_for_shader
        context = bpy.context
        if context.region != self.region:
            return
        opt = context.scene.paint_surface
        corners = self.corners(opt)
        uv = [(1-x if opt.flip_x else x, 1-y if opt.flip_y else y) for x, y in ((0, 0), (1, 0), (1, 1), (0, 1))]
        shader = gpu.shader.from_builtin('IMAGE_COLOR_SCENE_LINEAR_TO_REC709_SRGB')
        batch = batch_for_shader(shader, 'TRIS', {'pos': corners, 'texCoord': uv}, indices=((0, 1, 2), (2, 3, 0)))
        blend = gpu.state.blend_get()
        try:
            gpu.state.blend_set('ALPHA')
            shader.uniform_sampler("image", gpu.texture.from_image(self.image))
            shader.uniform_float("color", (1, 1, 1, opt.reference_opacity))
            batch.draw(shader)
            draw_shape('LINE_LOOP', corners, (.2, .72, 1, 1))
        finally:
            gpu.state.blend_set(blend)

    def event(self, _context, event, mouse):
        if event.type == 'LEFTMOUSE':
            self.drag = None
            if event.value == 'PRESS':
                self.drag = mouse, self.center[:]
        elif event.type in {'MOUSEMOVE', 'INBETWEEN_MOUSEMOVE'} and self.drag:
            start, center = self.drag
            self.center = [center[0] + (mouse.x-start.x)/self.region.width,
                           center[1] + (mouse.y-start.y)/self.region.height]


STATUS = {
    'CLONE': "Click the source, then click or drag where to paint",
    'DECAL': "Click the center. A second point sets the right edge",
    'PROJECTION': "Drag to move the image",
    'STAMP': "Click to add stamps, drag to move them",
    'TRAILS': "Click to add starting points, drag to move them",
}


class SurfaceOperator:
    bl_options = {'UNDO', 'INTERNAL'}

    @classmethod
    def poll(cls, context):
        if not context.area or context.area.type not in {'VIEW_3D', 'IMAGE_EDITOR'}:
            return False
        if not painted_stack(context):
            cls.poll_message_set("Start painting this material first")
            return False
        if painted_stack(context).locked:
            cls.poll_message_set("This material is locked")
            return False
        return True


class PAINT_OT_surface_fill(SurfaceOperator, bpy.types.Operator):
    """Fill the clicked polygon, element, UV island, material or baked ID. Hold Ctrl to erase it"""
    bl_idname = "paint.surface_fill"
    bl_label = "Polygon Fill"

    erase: BoolProperty(name="Erase", options={'SKIP_SAVE'})

    def invoke(self, context, event):
        try:
            surface = Surface(context, sets=context.scene.paint_surface.sets)
            hit = surface.pick(context, context.region, Vector((event.mouse_region_x, event.mouse_region_y)))
            fill_region(context, hit, erase=self.erase)
        except (RuntimeError, ValueError) as error:
            self.report({'WARNING'}, str(error).removeprefix("Error: ").strip())
            return {'CANCELLED'}
        return {'FINISHED'}


class PAINT_OT_surface_place(SurfaceOperator, bpy.types.Operator):
    """Place handles on the surface, then press Enter to paint"""
    bl_idname = "paint.surface_place"
    bl_label = "Place on Surface"

    tool: EnumProperty(name="Tool", items=[(key, label, "") for key, label in LABELS.items()], options={'SKIP_SAVE'})
    edit: BoolProperty(options={'SKIP_SAVE'})
    index: IntProperty(default=-1, options={'SKIP_SAVE'})

    def invoke(self, context, event):
        stack = painted_stack(context)
        opt = context.scene.paint_surface
        try:
            self._surface = Surface(context)
            self._key, points, tool = None, [], self.tool
            if self.edit:
                tool, points, values, self._key = saved_mark(stack, self.index)
                for field, value in values.items():
                    setattr(opt, field, value)
                if tool != 'PROJECTION':
                    points = [dict(self._surface.restore(context, p), pressure=p.get('pressure', 1),
                                   **({'tangent': self._surface.restore(context, p['tangent'])} if 'tangent' in p else {}))
                              for p in points]
                image = stack.entries[stack.active_uid].image.get("gu_surface_image")
                if image:
                    opt.image = image
            self._tool = tool
            if tool in {'DECAL', 'PROJECTION'} and not (opt.image and opt.image.size[0]):
                raise ValueError("Choose an image in the tool settings first")
            if tool == 'PROJECTION' and context.area.type != 'VIEW_3D':
                raise ValueError("Use Projection in the 3D View")
            self._region = next(r for r in context.area.regions if r.type == 'WINDOW')
            self._owner = self.owner(context)
            if tool == 'PROJECTION':
                if self.edit:
                    Projector.restore(context.space_data.region_3d, stack.entries[stack.active_uid].image)
                self._handles = Projector(context, self._region, points, opt.image)
            else:
                self._handles = Handles(context, self._surface, self._region, tool, points)
            if not self.edit:
                try:
                    self._handles.event(context, event, self.mouse(event))
                except ValueError:
                    self._handles.close()
                    raise
        except (RuntimeError, ValueError) as error:
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}
        self.status(context)
        context.window_manager.modal_handler_add(self)
        context.area.tag_redraw()
        return {'RUNNING_MODAL'}

    def owner(self, context):
        obj, stack = context.object, painted_stack(context)
        return stack and (obj.session_uid, obj.active_material.session_uid, stack.active_uid)

    def mouse(self, event):
        return Vector((event.mouse_x-self._region.x, event.mouse_y-self._region.y))

    def status(self, context, message=""):
        hint = message or STATUS.get(self._tool, "Click to add points, drag to move them, Shift drag to bend")
        remove = "" if self._tool == 'PROJECTION' else "   Backspace: Remove Point"
        context.workspace.status_text_set(f"{hint}   Enter: Paint{remove}   Esc: Cancel")

    def finish(self, context):
        self._handles.close()
        context.workspace.status_text_set(None)
        if context.area:
            context.area.tag_redraw()

    def cancel(self, context):
        self.finish(context)

    def modal(self, context, event):
        if event.type in {'RIGHTMOUSE', 'ESC'} and event.value == 'PRESS':
            self.finish(context)
            return {'CANCELLED'}
        if event.type in {'RET', 'NUMPAD_ENTER'} and event.value == 'PRESS':
            if self.owner(context) != self._owner:
                self.finish(context)
                self.report({'WARNING'}, "The active layer changed while placing")
                return {'CANCELLED'}
            try:
                place(context, self._tool, self._handles.points, self._key)
            except (RuntimeError, ValueError) as error:
                # Keep the points, so that the problem can be fixed.
                message = str(error).removeprefix("Error: ").strip()
                self.report({'WARNING'}, message)
                self.status(context, message)
                return {'RUNNING_MODAL'}
            self.finish(context)
            return {'FINISHED'}
        mouse = self.mouse(event)
        inside = 0 <= mouse.x < self._region.width and 0 <= mouse.y < self._region.height
        if not self._handles.drag and (not inside or self.over_ui(context, event)):
            # Settings stay available while placing.
            context.area.tag_redraw()
            return {'PASS_THROUGH'}
        if event.type in {'MIDDLEMOUSE', 'WHEELUPMOUSE', 'WHEELDOWNMOUSE', 'TRACKPADPAN', 'TRACKPADZOOM'} or \
                event.type.startswith(('NUMPAD_', 'NDOF')):
            return {'PASS_THROUGH'}
        try:
            self._handles.event(context, event, mouse)
            self.status(context)
        except ValueError as error:
            self.status(context, str(error))
        context.area.tag_redraw()
        return {'RUNNING_MODAL'}

    def over_ui(self, context, event):
        return any(r.type != 'WINDOW' and r.width > 1 and r.height > 1 and
                   r.x <= event.mouse_x < r.x+r.width and r.y <= event.mouse_y < r.y+r.height
                   for r in context.area.regions)


class PAINT_OT_surface_edit(bpy.types.Operator):
    """Move the points of this mark in the viewport, or change its tool settings, then press Enter"""
    bl_idname = "paint.surface_edit"
    bl_label = "Edit on Surface"
    bl_options = {'INTERNAL'}

    index: IntProperty(default=-1, options={'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return painted_stack(context) is not None

    def invoke(self, context, _event):
        areas = [a for a in context.screen.areas if a.type == 'VIEW_3D']
        if not areas:
            self.report({'WARNING'}, "Open a 3D View to edit this")
            return {'CANCELLED'}
        area = max(areas, key=lambda a: a.width*a.height)
        region = next(r for r in area.regions if r.type == 'WINDOW')
        with context.temp_override(area=area, region=region):
            try:
                tool = saved_mark(painted_stack(context), self.index)[0]
                if context.mode == 'PAINT_TEXTURE':
                    bpy.ops.wm.tool_set_by_id(name="builtin.paint_" + tool.lower())
                bpy.ops.paint.surface_place('INVOKE_DEFAULT', edit=True, index=self.index)
            except (RuntimeError, ValueError) as error:
                self.report({'WARNING'}, str(error).removeprefix("Error: ").strip())
                return {'CANCELLED'}
        return {'FINISHED'}


# -----------------------------------------------------------------------------
# Tool settings


def draw_field(layout, context, opt, tool, field):
    if field == 'image':
        layout.template_ID(opt, 'image', open="image.open")
    elif field == 'source_layer':
        stack = painted_stack(context)
        if stack:
            layout.prop_search(opt, 'source_layer', stack, 'entries', icon='RENDERLAYERS')
    elif field in {'cap', 'taper'} and opt.closed and tool in {'RIBBON', 'STITCHES'}:
        return
    elif (tool == 'RIBBON' and field in {'spacing', 'phase'} and not opt.stripe) or \
            (field == 'invert' and not opt.stencil):
        return
    else:
        layout.prop(opt, field)


def draw_paint_color(layout, context):
    """What the tool paints with, following the same target as the brush."""
    from .paint_palette import brush_target
    kind, name = brush_target(context)
    layout.label(text=name, translate=False)
    if kind == 'COLOR':
        paint = context.tool_settings.image_paint
        brush = paint.brush
        layout.prop(paint.unified_paint_settings if not brush or brush.use_unified_color else brush, 'color', text="")
    elif kind in {'VALUE', 'HEIGHT'}:
        layout.prop(context.object.active_material, 'paint_value', text="", slider=True)


def draw_fill_settings(context, layout, _tool, *, extra=False):
    if extra or not painted_stack(context):
        return
    opt = context.scene.paint_surface
    draw_paint_color(layout, context)
    layout.prop(opt, 'region', text="")
    if opt.region == 'ID':
        layout.prop(opt, 'id_map', text="")
    layout.prop(opt, 'coverage', text="")
    layout.prop(opt, 'strength')
    if len(context.object.material_slots) > 1:
        layout.prop(opt, 'sets')


def place_settings(tool):
    def draw_settings(context, layout, _tool, *, extra=False):
        if not painted_stack(context):
            return
        opt = context.scene.paint_surface
        header = context.region.type == 'TOOL_HEADER'
        if extra:
            layout.use_property_split = True
        elif tool not in {'STAMP', 'CLONE'}:
            draw_paint_color(layout, context)
        fields = FIELDS[tool]
        for field in fields[HEADER:] if extra else fields[:HEADER] if header else fields:
            draw_field(layout, context, opt, tool, field)
        if not extra:
            layout.prop(opt, 'strength')
            if header and len(fields) > HEADER:
                layout.popover("TOPBAR_PT_tool_settings_extra", text="...")
    return draw_settings


classes = (
    PaintSurfaceSettings,
    PAINT_OT_surface_fill,
    PAINT_OT_surface_place,
    PAINT_OT_surface_edit,
)


def register():
    bpy.types.Scene.paint_surface = PointerProperty(type=PaintSurfaceSettings)


def unregister():
    del bpy.types.Scene.paint_surface
