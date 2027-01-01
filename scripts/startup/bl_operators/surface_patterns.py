# SPDX-License-Identifier: GPL-2.0-or-later
"""Shared Surface Patterns material sampling."""
import bpy
from bpy.props import (CollectionProperty, EnumProperty, FloatProperty, IntProperty,
                       PointerProperty, StringProperty)


FUR = {'FUR', 'STRANDS', 'CLUMPS'}

SCALES = {'FISH', 'REPTILE', 'HEX', 'IRREGULAR'}

def update_brush(pattern, context):
    brush = pattern.id_data
    if not isinstance(brush, bpy.types.Brush) or brush != active_brush(context):
        return
    prop = 'texture' if context.mode == 'SCULPT' else 'mask_texture'
    tex = getattr(brush, prop)
    if not tex or not tex.get("gu_surface_brush"):
        return
    if tex.users > 1:
        tex = tex.copy()
        setattr(brush, prop, tex)
    if pattern.kind != 'IMAGE':
        tex.noise_scale = pattern.size
        for key in ('gu_pores_seed_v1', 'gu_fur_seed_v1', 'gu_seed'):
            if key in tex:
                tex[key] = pattern.seed
        tex.update_tag()
    if pattern.mode != 'SURFACE':
        getattr(brush, prop + '_slot').angle = pattern.angle
    if pattern.mode in {'STROKE', 'SCATTER'}:
        brush.spacing = pattern.spacing
    if pattern.mode == 'SCATTER':
        brush.jitter = pattern.scatter
        brush['gu_scatter_seed'] = pattern.seed
        brush['gu_scatter_size'] = pattern.variation
    brush.update_tag()


KINDS = [('NONE', 'None', ''), ('PORES', 'Skin Pores', 'Seeded surface pores'),
         ('NOISE', 'Perlin Noise', 'Smooth noise'), ('IMAGE', 'Image', 'Grayscale image'),
         ('FUR', 'Short Fur', 'Combable fur tufts'),
         ('FBM', 'Fractal Noise', 'Noise over five frequencies'),
         ('VORONOI', 'Voronoi', 'Cell distance'),
         ('RIDGED', 'Ridged Noise', 'Folded Perlin ridges'),
         ('WHITE', 'White Noise', 'Independent values per cell'),
         ('WRINKLE', 'Wrinkles', 'Wavy skin folds'),
         ('GRAIN', 'Fine Grain', 'Fine skin variation'),
         ('FISH', 'Fish Scales', 'Overlapping scalloped rows'),
         ('REPTILE', 'Reptile Scales', 'Raised rounded plates'),
         ('HEX', 'Hex Scales', 'Staggered hexagonal armor'),
         ('IRREGULAR', 'Irregular Scales', 'Irregular cellular plates'),
         ('STRANDS', 'Fur Strands', 'Fine directional strands'),
         ('CLUMPS', 'Fur Clumps', 'Tufts with three parallel ridges'),
         ('VEINS', 'Veins', 'Meandering branching veins'),
         ('CRACKS', 'Cracks', 'Narrow fractures'),
         ('CELLS', 'Cells', 'Rounded cell membranes'),
         ('BARK', 'Bark', 'Long weathered fissures'),
         ('ROCK', 'Rock', 'Layered mineral ridges'),
         ('WOOD', 'Wood Grain', 'Warped growth rings')]


UV_KINDS = [
    ('STRIPES', "Stripes", "Smooth bands across U"),
    ('CHECKER', "Checker", "Alternating squares"),
    ('DOTS', "Dots", "Repeating spots"),
    ('WEAVE', "Weave", "Interleaved soft bands"),
]


MAPPINGS = [('OBJECT', 'Object', 'Model coordinates'), ('TRIPLANAR', 'Triplanar', 'Blend three projections'),
            ('UV', 'UV', 'Use a named UV map')]


