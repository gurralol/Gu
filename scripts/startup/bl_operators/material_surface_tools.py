# SPDX-License-Identifier: GPL-2.0-or-later
"""Interactive surface tools for editable Material Paint stacks."""

import math

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, FloatVectorProperty, IntProperty, PointerProperty, StringProperty
from bpy.types import Operator, Panel, PropertyGroup

from . import material_surface_mesh as surf, material_surface_source as source, paint_stack
from .material_surface_source import rebuild


TOOLS = [
    ('FILL', "Polygon Fill", "Paint the chosen region on the active coverage or mask"),
    ('STITCHES', "Stitches", "Place editable stitches along a path on the surface"),
    ('RIBBON', "Ribbon", "Sweep a continuous strip along surface handles"),
    ('DECAL', "Decal", "Place an image over a curved surface across UV seams"),
    ('PROJECTION', "Projection", "Project an image or its luminance from the 3D View"),
    ('CLONE', "Aligned Clone", "Copy surface channels with a fixed offset from one frozen source"),
    ('STAMP', "Material Stamp", "Stamp coordinated color, roughness, metallic, height and normals"),
    ('TRAILS', "Particle Trails", "Draw repeatable rain, runoff, cracks or impacts"),
]
MODES = [
    ('FACE', "Face", "The clicked polygon"),
    ('ELEMENT', "Connected Element", "Faces sharing edges, stopping at hidden faces"),
    ('ISLAND', "UV Island", "Stop where the UVs split along a mesh edge"),
    ('MATERIAL', "Material", "Visible faces assigned to this material slot"),
    ('ID', "Baked ID", "Sample the clicked ID and match its texels across the visible mesh"),
]


def _refresh_tools(_settings, context):
    if context.screen:
        for area in context.screen.areas:
            if area.type in {'VIEW_3D', 'IMAGE_EDITOR'}:
                area.tag_redraw()


class MaterialSurfaceSettings(PropertyGroup):
    tool: EnumProperty(name="Tool", items=TOOLS, update=_refresh_tools)
    width: FloatProperty(name="Width", min=.00001, default=.14, subtype='DISTANCE', precision=4)
    spacing: FloatProperty(name="Spacing", min=.00001, default=.19, subtype='DISTANCE', precision=4)
    twist: FloatProperty(name="Twist", subtype='ANGLE')
    taper: FloatProperty(name="Taper", min=0, max=1, subtype='FACTOR')
    closed: BoolProperty(name="Closed Loop")
    smooth: BoolProperty(name="Smooth")
    profile: EnumProperty(name="Width Profile", items=[
        ('CONSTANT', "Constant", ""), ('BELL', "Bell", "Narrow ends and a full middle"),
        ('PULSE', "Pulse", "Three pulses along the path")])
    cap: EnumProperty(name="End Caps", items=[
        ('ROUND', "Round", ""), ('FLAT', "Flat", ""), ('SQUARE', "Square", "")])
    stripe: BoolProperty(name="Stripe Texture")
    phase: FloatProperty(name="Texture Phase", min=0, max=1)
    image: PointerProperty(name="Image", type=bpy.types.Image)
    scale: FloatProperty(name="Scale", min=.001, default=1.)
    rotation: FloatProperty(name="Rotation", subtype='ANGLE')
    depth: FloatProperty(name="Depth", subtype='DISTANCE', min=.00001, default=.1)
    angle: FloatProperty(name="Facing Limit", subtype='ANGLE', min=0, max=3.141593, default=1.396263)
    wrap: BoolProperty(name="Wrap over Curves", default=True)
    opacity: FloatProperty(name="Opacity", min=0, max=1, default=1., subtype='FACTOR')
    use_color: BoolProperty(name="Base Color", default=True)
    use_roughness: BoolProperty(name="Roughness")
    use_metallic: BoolProperty(name="Metallic")
    use_height: BoolProperty(name="Height")
    flip_x: BoolProperty(name="Flip Horizontal")
    flip_y: BoolProperty(name="Flip Vertical")
    lock_view: BoolProperty(name="Lock View", default=True)
    reference_opacity: FloatProperty(name="Overlay Opacity", subtype='FACTOR', min=0, max=1, default=.45)
    stencil: BoolProperty(name="Use as Stencil")
    invert: BoolProperty(name="Invert Stencil")
    source_layer: StringProperty(name="Source Layer", description="Leave empty to sample the active layer")
    mark: EnumProperty(name="Mark", items=source.stamps.STAMPS)
    tint: FloatVectorProperty(name="Tint", subtype='COLOR', size=3, min=0, max=1, default=(.61, .65, .71))
    relief: FloatProperty(name="Relief", min=-1., max=1., default=.12, precision=3)
    pressure_height: BoolProperty(name="Pressure for Height", default=True,
                                  description="Modulate height and the normal slope independently of opacity")
    trail: EnumProperty(name="Pattern", items=source.trails.KINDS)
    particles: IntProperty(name="Particles", min=1, max=48, default=5)
    steps: IntProperty(name="Steps", min=2, max=128, default=18)
    seed: IntProperty(name="Seed", min=0, default=11)
    field: FloatVectorProperty(name="World Field", size=3, default=(0., 0., -1.), min=-1., max=1.)
    travel: FloatProperty(name="Travel", min=.0001, default=.65, subtype='DISTANCE')
    turbulence: FloatProperty(name="Turbulence", subtype='FACTOR', min=0., max=1., default=.46)
    mode: EnumProperty(name="Region", items=MODES)
    native_tool: EnumProperty(name="Tool", items=TOOLS[:3] + TOOLS[-1:] + TOOLS[3:5] + TOOLS[6:7] + TOOLS[5:6], update=_refresh_tools)
    native_mode: EnumProperty(name="Region", items=MODES)
    action: EnumProperty(name="Coverage", items=[
        ('ADD', "Add", "Reveal the chosen area"), ('SUBTRACT', "Subtract", "Erase the chosen area"),
        ('REPLACE', "Replace", "Clear the visible surface of each affected set before filling")])
    role: EnumProperty(name="ID Map", items=[
        ('MATERIAL_ID', "Material ID", "Baked material pass index"),
        ('OBJECT_ID', "Object ID", "Baked object pass index")])
    sets: BoolProperty(name="Across Texture Sets", description="Use the selected coverage or mask in each texture set")
    strength: FloatProperty(name="Strength", min=0, max=1, default=1., subtype='FACTOR')


