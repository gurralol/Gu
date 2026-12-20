# SPDX-License-Identifier: GPL-2.0-or-later

"""Pattern canvas. Picking and drawing use the same local-to-pixel transform."""

import json
from math import ceil, sqrt

import bpy
from bpy.props import EnumProperty, FloatProperty, IntProperty, StringProperty
from bpy.types import Header, Menu, Operator, Panel
from mathutils import Vector

from bl_operators import garment, pattern_design as design, tailoring


def current(context):
    tools = [t for t in context.scene.blendphys_tools if t.kind == 'GARMENT']
    active = context.view_layer.objects.active
    if active:
        for tool in tools:
            g = tool.garment
            if g.result == active or any(p.obj == active for p in g.patterns):
                return tool
    return next((t for t in tools if t.garment.patterns), tools[0] if tools else None)


def active_piece(context, g):
    return next((p for p in g.patterns if p.obj and p.obj == context.view_layer.objects.active), None)


def editable(context, g):
    return (context.mode == 'OBJECT' and context.scene.is_editable and
            not (g.result or g.form or g.colliders))


def select(context, obj):
    if not obj or obj.name not in context.view_layer.objects or not obj.visible_get() or obj.hide_select:
        raise ValueError("Make the panel selectable and visible in this view layer")
    garment.make_active(context, obj)


def redraw(context):
    for win in context.window_manager.windows:
        for area in win.screen.areas:
            if area.type in {'PATTERN', 'VIEW_3D', 'TOOLS'}:
                area.tag_redraw()


def length(scene, value):
    units = scene.unit_settings
    if units.system == 'NONE':
        return f"{value:.4g}"
    return bpy.utils.units.to_string(units.system, 'LENGTH', value * units.scale_length, precision=4)


class Piece:
    def __init__(self, obj):
        self.obj = obj
        self.w, self.h = design.dimensions(obj)
        x, z, right, top = design.bounds(obj)
        self.mid = Vector(((x + right) * .5, (z + top) * .5))
        self.factor = Vector((obj.scale.x, abs(obj.scale.z)))
        self.edges = design.edge_counts(obj.data)
        self.boundary = {v for edge, n in self.edges.items() if n == 1 for v in edge}

    def place(self, center, scale):
        self.center = center
        self.scale = scale
        self.points = [self.project(v.co) for v in self.obj.data.vertices]

    def project(self, v):
        return self.center + (Vector((v[0], v[2])) - self.mid) * self.factor * self.scale

    def unproject(self, mouse):
        v = (mouse - self.center) / self.scale
        return Vector((self.mid.x + v.x / self.factor.x, 0, self.mid.y + v.y / self.factor.y))

    def nearest(self, mouse, boundary):
        candidates = self.boundary if boundary else range(len(self.points))
        return min(candidates, key=lambda i: (mouse - self.points[i]).length_squared, default=None)