class SurfacePattern(bpy.types.PropertyGroup):
    mapping: EnumProperty(items=MAPPINGS)
    uv_map: StringProperty(name="UV Map")
    version: IntProperty(default=1)
    kind: EnumProperty(items=KINDS, default='NONE')
    seed: IntProperty(name="Seed", min=0, max=16777215, default=7, update=update_brush)
    size: FloatProperty(name="Size", min=.0001, soft_max=2, default=.12, precision=4, update=update_brush)
    image: PointerProperty(type=bpy.types.Image)
    angle: FloatProperty(name="Rotation", subtype='ANGLE', min=0, max=6.283185, update=update_brush)
    spacing: IntProperty(name="Spacing", default=50, min=1, max=1000, subtype='PERCENTAGE', update=update_brush)
    scatter: FloatProperty(name="Scatter", min=0, max=2, default=.35, update=update_brush)
    variation: FloatProperty(name="Size Variation", min=0, max=.95, default=.4, update=update_brush)
    mode: EnumProperty(name="Application", items=[
        ('SURFACE', 'Surface', 'Keep placement fixed to the model'),
        ('STENCIL', 'Stencil', 'Project a movable pattern from the viewport'),
        ('SCATTER', 'Scatter', 'Vary position, angle and size with a fixed seed'),
        ('STAMP', 'Stamp', 'Drag to set the size and angle of a single impression'),
        ('STROKE', 'Stroke', 'Repeat along the stroke direction'),
    ])
    local_scale: FloatProperty(name="Scale", default=.65, min=.25, max=1.25)
    local_density: FloatProperty(name="Density Change", default=-.45, min=-1, max=.35)
    radius: FloatProperty(name="Radius", min=.0001, default=.15, subtype='DISTANCE')
    depth: FloatProperty(name="Relief", default=-.01, soft_min=-.1, soft_max=.1, precision=4)
    previous: PointerProperty(type=bpy.types.Texture)
    previous_mapping: StringProperty()

    def assign(self, source):
        for key in ('version', 'kind', 'size', 'seed', 'mode', 'scatter', 'variation', 'angle', 'spacing', 'image', 'mapping', 'uv_map'):
            setattr(self, key, getattr(source, key))

    def missing(self):
        if self.kind != 'IMAGE':
            return False
        image = self.image
        if not image:
            return True
        if image.source != 'FILE' or image.packed_file:
            return False
        from os.path import isfile
        return not isfile(bpy.path.abspath(image.filepath, library=image.library))


def make_texture(pattern):
    image = pattern.kind == 'IMAGE'
    tex = bpy.data.textures.new("Surface " + pattern.kind.title(), 'IMAGE' if image else 'CLOUDS')
    if image:
        tex.image = pattern.image
        tex.extension = 'REPEAT'
    else:
        tex.noise_scale = pattern.size
        if pattern.kind == 'PORES':
            tex['gu_pores_seed_v1'] = pattern.seed
        elif pattern.kind in FUR:
            tex['gu_fur_seed_v1'] = pattern.seed
            tex['gu_fur_profile'] = next(i for i, k in enumerate(KINDS) if k[0] == pattern.kind)
        else:
            tex['gu_pattern_v1'] = next(i for i, entry in enumerate(KINDS) if entry[0] == pattern.kind)
            tex['gu_seed'] = pattern.seed
    return tex


_previews = None


STAMPS = {'PLATES_IMG': ('Plate Stamp', 'FISH'), 'TUFT_IMG': ('Tuft Stamp', 'FUR'),
          'SKIN_IMG': ('Skin Stamp', 'WRINKLE')}


def sample_pixels(pattern, resolution, stamp):
    tex = make_texture(pattern)
    extent = .6 if pattern.kind in FUR else 1
    try:
        values = []
        for y in range(resolution):
            for x in range(resolution):
                u, v = (x + .5) / resolution, (y + .5) / resolution
                value = tex.evaluate((u * extent, v * extent, 0))[3]
                if stamp:
                    radius_sq = (2*u - 1)**2 + (2*v - 1)**2
                    value *= min(1, max(0, 2 * (1 - radius_sq)))
                values.extend((value, value, value, 1))
        return values
    finally:
        bpy.data.textures.remove(tex)


def stamp_pattern(key):
    from types import SimpleNamespace
    return SimpleNamespace(kind=STAMPS[key][1], seed=7, size=.17)