def settings(context):
    return context.scene.material_surface


def native_for(context):
    obj = getattr(context, 'object', None)
    if obj and obj.type == 'MESH' and obj.active_material:
        stack = obj.active_material.native_paint
        if stack.version and stack.active_uid:
            return stack


def stack_for(context):
    obj = getattr(context, 'object', None)
    if obj and obj.type == 'MESH' and obj.active_material:
        stack = obj.active_material.paint_stack
        if stack.version == 2 and stack.active:
            return stack


NATIVE_FIELDS = {tool: tuple(key for key in source.FIELDS[tool] if key != 'opacity')
                 for tool in ('RIBBON', 'STITCHES', 'TRAILS', 'PROJECTION', 'STAMP', 'CLONE')}
NATIVE_FIELDS['DECAL'] = ('width', 'scale', 'rotation', 'depth', 'angle', 'wrap')


def native_canvas_key(obj, stack):
    entry = stack.entries.get(stack.active_uid)
    image = entry.image if entry else None
    return (obj.session_uid, obj.active_material.session_uid, stack.active_uid,
            image.session_uid if image else None)


def path_data(stack, index):
    entry = stack.entries.get(stack.active_uid)
    history = entry.image.get('_gu_native_dabs') if entry and entry.image else None
    data = history.get(f'path_{index}') if hasattr(history, 'get') else None
    return decode_path(data)


def mark_data(stack):
    entry = stack.entries.get(stack.active_uid)
    image = entry.image if entry else None
    if not image:
        raise ValueError("Select the color canvas of a material stamp or aligned clone")
    layer = stack.entries[stack.entries[entry.parent_uid].parent_uid]
    if '_gu_native_clone' in image:
        uid = image.get('_gu_native_clone_source')
        original = stack.entries.get(uid) if isinstance(uid, str) else None
        if not original or original.kind != 'LAYER':
            raise ValueError("Restore the original clone source to resample it")
        kind, points, values = decode_path(image['_gu_native_clone'])
        if kind != 'RIBBON':
            raise ValueError("Invalid aligned clone placement")
        return 'CLONE', points, dict(width=values['width'], source_layer=original.name,
                                     strength=layer.opacity, source_uid=uid)
    return decode_stamp(image.get('_gu_native_stamp'), layer.opacity)