def pieces(context, g):
    items = [Piece(p.obj) for p in g.patterns if p.obj and p.obj.type == 'MESH' and
             p.obj.data.vertices and p.obj.scale.x and p.obj.scale.z]
    if not items:
        return []
    width, height = context.region.width, context.region.height
    space = context.space_data
    cols = min(len(items), max(1, round(sqrt(len(items) * width / max(height, 1)))))
    rows = ceil(len(items) / cols)
    cw, ch = width / cols, max(1, height - 58) / rows
    scale = min(max(cw - 42, 1) / max(.0001, max(p.w for p in items)),
                max(ch - 56, 1) / max(.0001, max(p.h for p in items))) * space.zoom
    for i, p in enumerate(items):
        center = Vector((cw * (i % cols + .5), height - 12 - ch * (i // cols + .5)))
        origin = Vector((width / 2, height / 2))
        p.place(origin + (center - origin) * space.zoom + Vector(space.offset), scale)
    return items


INK = (.83, .88, .94, 1)
MUTED = (.58, .66, .72, 1)
BLUE = (.29, .81, 1, 1)
GOLD = (1, .69, .25, 1)
COLORS = {'DART': GOLD, 'CUT': (1, .38, .36, 1), 'FOLD': (.74, .6, 1, 1), 'CURVE': BLUE}
HINTS = {'EDIT': "Select a piece or drag a boundary point or handle",
         'CURVE': "Drag between two boundary points to fit a Bézier curve",
         'CUT': "Drag along internal edges to cut a slit",
         'DART': "Drag along a straight interior row to pinch a dart",
         'FOLD': "Drag along internal edges to pre-fold the fabric"}
_preview = None


def draw():
    import blf
    import gpu
    from gpu_extras.batch import batch_for_shader

    context = bpy.context
    width, height = context.region.width, context.region.height
    shader = gpu.shader.from_builtin('UNIFORM_COLOR')

    def batch(kind, points, color, indices=None):
        if not points or indices == []:
            return
        data = batch_for_shader(shader, kind, {"pos": points}, indices=indices)
        shader.bind()
        shader.uniform_float("color", color)
        data.draw(shader)

    def label(x, y, text, color=INK, size=12, center=False):
        blf.size(0, size * context.preferences.system.ui_scale)
        blf.color(0, *color)
        blf.position(0, x - blf.dimensions(0, text)[0] * .5 if center else x, y, 0)
        blf.draw(0, text)

    def markers(points, radius, color):
        tris = []
        for x, y in points:
            a, b = (x - radius, y - radius), (x + radius, y - radius)
            c, d = (x + radius, y + radius), (x - radius, y + radius)
            tris.extend((a, b, c, a, c, d))
        batch('TRIS', tris, color)

    def rect(bottom, top, color):
        batch('TRIS', [(0, bottom), (width, bottom), (width, top), (0, top)], color, [(0, 1, 2), (0, 2, 3)])

    rect(0, height, (.115, .127, .145, 1))
    tool = current(context)
    if not tool or not tool.garment.patterns:
        label(width / 2, height / 2, "Add a pattern in Tools  ›  Garment Setup", center=True)
        return
    g = tool.garment
    items = pieces(context, g)
    if not items:
        label(20, height / 2, "Restore missing or empty panels in Tools")
        return
    step = items[0].scale * .05
    while step < 15:
        step *= 2
    while step > 45:
        step /= 2
    offset = context.space_data.offset
    lines = []
    for i in range(ceil(width / step)):
        x = i * step + offset[0] % step
        lines.extend(((x, 0), (x, height)))
    for i in range(ceil(height / step)):
        y = i * step + offset[1] % step
        lines.extend(((0, y), (width, y)))
    batch('LINES', lines, (.148, .162, .18, 1))
    for panel in items:
        obj = panel.obj
        mesh = obj.data
        active = obj == context.view_layer.objects.active
        if g.result and 0 <= g.preview_piece < len(g.patterns):
            active = g.patterns[g.preview_piece].obj == obj
        color = BLUE if active else MUTED
        points = panel.points
        batch('TRIS', points, (.12, .29, .36, 1) if active else (.22, .26, .30, 1),
              [tuple(t.vertices) for t in mesh.loop_triangles])
        if active and (g.design_mode != 'EDIT' or g.show_grid):
            batch('LINES', points, (.19, .39, .46, 1), list(panel.edges))
        batch('LINES', points, color, [pair for pair, n in panel.edges.items() if n == 1])
        x, y = panel.center
        y -= panel.h * panel.scale * .5
        linked = any(p.obj != obj and p.obj.data == mesh for p in items)
        label(x, y - 18, obj.name + ("  ·  Linked" if linked else ""), color, 12, True)
        label(x, y - 34, length(context.scene, panel.w) + "  ×  " + length(context.scene, panel.h),
              MUTED, 11, True)
        if active and not g.result:
            markers([points[i] for i in panel.boundary], 1.65, BLUE)
        for seam in g.seams:
            if obj not in (seam.first, seam.second) or (not seam.allowance and seam.closure == 'SEWN'):
                continue
            try:
                garment.check_seam(seam)
            except ValueError:
                continue
            for side, (owner, run) in enumerate(zip((seam.first, seam.second), json.loads(seam.runs))):
                if obj != owner:
                    continue
                if seam.allowance:
                    cut = [panel.project(v) for v in tailoring.allowance_points(obj, run, seam.allowance)]
                    batch('LINE_STRIP', [points[run[0]], *cut, points[run[-1]]], COLORS['CUT'])
                    batch('LINE_STRIP', [points[i] for i in run], GOLD)
                if seam.closure != 'SEWN':
                    markers([points[pair[side]] for pair in tailoring.pairs(seam, 1)], 2.5, MUTED)
                    markers([points[pair[side]] for pair in seam.pairs()], 2.5, GOLD)
        data = design.marks(mesh)
        try:
            design.validate(obj, data)
        except ValueError:
            label(x, y + 10, "Topology changed", GOLD, center=True)
            continue
        for mark in data:
            kind, path = mark['kind'], mark['path']
            if kind == 'CURVE':
                if active and not g.result and g.design_mode == 'EDIT':
                    handles = [panel.project(h) for h in mark['handles']]
                    batch('LINES', [points[path[0]], handles[0], points[path[-1]], handles[1]], GOLD)
                    markers(handles, 3.5, GOLD)
                continue
            coords = [points[i] for i in path]
            if kind == 'DART':
                try:
                    pairs = design.dart_pairs(mesh, path)
                except ValueError:
                    continue
                for run in zip(*pairs):
                    edge = [coords[j].lerp(points[i], design.dart_intake(j, len(path)))
                            for j, i in enumerate(run, 1)]
                    batch('LINE_STRIP', [coords[0], *edge, coords[-1]], GOLD)
            batch('LINE_STRIP', coords, COLORS[kind])
    if _preview and _preview[0] == context.area.as_pointer():
        batch('LINES', _preview[1:], GOLD)
    rect(0, 29, (.085, .092, .105, 1))
    hint = HINTS[g.design_mode] if editable(context, g) else "Return to Object Mode to edit"
    if g.result:
        hint = "Select a piece to highlight its outline on the fitting"
    label(12, 10, hint, MUTED, 11)
    if width > 530:
        label(width - 91, 10, "Grid  " + length(context.scene, step / items[0].scale), MUTED, 11)


class PATTERN_OT_view(Operator):
    bl_idname = "pattern.view"
    bl_label = "Navigate Pattern"
    action: EnumProperty(items=(('FIT', "Frame All", ""), ('PAN', "Pan", ""),
                                ('IN', "Zoom In", ""), ('OUT', "Zoom Out", "")))

    def execute(self, context):
        space = context.space_data
        space.zoom, space.offset = 1, (0, 0)
        context.area.tag_redraw()
        return {'FINISHED'}

    def invoke(self, context, event):
        space = context.space_data
        if self.action == 'FIT':
            return self.execute(context)
        self.origin = Vector(space.offset)
        self.start = Vector((event.mouse_region_x, event.mouse_region_y))
        if self.action == 'PAN':
            context.window_manager.modal_handler_add(self)
            return {'RUNNING_MODAL'}
        center = Vector((context.region.width, context.region.height)) * .5
        before = space.zoom
        space.zoom *= 1.15 if self.action == 'IN' else 1 / 1.15
        space.offset = self.origin + (self.start - center - self.origin) * (1 - space.zoom / before)
        context.area.tag_redraw()
        return {'FINISHED'}

    def modal(self, context, event):
        if event.type == 'MOUSEMOVE':
            context.space_data.offset = self.origin + Vector((event.mouse_region_x, event.mouse_region_y)) - self.start
        if event.type == 'ESC':
            context.space_data.offset = self.origin
        context.area.tag_redraw()
        return {'FINISHED'} if event.type in {'MIDDLEMOUSE', 'ESC'} else {'RUNNING_MODAL'}


def apply_move(obj, index, point, handle):
    mesh = obj.data
    data = design.marks(mesh)
    design.validate(obj, data)
    if handle:
        mark, slot = handle
        data[mark]['handles'][slot] = list(point)
        design.apply_curve(mesh, data[mark])
    else:
        for mark in data:
            if mark['kind'] == 'CURVE' and index in mark['path'][1:-1]:
                raise ValueError("Drag the orange handles to adjust this curve")
        design.deform(mesh, {index: point})
        for mark in data:
            if mark['kind'] == 'CURVE' and index in mark['path']:
                design.apply_curve(mesh, mark)
    design.store(mesh, data)


class PATTERN_OT_edit(Operator):
    """Select a piece, drag a point or handle, or draw between two points"""
    bl_idname = "pattern.edit"
    bl_label = "Edit Pattern"
    bl_options = {'UNDO', 'INTERNAL'}

    @classmethod
    def register(cls):
        if not bpy.app.background:
            cls._draw = bpy.types.SpacePattern.draw_handler_add(draw, (), 'WINDOW', 'POST_PIXEL')

    @classmethod
    def unregister(cls):
        if hasattr(cls, "_draw"):
            bpy.types.SpacePattern.draw_handler_remove(cls._draw, 'WINDOW')
            del cls._draw

    def invoke(self, context, event):
        tool = current(context)
        if not tool or context.mode != 'OBJECT' or not context.scene.is_editable:
            return {'CANCELLED'}
        if not tool.garment.result and not editable(context, tool.garment):
            return {'CANCELLED'}
        g = tool.garment
        mouse = Vector((event.mouse_region_x, event.mouse_region_y))
        self.start = mouse
        self.mode = g.design_mode
        self.handle = None
        for p in pieces(context, g):
            if self.mode == 'EDIT' and p.obj == context.view_layer.objects.active:
                for i, mark in enumerate(design.marks(p.obj.data)):
                    for j, h in enumerate(mark.get('handles', [])):
                        if (p.project(h) - mouse).length <= 9:
                            self.handle = (i, j)
            dx, dy = mouse - p.center
            if self.handle or (abs(dx) <= p.w * p.scale / 2 + 10 and abs(dy) <= p.h * p.scale / 2 + 10):
                break
        else:
            return {'CANCELLED'}
        try:
            if g.result:
                select(context, g.result)
                index = next(i for i, pattern in enumerate(g.patterns) if pattern.obj == p.obj)
                g.preview_piece = -1 if g.preview_piece == index else index
                redraw(context)
                return {'FINISHED'}
            select(context, p.obj)
            if not p.obj.data.is_editable or p.obj.data.shape_keys:
                raise ValueError("Use an editable panel without shape keys")
            design.validate(p.obj, design.marks(p.obj.data))
        except ValueError as exc:
            self.report({'WARNING'}, str(exc))
            return {'CANCELLED'}
        redraw(context)
        self.panel = p
        self.index = p.nearest(mouse, self.mode in {'EDIT', 'CURVE'})
        if not self.handle and (self.index is None or (p.points[self.index] - mouse).length > 14):
            return {'FINISHED'}
        self.depth = g.fold_depth
        if self.mode == 'EDIT':
            self.original = [v.co.copy() for v in p.obj.data.vertices]
            self.data = design.marks(p.obj.data)
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def restore(self):
        mesh = self.panel.obj.data
        for v, co in zip(mesh.vertices, self.original):
            v.co = co
        design.store(mesh, self.data)

    def cancel(self, context):
        global _preview
        _preview = None
        if self.mode == 'EDIT':
            self.restore()
        redraw(context)

    def modal(self, context, event):
        global _preview
        if event.type in {'ESC', 'RIGHTMOUSE'}:
            self.cancel(context)
            return {'CANCELLED'}
        mouse = Vector((event.mouse_region_x, event.mouse_region_y))
        p = self.panel
        finish = event.type == 'LEFTMOUSE' and event.value == 'RELEASE'
        if event.type != 'MOUSEMOVE' and not finish:
            return {'RUNNING_MODAL'}
        moved = (mouse - self.start).length > 3
        try:
            if self.mode == 'EDIT':
                self.restore()
                if moved:
                    apply_move(p.obj, self.index, p.unproject(mouse), self.handle)
            else:
                end = p.nearest(mouse, self.mode == 'CURVE')
                if end is None:
                    return {'CANCELLED'}
                _preview = (context.area.as_pointer(), p.points[self.index], p.points[end])
                if finish and moved:
                    design.add_mark(p.obj, self.mode, self.index, end, self.depth)
        except ValueError as exc:
            self.cancel(context)
            self.report({'WARNING'}, str(exc))
            return {'CANCELLED'}
        if finish:
            _preview = None
        redraw(context)
        return {'FINISHED'} if finish else {'RUNNING_MODAL'}


class PATTERN_OT_piece(Operator):
    bl_idname = "pattern.piece"
    bl_label = "Pattern Piece"
    bl_options = {'UNDO'}

    action: EnumProperty(items=(
        ('SIZE', "Dimensions", "Resize this piece and its linked copies"),
        ('MIRROR', "Mirror Linked", "Make a reflected piece sharing the same editable pattern"),
        ('UNLINK', "Make Independent", "Keep this shape and stop sharing edits"),
        ('REMOVE', "Remove Guide", "Remove shaping or release a Bézier curve into editable points"),
        ('CLEAR', "Clear Guides", "Remove all shaping guides, keeping the outline"),
    ))
    index: IntProperty(default=-1)
    width: FloatProperty(name="Width", min=.0001, subtype='DISTANCE')
    length: FloatProperty(name="Height", min=.0001, subtype='DISTANCE')

    @classmethod
    def poll(cls, context):
        tool = current(context)
        return bool(tool and editable(context, tool.garment) and active_piece(context, tool.garment))

    @classmethod
    def description(cls, _context, properties):
        return properties.bl_rna.properties["action"].enum_items[properties.action].description

    def draw(self, context):
        self.layout.use_property_split = True
        self.layout.prop(self, "width")
        self.layout.prop(self, "length")
        if context.active_object.data.users > 1:
            self.layout.label(text="Linked pieces will resize together", icon='LINKED')

    def invoke(self, context, event):
        if self.action == 'SIZE':
            self.width, self.length = design.dimensions(context.active_object)
            return context.window_manager.invoke_props_dialog(self, title="Pattern Dimensions")
        if self.action == 'CLEAR':
            return context.window_manager.invoke_confirm(self, event, title="Clear all pattern guides?")
        return self.execute(context)

    def execute(self, context):
        g = current(context).garment
        piece = active_piece(context, g)
        obj = piece.obj
        if not obj.is_editable or not obj.data.is_editable or obj.data.shape_keys:
            self.report({'ERROR'}, "Use an editable panel without shape keys")
            return {'CANCELLED'}
        try:
            match self.action:
                case 'SIZE':
                    design.resize(obj, self.width, self.length)
                case 'MIRROR':
                    design.mirror(context, g, piece)
                case 'UNLINK':
                    if obj.data.users < 2:
                        return {'CANCELLED'}
                    obj.data = obj.data.copy()
                case 'REMOVE':
                    data = design.marks(obj.data)
                    if not 0 <= self.index < len(data):
                        return {'CANCELLED'}
                    del data[self.index]
                    design.store(obj.data, data)
                case 'CLEAR':
                    design.store(obj.data, [])
        except ValueError as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        redraw(context)
        return {'FINISHED'}


class PATTERN_OT_choose(Operator):
    """Activate the garment's first available piece or its fitting"""
    bl_idname = "pattern.choose"
    bl_label = "Choose Garment"
    bl_options = {'UNDO'}
    uid: StringProperty()

    def execute(self, context):
        for tool in context.scene.blendphys_tools:
            if tool.uid == self.uid and tool.kind == 'GARMENT' and context.mode == 'OBJECT':
                g = tool.garment
                try:
                    select(context, g.result or next((p.obj for p in g.patterns if p.obj), None))
                except ValueError as exc:
                    self.report({'WARNING'}, str(exc))
                    return {'CANCELLED'}
                redraw(context)
                return {'FINISHED'}
        return {'CANCELLED'}


class PATTERN_MT_garments(Menu):
    bl_label = "Garment"

    def draw(self, context):
        for tool in context.scene.blendphys_tools:
            if tool.kind == 'GARMENT' and tool.garment.patterns:
                self.layout.operator("pattern.choose", text=tool.name, translate=False).uid = tool.uid


class PATTERN_MT_edit(Menu):
    bl_label = "Piece"

    def draw(self, context):
        layout = self.layout
        layout.operator("pattern.view", text="Frame All", icon='VIEWZOOM').action = 'FIT'
        layout.separator()
        for action, text, icon in (('SIZE', "Dimensions", 'DRIVER_DISTANCE'), ('MIRROR', "Mirror Linked", 'MOD_MIRROR'),
                                   ('UNLINK', "Make Independent", 'UNLINKED')):
            row = layout.row()
            if action == 'UNLINK':
                row.enabled = bool(context.active_object and context.active_object.data and
                                   context.active_object.data.users > 1)
            row.operator("pattern.piece", text=text, icon=icon).action = action
        tool = current(context)
        if tool and (piece := active_piece(context, tool.garment)):
            data = design.marks(piece.obj.data)
            if data:
                layout.separator()
                for i, mark in enumerate(data):
                    op = layout.operator("pattern.piece", text=f"Remove {mark['kind'].title()} {i + 1}", icon='X')
                    op.action, op.index = 'REMOVE', i
                layout.operator("pattern.piece", text="Clear Guides").action = 'CLEAR'


class PATTERN_PT_measure(Panel):
    bl_space_type = 'PATTERN'
    bl_region_type = 'HEADER'
    bl_label = "Measurements"
    bl_ui_units_x = 20

    def draw(self, context):
        layout = self.layout
        tool = current(context)
        if not tool:
            return
        g = tool.garment
        if piece := active_piece(context, g):
            w, h = design.dimensions(piece.obj)
            layout.label(text=piece.obj.name, icon='MESH_PLANE', translate=False)
            layout.operator("pattern.piece", text=f"{length(context.scene, w)}  ×  {length(context.scene, h)}",
                            icon='DRIVER_DISTANCE').action = 'SIZE'
            layout.separator()
        if not g.seams:
            layout.label(text="No paired edges")
        else:
            layout.label(text="Seam lengths", icon='EDGESEL')
        for seam in g.seams:
            row = layout.row()
            row.label(text=seam.name, translate=False)
            try:
                a, b = design.seam_lengths(seam)
            except ValueError:
                row.label(text="Pair again", icon='ERROR')
                continue
            row.label(text=length(context.scene, a))
            row.label(text=length(context.scene, b))
            delta = abs(a - b)
            row.label(text=length(context.scene, delta) if delta > .00001 else "",
                      icon='ERROR' if delta > .00001 else 'CHECKMARK')


class PATTERN_HT_header(Header):
    bl_space_type = 'PATTERN'

    def draw(self, context):
        layout = self.layout
        layout.template_header()
        tool = current(context)
        if not tool:
            layout.label(text="Pattern Editor")
            return
        g = tool.garment
        name = layout.row(align=True)
        name.ui_units_x = 5
        name.menu("PATTERN_MT_garments", text=tool.name, translate=False, icon='MOD_CLOTH')
        layout.menu("PATTERN_MT_edit")
        layout.popover(panel="PATTERN_PT_measure", text="Measure", icon='DRIVER_DISTANCE')
        layout.separator_spacer()
        row = layout.row(align=True)
        row.enabled = editable(context, g)
        if context.region.width / context.preferences.system.ui_scale > 600:
            row.prop(g, "design_mode", expand=True)
        else:
            row.prop(g, "design_mode", text="")
        if g.design_mode == 'FOLD':
            row.prop(g, "fold_depth")
        layout.prop(g, "show_grid", text="", icon='GRID')


classes = (
    PATTERN_OT_view,
    PATTERN_OT_edit,
    PATTERN_OT_piece,
    PATTERN_OT_choose,
    PATTERN_MT_garments,
    PATTERN_MT_edit,
    PATTERN_PT_measure,
    PATTERN_HT_header,
)