def thumbnail(pattern, stamp=None):
    global _previews
    import bpy.utils.previews
    if _previews is None:
        _previews = bpy.utils.previews.new()
    key = stamp or pattern.kind
    if key not in _previews:
        preview = _previews.new(key)
        preview.image_size = (48, 48)
        preview.image_pixels_float = sample_pixels(pattern, 48, stamp)
    return _previews[key].icon_id


UV_KEYS = {key for key, _, _ in UV_KINDS}
CHANNEL_LABELS = {key: label for key, label, _ in KINDS + UV_KINDS}


def catalog_icon(kind):
    from types import SimpleNamespace
    if kind in STAMPS:
        return thumbnail(stamp_pattern(kind), kind)
    return thumbnail(SimpleNamespace(kind=kind, seed=7, size=.12, pattern=kind, scale=4, strength=1))


def active_brush(context):
    if context.mode == 'SCULPT':
        return context.tool_settings.sculpt.brush
    if context.mode == 'PAINT_TEXTURE':
        return context.tool_settings.image_paint.brush


class PAINT_OT_surface_pattern(bpy.types.Operator):
    bl_idname = "paint.surface_pattern"
    bl_label = "Surface Patterns"
    bl_options = {'UNDO'}

    action: EnumProperty(items=[('APPLY', 'Use on Brush', ''), ('CLEAR', 'Clear Pattern', '')])

    @classmethod
    def poll(cls, context):
        return active_brush(context) is not None

    def execute(self, context):
        brush = active_brush(context)
        source = context.scene.surface_pattern
        if self.action == 'APPLY' and (source.kind == 'NONE' or source.missing()):
            self.report({'WARNING'}, "Choose an available pattern or relink the image")
            return {'CANCELLED'}
        if brush.library and self.action == 'APPLY':
            paint = context.tool_settings.sculpt if context.mode == 'SCULPT' else context.tool_settings.image_paint
            ref = paint.brush_asset_reference
            local = brush.copy()
            local.name = brush.name + " · Pattern"
            local.asset_mark()
            local["gu_pattern_origin"] = {key: getattr(ref, key) for key in (
                'asset_library_type', 'asset_library_identifier', 'relative_asset_identifier')}
            if bpy.ops.brush.asset_activate(asset_library_type='LOCAL',
                                            relative_asset_identifier="Brush/" + local.name) != {'FINISHED'}:
                bpy.data.brushes.remove(local)
                return {'CANCELLED'}
            brush = local
        settings = brush.surface_pattern
        sculpt = context.mode == 'SCULPT'
        prop = 'texture' if sculpt else 'mask_texture'
        slot = getattr(brush, prop + '_slot')
        current = getattr(brush, prop)
        for key in ('gu_scatter_seed', 'gu_scatter_size'):
            if key in brush:
                del brush[key]
        if self.action == 'CLEAR':
            if settings.kind == 'NONE':
                return {'CANCELLED'}
            setattr(brush, prop, settings.previous)
            slot.map_mode = settings.previous_mapping
            for key, value in settings.get('saved_slot', {}).items():
                setattr(slot, key, value)
            for key, value in settings.get('saved_stroke', {}).items():
                setattr(brush, key, value)
            settings.previous = None
            settings.kind = 'NONE'
            settings.image = None
            if "gu_pattern_origin" in brush:
                bpy.ops.brush.asset_activate(**brush["gu_pattern_origin"].to_dict())
                if active_brush(context) != brush and brush.users == 1 and brush.use_fake_user:
                    brush.asset_clear()
                    brush.use_fake_user = False
        else:
            if settings.kind == 'NONE':
                settings.previous = current
                settings.previous_mapping = slot.map_mode
                settings['saved_slot'] = {key: getattr(slot, key) for key in ('angle', 'use_rake', 'use_random', 'random_angle')}
                settings['saved_stroke'] = {key: getattr(brush, key) for key in ('stroke_method', 'spacing', 'jitter', 'jitter_unit')}
            # The callbacks must not edit the texture being replaced.
            if current and current.get('gu_surface_brush'):
                setattr(brush, prop, None)
            settings.assign(source)
            tex = make_texture(settings)
            tex['gu_surface_brush'] = True
            setattr(brush, prop, tex)
            slot.map_mode = {'SURFACE': '3D', 'STENCIL': 'STENCIL'}.get(source.mode, 'VIEW_PLANE')
            slot.use_rake = source.mode == 'STROKE'
            slot.use_random = source.mode == 'SCATTER'
            if slot.use_random:
                brush['gu_scatter_seed'] = source.seed
                brush['gu_scatter_size'] = source.variation
                brush.jitter_unit = 'BRUSH'
                brush.jitter = source.scatter
                slot.random_angle = 6.283185
            else:
                brush.jitter_unit = settings['saved_stroke']['jitter_unit']
                brush.jitter = settings['saved_stroke']['jitter']
            slot.angle = source.angle
            brush.stroke_method = {'STAMP': 'ANCHORED', 'STROKE': 'SPACE', 'SCATTER': 'SPACE'}.get(
                source.mode, settings['saved_stroke']['stroke_method'])
            brush.spacing = source.spacing if source.mode in {'STROKE', 'SCATTER'} else settings['saved_stroke']['spacing']
        if current and current.get('gu_surface_brush') and not current.users:
            bpy.data.textures.remove(current)
        return {'FINISHED'}