def decode_stamp(data, opacity):
    if (getattr(data, 'typecode', None) != 'd' or not 29 <= len(data) <= 2324 or
            not all(map(math.isfinite, data)) or (data[0], data[1]) != (1, 5) or data[7] <= 0 or
            data[12] not in range(len(source.stamps.STAMPS)) or data[15] not in (0, 1) or
            not -1 <= data[14] <= 1 or any(not 0 <= t <= 1 for t in data[16:19]) or
            data[19] not in range(1, 257) or len(data) != 20 + 9 * data[19]):
        raise ValueError("Missing or damaged stamp placement")
    values = dict(mark=source.stamps.STAMPS[int(data[12])][0], width=data[7], rotation=data[13],
                  relief=data[14], pressure_height=bool(data[15]), tint=data[16:19], strength=opacity)
    points = []
    for i in range(20, len(data), 9):
        if data[i] or not 0 <= data[i+8] <= 1:
            raise ValueError("Invalid material stamp pressure or handle")
        points.append(dict(bound_handle(data[i:i+8]), pressure=data[i+8]))
    return 'STAMP', points, values


def bound_handle(record):
    tangent, face, a, b, c, *weights = record
    if (tangent not in (0, 1) or any(v < 0 or int(v) != v or v >= 2**31 for v in (face, a, b, c)) or
            min(weights) < -.001 or abs(sum(weights)-1) > .001):
        raise ValueError("Invalid path anchor")
    return dict(face=int(face), vertices=list(map(int, (a, b, c))), weights=weights)


def decode_path(data):
    if (getattr(data, 'typecode', None) != 'd' or not 28 <= len(data) <= 4108 or
            (len(data)-12) % 8 or data[0] != 1 or not all(map(math.isfinite, data)) or
            data[1] not in (0, 1, 2, 3, 4) or data[2] not in (0, 1, 2) or data[3] not in (0, 1, 2) or
            any(x not in (0, 1) for x in data[4:7]) or min(data[7:9]) <= 0):
        raise ValueError("Missing or damaged surface path")
    tool = ('RIBBON', 'STITCHES', 'TRAILS', 'DECAL', 'PROJECTION')[int(data[1])]
    values = dict(profile=('CONSTANT', 'BELL', 'PULSE')[int(data[2])],
                  cap=('ROUND', 'FLAT', 'SQUARE')[int(data[3])], closed=bool(data[4]),
                  stripe=bool(data[5]), smooth=bool(data[6]), width=data[7], spacing=data[8],
                  taper=data[9], twist=data[10], phase=data[11])
    start = 12
    if tool == 'PROJECTION':
        if (len(data) != 44 or min(data[28:30]) <= 0 or data[32] <= 0 or
                any(v not in (0, 1) for v in data[34:39])):
            raise ValueError("Invalid projection recipe")
        view = dict(matrix=[data[i:i+4] for i in range(12, 28, 4)], size=data[28:30], center=data[30:32])
        values.update(scale=data[32], rotation=data[33], flip_x=bool(data[34]), flip_y=bool(data[35]),
                      stencil=bool(data[36]), invert=bool(data[37]), lock_view=bool(data[38]),
                      reference_opacity=data[39])
        return tool, [view], values
    if tool == 'DECAL':
        if len(data) not in (28, 36) or data[12] <= 0 or data[14] <= 0 or data[16] not in (0, 1):
            raise ValueError("Invalid decal recipe")
        values.update(scale=data[12], rotation=data[13], depth=data[14], angle=data[15], wrap=bool(data[16]))
        start = 20
    if tool == 'TRAILS':
        if len(data) < 36 or data[12] not in (0, 1, 2, 3):
            raise ValueError("Invalid trail recipe")
        values.update(trail=source.trails.KINDS[int(data[12])][0], particles=int(data[13]),
                      steps=int(data[14]), seed=int(data[15]), travel=data[16],
                      turbulence=data[17], field=data[18:21])
        start = 28
    points = []
    for i in range(start, len(data), 8):
        handle = bound_handle(data[i:i+8])
        if data[i]:
            if not points or 'tangent' in points[-1]:
                raise ValueError("Invalid path tangent")
            points[-1]['tangent'] = handle
        else:
            points.append(handle)
    return tool, points, values