FAMILIES = {
    'Noise': {'NOISE', 'FBM', 'WHITE', 'RIDGED', 'VORONOI'},
    'Skin': {'PORES', 'WRINKLE', 'GRAIN'},
    'Scales': SCALES,
    'Fur': FUR,
    'Organic': {'VEINS', 'CRACKS', 'CELLS'},
    'Natural': {'WOOD', 'BARK', 'ROCK'},
    'Images': {'IMAGE'},
}


class PAINT_OT_pattern_browser(bpy.types.Operator):
    bl_idname = "paint.pattern_browser"
    bl_label = "Surface Patterns"
    bl_options = {'INTERNAL'}

    family: EnumProperty(name="Category", items=[('ALL', 'All', '')] +
                         [(name, name, '') for name in FAMILIES])
    search: StringProperty(name="Search", options={'TEXTEDIT_UPDATE'})

    def invoke(self, context, event):
        entries = KINDS
        self.icons = {kind: catalog_icon(kind) for kind, _, _ in entries if kind not in {'NONE', 'IMAGE'}}
        self.icons.update({key: catalog_icon(key) for key in STAMPS})
        return context.window_manager.invoke_popup(self, width=520)

    def draw(self, context):
        self.layout.label(text="Surface Patterns", icon='TEXTURE')
        self.layout.prop(self, "search", icon='VIEWZOOM')
        self.layout.prop(self, "family")
        grid = self.layout.grid_flow(row_major=True, columns=5, even_columns=True, even_rows=True)

        def entry(kind, label):
            if self.search.casefold() not in label.casefold():
                return
            col = grid.column()
            if kind in self.icons:
                col.template_icon(icon_value=self.icons[kind], scale=4.5)
            else:
                col.label(text="Import", icon='IMAGE_DATA')
            choose = col.operator('paint.pattern_choose', text=label)
            choose.selection = kind
        for family, kinds in FAMILIES.items():
            if self.family in {'ALL', family}:
                for key, label, _ in KINDS:
                    if key in kinds:
                        entry(key, label)
        if self.family in {'ALL', 'Images'}:
            for key, (label, _) in STAMPS.items():
                entry(key, label)

    def execute(self, context):
        return {'FINISHED'}


class PAINT_OT_pattern_choose(bpy.types.Operator):
    bl_idname = "paint.pattern_choose"
    bl_label = "Choose Surface Pattern"
    bl_options = {'UNDO'}

    selection: EnumProperty(items=KINDS + [(k, v[0], "Packed grayscale stamp") for k, v in STAMPS.items()] + UV_KINDS)

    def execute(self, context):
        target = context.scene.surface_pattern
        if self.selection in UV_KEYS:
            return {'CANCELLED'}
        if self.selection in STAMPS:
            key = self.selection
            image = next((im for im in bpy.data.images if im.get('gu_stamp_v1') == key and
                          not im.is_dirty and im.packed_file), None)
            if not image:
                pixels = sample_pixels(stamp_pattern(key), 256, True)
                image = bpy.data.images.new(STAMPS[key][0], 256, 256, alpha=False)
                image.colorspace_settings.name = 'Non-Color'
                image.pixels.foreach_set(pixels)
                image.update()
                image.pack()
                image['gu_stamp_v1'] = key
            target.image = image
        kind = 'IMAGE' if self.selection in STAMPS else self.selection
        context.scene.surface_pattern.kind = kind
        context.scene.surface_pattern.mode = ('STAMP' if kind == 'IMAGE' else
                                              'STROKE' if kind in FUR else 'SURFACE')
        context.scene.surface_pattern.mapping = 'TRIPLANAR' if kind in SCALES | {'IMAGE', 'BARK', 'WOOD'} else 'OBJECT'
        # Sculpting can also add a layer. Here the brush is the only place for it.
        if context.mode == 'PAINT_TEXTURE' and active_brush(context) and not target.missing():
            bpy.ops.paint.surface_pattern(action='APPLY')
        return {'FINISHED'}


def control_dab(point, xy=(0, 0)):
    return dict(name="Surface", location=point, mouse=xy, mouse_event=xy, is_start=False,
                pressure=1, size=1, time=0, x_tilt=0, y_tilt=0)


class PAINT_OT_pattern_control(bpy.types.Operator):
    """Drag on the surface to hide detail. Hold Ctrl to restore it. Esc cancels"""
    bl_idname = "paint.pattern_control"
    bl_label = "Mask Brush"
    bl_options = {'BLOCKING'}
    control: EnumProperty(items=[('MASK', 'Mask', ''), ('FLOW', 'Flow', ''),
                                 ('SCALE', 'Scale', ''), ('DENSITY', 'Density', '')])

    def invoke(self, context, event):
        self.area = context.area if context.mode == 'SCULPT' and context.area.type == 'VIEW_3D' else None
        if not self.area:
            self.report({'WARNING'}, "Start this brush in the 3D View")
            return {'CANCELLED'}
        self.region = next(r for r in self.area.regions if r.type == 'WINDOW')
        self.obj = context.object
        self.dabs = []
        self.drag = False
        context.window.cursor_modal_set('PAINT_BRUSH')
        self.area.header_text_set("Drag to paint a local control  •  Ctrl to restore  •  Esc to cancel")
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def cancel(self, context):
        context.window.cursor_modal_restore()
        self.area.header_text_set(None)

    def modal(self, context, event):
        from bpy_extras.view3d_utils import region_2d_to_origin_3d, region_2d_to_vector_3d
        if event.type in {'ESC', 'RIGHTMOUSE'} or context.object != self.obj:
            self.cancel(context)
            return {'CANCELLED'}
        region = self.region
        pattern = context.scene.surface_pattern
        if event.type == 'LEFTMOUSE' and event.value == 'PRESS':
            self.drag = True
            self.weight = 0 if event.ctrl else {
                'SCALE': pattern.local_scale - 1, 'DENSITY': pattern.local_density}.get(self.control, 1)
        if not self.drag:
            return {'RUNNING_MODAL'}
        if event.type == 'LEFTMOUSE' and event.value == 'RELEASE':
            self.cancel(context)
            if not self.dabs:
                return {'CANCELLED'}
            args = dict(control=self.control, stroke=self.dabs, radius=pattern.radius, weight=self.weight)
            return bpy.ops.sculpt.layer_edit('EXEC_DEFAULT', True, action='CONTROL', **args)
        if event.type in {'LEFTMOUSE', 'MOUSEMOVE'}:
            xy = (event.mouse_x - region.x, event.mouse_y - region.y)
            view = self.area.spaces.active.region_3d
            inv = self.obj.matrix_world.inverted_safe()
            origin = inv @ region_2d_to_origin_3d(region, view, xy)
            ray = inv.to_3x3() @ region_2d_to_vector_3d(region, view, xy)
            hit, point, normal, face = self.obj.ray_cast(origin, ray)
            if hit:
                self.dabs.append(control_dab(point, xy))
        return {'RUNNING_MODAL'}