def paint_path(context, tool, points, index=-1, source_uid=""):
    if not points:
        raise ValueError("Place path handles on the surface")
    opt = settings(context)
    stroke = []
    for point in ([] if tool == 'PROJECTION' else points):
        for handle in (point, point.get('tangent')):
            if handle:
                stroke.append(dict(name="Handle", location=handle['point'], is_start=handle is point,
                                   mouse=(0, 0), mouse_event=(0, 0), pressure=handle.get('pressure', 1), size=1,
                                   x_tilt=0, y_tilt=0, time=0))
    paint = context.tool_settings.image_paint
    brush = paint.brush
    color = (paint.unified_paint_settings if not brush or brush.use_unified_color else brush).color
    kwargs = {'path_' + field: getattr(opt, field) for field in NATIVE_FIELDS[tool]}
    if tool == 'PROJECTION':
        view = points[0]
        kwargs.update(path_matrix=[x for row in view['matrix'] for x in row],
                      path_center=view['center'], path_viewport=view['size'])
    if tool in {'DECAL', 'PROJECTION'}:
        if not opt.image:
            raise ValueError("Choose a decal image to place or resample")
        kwargs['path_image'] = opt.image.session_uid
    result = bpy.ops.paint.native_record(
        'EXEC_DEFAULT', False, path_tool=tool, path_source_uid=source_uid, region_face=points[0].get('face', 0), stroke=stroke,
        action='DRAW' if index < 0 else 'REPATH', index=max(0, index),
        color=color, strength=opt.strength, **kwargs)
    if result != {'FINISHED'}:
        raise ValueError("Could not record this surface path")


def paint_region(context, mesh, point, erase=False):
    opt = settings(context)
    obj = context.object
    if native_for(context):
        paint = context.tool_settings.image_paint
        brush = paint.brush
        color = (paint.unified_paint_settings if not brush or brush.use_unified_color else brush).color
        status = bpy.ops.paint.native_record(
            'EXEC_DEFAULT', False, region_face=point['face'], region_mode=opt.native_mode,
            region_uv=point['uv'], region_id_role=opt.role,
            region_sets=opt.sets, region_replace=not erase and opt.action == 'REPLACE',
            color=color, strength=opt.strength, erase=erase or opt.action == 'SUBTRACT')
        if status != {'FINISHED'}:
            raise ValueError("Could not fill the selected region")
        return None
    count = surf.fill(obj, mesh, point['face'], point['uv'], mode=opt.mode,
                      action='SUBTRACT' if erase else opt.action, sets=opt.sets,
                      role=opt.role, strength=opt.strength)
    context.view_layer.update()
    paint_stack.select_canvas(obj.active_material)
    if context.area and context.area.type == 'IMAGE_EDITOR':
        context.space_data.image = paint_stack.layer_canvas(stack_for(context).active)
    return count