def draw_controls(layout, context, kind):
    layout.prop(context.scene.surface_pattern, "radius", text="Brush Radius")
    row = layout.row(align=True)
    row.operator("paint.pattern_control", icon='BRUSH_DATA').control = 'MASK'
    if kind in SCALES | FUR:
        row.operator("paint.pattern_control", text="Flow Brush").control = 'FLOW'
    if kind in SCALES | FUR | {'PORES'}:
        for control in (('SCALE',) if kind in SCALES else ('SCALE', 'DENSITY')):
            row = layout.row(align=True)
            row.prop(context.scene.surface_pattern, "local_" + control.lower())
            row.operator("paint.pattern_control", text=control.title() + " Brush").control = control


class SCULPT_OT_pattern_settings(bpy.types.Operator):
    bl_idname = "sculpt.pattern_settings"
    bl_label = "Load Layer Settings"

    def execute(self, context):
        stack = context.object.data["_bp_sculpt_layers"]
        item = stack["layer_%d" % stack["active"]]
        source = context.scene.surface_pattern
        source.kind = KINDS[item["pattern"]][0]
        source.mapping = MAPPINGS[item.get("mapping", 0)][0]
        source.angle = item.get("angle", 0)
        source.uv_map = item.get("uv_map", "")
        source.image = item.get("image")
        source.size, source.seed, source.depth = item["size"], item["seed"], item["depth"]
        return {'FINISHED'}


def draw_uv_review(layout, obj, uv_map, sculpt=False):
    stack = obj.data.get("_bp_sculpt_layers", {})
    if uv_map in obj.data.uv_layers and uv_map not in stack.get('uv_risk', '').splitlines():
        return
    box = layout.box()
    box.label(text="UV placement may have shifted", icon='ERROR')
    box.label(text="Triplanar changes pattern placement")
    row = box.row(align=True)
    if sculpt:
        row.operator("sculpt.layer_edit", text="Keep UVs").action = 'KEEP_UV'
        row.operator("sculpt.layer_edit", text="Use Triplanar").action = 'TRIPLANAR'

def draw_live_relief(layout, context):
    if context.object.use_dynamic_topology_sculpting:
        layout.label(text="Disable Dyntopo to add procedural relief", icon='INFO')
        return
    if any(m.type == 'MULTIRES' and m.show_viewport and m.sculpt_levels for m in context.object.modifiers):
        layout.label(text="Procedural relief needs a regular mesh", icon='INFO')
        return
    stack = context.object.data.get("_bp_sculpt_layers")
    item = stack and stack.get("layer_%d" % stack["active"])
    live = item and item.get("pattern")
    if live:
        box = layout.box()
        box.label(text="Live · " + item.get("name", KINDS[live][1]), icon='TEXTURE')
        if item.get('locked'):
            box.label(text="Unlock to edit", icon='LOCKED')
            return True
        box.column(align=True).template_sculpt_pattern()
        if item.get('mapping') == 2 and not item.get('uv_reviewed'):
            draw_uv_review(box, context.object, item.get('uv_map', ''), sculpt=True)
        draw_controls(box, context, KINDS[live][0])
        box.operator("sculpt.layer_edit", text="Bake Pattern").action = 'BAKE_PATTERN'
    return bool(live)


def draw_relief(box, context, source, live):
    if source.kind == 'NONE' or source.missing():
        return
    box.prop(source, 'depth')
    for update in range(2 if live else 1):
        op = box.operator("sculpt.layer_edit", text="Replace Active Pattern" if update else "Add Pattern Layer")
        op.action = 'UPDATE_PATTERN' if update else 'PATTERN'
        op.pattern_type = next(i for i, k in enumerate(KINDS) if k[0] == source.kind)
        op.name = KINDS[op.pattern_type][1]
        op.pattern_mapping = next(i for i, m in enumerate(MAPPINGS) if m[0] == source.mapping)
        op.pattern_angle = source.angle
        op.pattern_uv = source.uv_map
        op.pattern_image = source.image.name if source.image else ""
        op.pattern_seed, op.pattern_size, op.height_scale = source.seed, source.size, source.depth