class MATERIAL_OT_surface_draw(Operator):
    """Click a visible polygon in the viewport or a UV island in the Image Editor"""
    bl_idname = "material.surface_draw"
    bl_label = "Paint Surface"
    bl_options = {'UNDO', 'BLOCKING'}

    derive: BoolProperty(options={'SKIP_SAVE'})
    edit: BoolProperty(options={'SKIP_SAVE'})
    path_index: IntProperty(default=-1, options={'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return bool(context.area and context.area.type in {'IMAGE_EDITOR', 'VIEW_3D'} and
                    context.mode in {'OBJECT', 'PAINT_TEXTURE'} and (native_for(context) or stack_for(context)))

    def _finish(self, context):
        if self._handles:
            self._handles.close()
        self._geometry.__exit__(None, None, None)
        context.window.cursor_modal_restore()
        context.workspace.status_text_set(None)
        context.area.tag_redraw()

    def cancel(self, context):
        self._finish(context)

    def invoke(self, context, event):
        try:
            obj = context.object
            native = native_for(context)
            stack = native or surf.target(obj, obj.active_material)
            self._native_uid = native_canvas_key(obj, native) if native else None
            self._tool = settings(context).native_tool if native else settings(context).tool
            saved = []
            self._source_uid = ""
            if self.derive:
                if not native or self.path_index >= 0:
                    raise ValueError("Select a material mark")
                self._tool, saved, values = mark_data(native)
                self._source_uid = values.pop('source_uid', "")
                settings(context).native_tool = self._tool
                for field, value in values.items():
                    setattr(settings(context), field, value)
            elif self.path_index >= 0:
                if not native:
                    raise ValueError("Select the native path canvas")
                self._tool, saved, values = path_data(native, self.path_index)
                settings(context).native_tool = self._tool
                for field in NATIVE_FIELDS[self._tool]:
                    setattr(settings(context), field, values[field])
            self._handles = None
            if self._tool in source.IMAGE_TOOLS and not settings(context).image:
                raise ValueError("Choose an image first")
            self._image_uid = settings(context).image.session_uid if native and self._tool in source.IMAGE_TOOLS else None
            self._edit = stack.active.uid if self.edit and not native else ""
            if self._tool == 'FILL' and not native:
                surf.region_image(stack)
            self._region = next(r for r in context.area.regions if r.type == 'WINDOW')
            self._geometry = surf.geometry(obj, context.evaluated_depsgraph_get())
            self._mesh = self._geometry.__enter__()
            try:
                self._surface = surf.Surface(obj, self._mesh, self._tool == 'FILL' and settings(context).sets)
                if self._tool != 'FILL':
                    from . import material_surface_edit
                    points = source.description(stack.active)['handles'] if self._edit else saved
                    if self._tool == 'PROJECTION':
                        self._handles = material_surface_edit.Projector(context, self._region, points)
                    else:
                        material_surface_edit.restore(self._surface, points)
                        self._handles = material_surface_edit.Handles(
                            context, self._surface, self._region, points, self._tool)
            except Exception:
                self._geometry.__exit__(None, None, None)
                raise
        except ValueError as error:
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}
        context.window.cursor_modal_set('CROSSHAIR')
        context.workspace.status_text_set(
            "Click or drag a point   •   Shift drag tangent   •   Backspace remove   •   Enter apply   •   Esc cancel"
            if self._handles else "Left click to fill   •   Ctrl click to erase   •   Esc to cancel")
        if self._tool == 'PROJECTION':
            context.workspace.status_text_set("Drag image   •   Enter project   •   Esc cancel and restore view")
        if self._tool == 'TRAILS':
            context.workspace.status_text_set("Click to place emitters   •   Drag to adjust   •   Enter apply   •   Esc cancel")
        if self._tool == 'STAMP':
            context.workspace.status_text_set("Click to place stamps   •   Drag to adjust   •   Enter apply   •   Esc cancel")
        if self._tool == 'CLONE':
            context.workspace.status_text_set(
                "Pick source   •   Click or drag destination   •   Enter clone   •   Esc cancel")
        if self._tool == 'DECAL':
            context.workspace.status_text_set(
                "Pick center   •   Optional second point sets right edge   •   Enter apply   •   Esc cancel")
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def modal(self, context, event):
        if event.type in {'RIGHTMOUSE', 'ESC'}:
            self._finish(context)
            return {'CANCELLED'}
        if event.type in {'MIDDLEMOUSE', 'WHEELUPMOUSE', 'WHEELDOWNMOUSE'}:
            if self._tool == 'PROJECTION' and settings(context).lock_view:
                return {'RUNNING_MODAL'}
            return {'PASS_THROUGH'}
        if self._handles:
            apply = event.type in {'RET', 'NUMPAD_ENTER'} and event.value == 'PRESS'
            try:
                if not apply:
                    self._handles.motion(context, event)
                    if self._tool == 'STAMP' and event.is_tablet:
                        context.workspace.status_text_set(
                            f"Pen pressure {event.pressure:.0%}   •   Release to place   •   Enter apply   •   Esc cancel")
                    context.area.tag_redraw()
                    return {'RUNNING_MODAL'}
                if self._native_uid:
                    native = native_for(context)
                    if not native or self._native_uid != native_canvas_key(context.object, native):
                        raise ValueError("Restore the selected native paint canvas")
                    if self._image_uid and (not settings(context).image or
                                            settings(context).image.session_uid != self._image_uid):
                        raise ValueError("Source image changed while placing handles")
                    paint_path(context, self._tool, self._handles.points, self.path_index, self._source_uid)
                    return {'FINISHED'}
                stack = stack_for(context)
                if not stack or self._edit and stack.active.uid != self._edit:
                    raise ValueError("Restore the active layer")
                source.create(context.object, self._surface, self._handles.points, source.settings(settings(context)),
                              self._tool, stack.active if self._edit else None, image=settings(context).image)
                context.view_layer.update()
                paint_stack.select_canvas(context.object.active_material)
            except (RuntimeError, ValueError) as error:
                if not apply:
                    context.workspace.status_text_set(str(error) + "   •   Esc cancel")
                    return {'RUNNING_MODAL'}
                self.report({'WARNING'}, str(error))
                return {'CANCELLED'}
            finally:
                if apply:
                    self._finish(context)
            return {'FINISHED'}
        if event.type == 'LEFTMOUSE' and event.value == 'PRESS':
            try:
                region = self._region
                point = self._surface.pick(context, region, (event.mouse_x-region.x, event.mouse_y-region.y))
                native = native_for(context)
                if self._native_uid and (not native or self._native_uid != native_canvas_key(context.object, native)):
                    raise ValueError("Restore the selected native paint canvas")
                count = paint_region(context, self._mesh, point, event.ctrl)
                if count is not None:
                    self.report({'INFO'}, f"Filled {count:,} texels")
            except (RuntimeError, ValueError) as error:
                self.report({'WARNING'}, str(error))
                return {'CANCELLED'}
            finally:
                self._finish(context)
            return {'FINISHED'}
        return {'RUNNING_MODAL'}


class MATERIAL_OT_surface_settings(Operator):
    """Load this layer's saved settings or render edits using the same handles"""
    bl_idname = "material.surface_settings"
    bl_label = "Edit Surface Layer"
    bl_options = {'UNDO'}

    load: BoolProperty()
    path_index: IntProperty(default=-1, options={'SKIP_SAVE'})

    def execute(self, context):
        stack = stack_for(context)
        opt = settings(context)
        try:
            if self.path_index >= 0:
                native = native_for(context)
                if not native:
                    raise ValueError("Select the native path canvas")
                tool, points, values = path_data(native, self.path_index)
                if self.load:
                    opt.native_tool = tool
                    for field in NATIVE_FIELDS[tool]:
                        setattr(opt, field, values[field])
                else:
                    if opt.native_tool != tool:
                        raise ValueError("Load settings for this path first")
                    from . import material_surface_edit
                    with surf.geometry(context.object, context.evaluated_depsgraph_get()) as mesh:
                        if tool != 'PROJECTION':
                            material_surface_edit.restore(surf.Surface(context.object, mesh), points)
                        paint_path(context, tool, points, self.path_index)
                return {'FINISHED'}
            data = source.description(stack.active if stack else None)
            if self.load:
                opt.tool = data['tool']
                if opt.tool in source.IMAGE_TOOLS:
                    opt.image = stack.active.surface_image
                for key, value in data['options'].items():
                    setattr(opt, key, value)
            else:
                if opt.tool != data['tool']:
                    raise ValueError("Load settings for this layer first")
                with surf.geometry(context.object, context.evaluated_depsgraph_get()) as mesh:
                    source.create(context.object, surf.Surface(context.object, mesh), data['handles'],
                                  source.settings(opt), opt.tool, stack.active, image=opt.image)
                context.view_layer.update()
                paint_stack.select_canvas(context.object.active_material)
        except (RuntimeError, ValueError) as error:
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}