def draw_picker(layout, context, *, layer=False):
    source = context.scene.surface_pattern
    brush = active_brush(context)
    live = False
    if layer and context.mode == 'SCULPT':
        live = draw_live_relief(layout, context)
        if live is None:
            return
    elif brush and brush.surface_pattern.kind != 'NONE':
        live = True
        settings = brush.surface_pattern
        box = layout.box()
        name = next(label for key, label, _ in KINDS if key == settings.kind)
        box.label(text="On Brush · " + name, icon='BRUSH_DATA')
        if settings.kind != 'IMAGE':
            box.prop(settings, 'size')
        if settings.kind != 'IMAGE' or settings.mode == 'SCATTER':
            box.prop(settings, 'seed')
        if settings.mode != 'SURFACE':
            box.prop(settings, 'angle')
        if settings.mode in {'STROKE', 'SCATTER'}:
            box.prop(settings, 'spacing')
        if settings.mode == 'SCATTER':
            box.prop(settings, 'scatter')
            box.prop(settings, 'variation')
        if settings.mode == 'STENCIL':
            prefix = '' if context.mode == 'SCULPT' else 'mask_'
            box.prop(brush, prefix + 'stencil_pos', text="Position")
            box.prop(brush, prefix + 'stencil_dimension', text="Size")
        box.operator('paint.surface_pattern', text="Clear Pattern", icon='X').action = 'CLEAR'
    if live:
        header, panel = layout.panel("surface_new_layer" if layer else "surface_change_brush",
                                     default_closed=True)
        header.label(text="Add or Replace Pattern" if layer and context.mode == 'SCULPT' else
                     "Add Pattern Layer" if layer else "Change Brush Pattern")
        if not panel:
            return
        layout = panel
        if layer and context.mode == 'SCULPT':
            layout.operator("sculpt.pattern_settings", icon='EYEDROPPER')
    box = layout.box()
    box.operator("paint.pattern_browser", icon='TEXTURE')
    if source.kind != 'NONE':
        box.prop(source, 'kind', text="Pattern")
        if source.kind == 'IMAGE':
            box.template_ID_preview(source, 'image', open="image.open", rows=2, cols=4)
            if source.missing():
                box.label(text="Open or relink an image", icon='INFO')
        else:
            box.prop(source, 'size')
            box.prop(source, 'seed')
        if layer:
            if source.kind == 'IMAGE':
                box.prop(source, 'size')
            if source.kind in SCALES | FUR:
                box.prop(source, 'angle')
            box.prop(source, 'mapping', text="Mapping")
            if source.mapping == 'UV':
                box.prop_search(source, 'uv_map', context.object.data, 'uv_layers')
        if not layer:
            box.prop(source, 'mode')
            if source.mode != 'SURFACE':
                box.prop(source, 'angle')
            if source.mode in {'STROKE', 'SCATTER'}:
                box.prop(source, 'spacing')
            if source.mode == 'SCATTER':
                box.prop(source, 'scatter')
                box.prop(source, 'variation')
                if source.kind == 'IMAGE':
                    box.prop(source, 'seed')
            box.operator('paint.surface_pattern', text="Use on Brush").action = 'APPLY'
    if layer and context.mode == 'SCULPT':
        draw_relief(box, context, source, live)


classes = (
    SurfacePattern,
    PAINT_OT_pattern_control,
    SCULPT_OT_pattern_settings,
    PAINT_OT_surface_pattern,
    PAINT_OT_pattern_browser,
    PAINT_OT_pattern_choose,
)



def register():
    bpy.types.Scene.surface_pattern = PointerProperty(type=SurfacePattern)
    bpy.types.Brush.surface_pattern = PointerProperty(type=SurfacePattern)
    bpy.types.Mesh.surface_patterns = CollectionProperty(type=SurfacePattern)


def unregister():
    global _previews
    if _previews is not None:
        from bpy.utils import previews
        previews.remove(_previews)
        _previews = None
    del bpy.types.Mesh.surface_patterns
    del bpy.types.Brush.surface_pattern
    del bpy.types.Scene.surface_pattern