def draw_tools(layout, context):
    opt = settings(context)
    if native_for(context):
        stack = native_for(context)
        entry = stack.entries.get(stack.active_uid)
        history = entry.image.get('_gu_native_dabs') if entry and entry.image else None
        if entry and entry.image:
            if '_gu_native_stamp' in entry.image:
                layout.operator("material.surface_draw", text="Adjust Stamp on New Layer").derive = True
            elif '_gu_native_clone' in entry.image:
                layout.operator("material.surface_draw", text="Resample Clone on New Layer").derive = True
        if hasattr(history, 'get') and isinstance(history.get('count'), int):
            for i in reversed(range(min(2048, history['count']))):
                if f'path_{i}' not in history:
                    continue
                row = layout.row(align=True)
                row.operator("material.surface_draw", text=f"{i+1} · Edit Points").path_index = i
                for load, label in ((True, "Load"), (False, "Apply Settings")):
                    command = row.operator("material.surface_settings", text=label)
                    command.path_index, command.load = i, load
        layout.prop(opt, 'native_tool', text="")
        if opt.native_tool != 'FILL':
            if opt.native_tool in source.IMAGE_TOOLS:
                layout.template_ID(opt, "image", open="image.open")
                layout.label_multiline(text="Editing placement resamples the selected image.")
            for key in NATIVE_FIELDS[opt.native_tool]:
                if key in {'cap', 'taper'} and opt.closed:
                    continue
                if opt.native_tool == 'RIBBON' and key in {'spacing', 'phase'} and not opt.stripe:
                    continue
                layout.prop(opt, key)
            layout.prop(opt, 'strength')
            layout.operator("material.surface_draw", text="Record " + source.LABELS[opt.native_tool])
            return
        layout.prop(opt, 'native_mode')
        if opt.native_mode == 'ID':
            layout.prop(opt, 'role')
        layout.prop(opt, 'action', expand=True)
        layout.prop(opt, 'strength')
        if len(context.object.material_slots) > 1:
            layout.prop(opt, 'sets')
        layout.operator("material.surface_draw", text="Pick Region to Fill", icon='BRUSH_DATA')
        return
    layer = stack_for(context).active
    layout.use_property_decorate = False
    if len(TOOLS) > 1:
        layout.prop(opt, 'tool', text="")
    existing = layer.get('gu_surface_tool')
    if existing:
        row = layout.row(align=True)
        row.label(text=layer.name, icon='CURVE_DATA')
        row.operator("material.surface_settings", text="Load Settings").load = True
    if opt.tool != 'FILL':
        if opt.tool in source.IMAGE_TOOLS:
            layout.template_ID(opt, "image", open="image.open")
        for key in source.FIELDS[opt.tool]:
            if key == 'field':
                layout.label(text="World Field")
                row = layout.row(align=True)
                for i, axis in enumerate("XYZ"):
                    row.prop(opt, key, index=i, text=axis)
                continue
            if key == 'source_layer':
                layout.prop_search(opt, key, stack_for(context), "layers")
                if existing == 'CLONE' and opt.source_layer == layer.get("gu_clone_name"):
                    layout.label(text="Edits reuse packed snapshot", icon='PACKAGE')
                elif not opt.source_layer:
                    layout.label(text="Source · " + layer.name, icon='IMAGE_DATA')
                continue
            if key == 'invert' and not opt.stencil:
                continue
            if key in source.CHANNELS:
                if key == 'use_color':
                    row = layout.grid_flow(columns=2, align=True)
                row.prop(opt, key)
                continue
            if key in {'cap', 'taper'} and opt.closed:
                continue
            if opt.tool == 'RIBBON' and key in {'spacing', 'phase'} and not opt.stripe:
                continue
            layout.prop(opt, key)
        layout.operator("material.surface_draw", text="New " + source.LABELS[opt.tool], icon='ADD')
        if existing == opt.tool:
            row = layout.row(align=True)
            row.operator("material.surface_draw", text="Edit Points").edit = True
            row.operator("material.surface_settings", text="Apply Settings")
            layout.label(text="Edits replace generated coverage", icon='INFO')
        return
    layout.prop(opt, 'mode')
    if opt.mode == 'ID':
        layout.prop(opt, 'role')
    layout.prop(opt, 'action', expand=True)
    layout.prop(opt, 'strength')
    if len(context.object.material_slots) > 1:
        layout.prop(opt, 'sets')
    try:
        surf.target(context.object, context.object.active_material)
        owner, key, _ = surf.region_image(stack_for(context))
        label = owner.name if key == 'frozen' else key.title()
        layout.label(text=f"{layer.name} · {label}", icon='IMAGE_DATA')
    except ValueError as error:
        layout.label(text=str(error), icon='INFO')
        return
    layout.operator("material.surface_draw", text="Pick Region to Fill", icon='BRUSH_DATA')


class _SurfacePanel:
    bl_label = "Surface Tools"
    bl_region_type = 'UI'
    bl_category = "Tool"

    @classmethod
    def poll(cls, context):
        return context.mode in {'OBJECT', 'PAINT_TEXTURE'} and (native_for(context) or stack_for(context)) is not None

    def draw(self, context):
        draw_tools(self.layout, context)


class VIEW3D_PT_material_surface(_SurfacePanel, Panel):
    bl_space_type = 'VIEW_3D'


class IMAGE_PT_material_surface(_SurfacePanel, Panel):
    bl_space_type = 'IMAGE_EDITOR'


classes = (MaterialSurfaceSettings, MATERIAL_OT_surface_draw, MATERIAL_OT_surface_settings,
           VIEW3D_PT_material_surface, IMAGE_PT_material_surface)


def register(enable):
    if enable:
        bpy.types.Scene.material_surface = PointerProperty(type=MaterialSurfaceSettings)
        paint_stack.MaterialPaintLayer.surface_image = PointerProperty(type=bpy.types.Image)
    else:
        del paint_stack.MaterialPaintLayer.surface_image
        del bpy.types.Scene.material_surface
