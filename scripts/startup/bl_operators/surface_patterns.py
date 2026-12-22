# SPDX-License-Identifier: GPL-2.0-or-later
"""Shared Surface Patterns material sampling."""
import bpy


def connect(tree, socket, value):
    if isinstance(value, bpy.types.NodeSocket):
        tree.links.new(value, socket)
    else:
        socket.default_value = value


def operation(tree, kind, op, *args, output=0):
    node = tree.nodes.new("ShaderNode" + kind)
    node.operation = op
    for socket, value in zip(node.inputs, args):
        connect(tree, socket, value)
    return node.outputs[output]


def pore_nodes(tree, position, size, seed):
    """Match bke::surface_pattern::pores, including the 4D cell hash."""
    def vector(op, *args, output=0):
        return operation(tree, 'VectorMath', op, *args, output=output)

    def scalar(op, *args):
        return operation(tree, 'Math', op, *args)

    q = vector('DIVIDE', position, (size,) * 3)
    rotated = tree.nodes.new('ShaderNodeCombineXYZ')
    for axis, row in enumerate(((2, -2, 1), (2, 1, -2), (1, 2, 2))):
        connect(tree, rotated.inputs[axis], vector('DOT_PRODUCT', q, row, output=1))
    p = vector('ADD', vector('DIVIDE', rotated.outputs[0], (3,) * 3), (.5,) * 3)
    cell = vector('FLOOR', p)
    noise = tree.nodes.new('ShaderNodeTexWhiteNoise')
    noise.noise_dimensions = '4D'
    connect(tree, noise.inputs['Vector'], cell)
    noise.inputs['W'].default_value = seed
    center = vector('ADD', vector('MULTIPLY', noise.outputs['Color'], (.5,) * 3), (.25,) * 3)
    d = vector('SUBTRACT', vector('SUBTRACT', p, cell), center)
    radius = vector('DOT_PRODUCT', d, d, output=1)
    f = scalar('MAXIMUM', 0, scalar('SUBTRACT', 1, scalar('MULTIPLY', 16, radius)))
    return scalar('MULTIPLY', f, f)


from bpy.props import (CollectionProperty, EnumProperty, FloatProperty, IntProperty,
                       PointerProperty, StringProperty)


KINDS = [('NONE', 'None', ''), ('PORES', 'Skin Pores', 'Seeded surface pores'),
         ('NOISE', 'Noise', 'Smooth noise'), ('IMAGE', 'Image', 'Grayscale image')]


class SurfacePattern(bpy.types.PropertyGroup):
    version: IntProperty(default=1)
    kind: EnumProperty(items=KINDS, default='NONE')
    seed: IntProperty(name="Seed", min=0, max=16777215, default=7)
    size: FloatProperty(name="Size", min=.0001, soft_max=2, default=.12, precision=4)
    image: PointerProperty(type=bpy.types.Image)
    mode: EnumProperty(items=[('SURFACE', 'Surface', 'Keep placement fixed to the model')])
    depth: FloatProperty(name="Relief", default=-.01, soft_min=-.1, soft_max=.1, precision=4)
    previous: PointerProperty(type=bpy.types.Texture)
    previous_mapping: StringProperty()

    def assign(self, source):
        for key in ('version', 'kind', 'size', 'seed', 'mode', 'image'):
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
    return tex


_previews = None


def thumbnail(pattern):
    global _previews
    import bpy.utils.previews
    if _previews is None:
        _previews = bpy.utils.previews.new()
    if pattern.kind not in _previews:
        preview = _previews.new(pattern.kind)
        tex = make_texture(pattern)
        try:
            values = []
            for y in range(64):
                for x in range(64):
                    v = tex.evaluate((x / 64, y / 64, .1))[3]
                    values.extend((v, v, v, 1))
            preview.image_size = (64, 64)
            preview.image_pixels_float = values
        finally:
            bpy.data.textures.remove(tex)
    return _previews[pattern.kind].icon_id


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
        if self.action == 'CLEAR':
            if settings.kind == 'NONE':
                return {'CANCELLED'}
            setattr(brush, prop, settings.previous)
            slot.map_mode = settings.previous_mapping
            settings.previous = None
            settings.kind = 'NONE'
            settings.image = None
            if "gu_pattern_origin" in brush:
                bpy.ops.brush.asset_activate(**brush["gu_pattern_origin"].to_dict())
        else:
            if settings.kind == 'NONE':
                settings.previous = current
                settings.previous_mapping = slot.map_mode
            settings.assign(source)
            tex = make_texture(settings)
            tex['gu_surface_brush'] = True
            setattr(brush, prop, tex)
            slot.map_mode = '3D'
        if current and current.get('gu_surface_brush') and not current.users:
            bpy.data.textures.remove(current)
        return {'FINISHED'}


class PAINT_OT_pattern_browser(bpy.types.Operator):
    bl_idname = "paint.pattern_browser"
    bl_label = "Surface Patterns"
    bl_options = {'INTERNAL'}

    search: StringProperty(name="Search", options={'TEXTEDIT_UPDATE'})

    def invoke(self, context, event):
        from types import SimpleNamespace
        self.icons = {kind: thumbnail(SimpleNamespace(kind=kind, seed=7, size=.12))
                      for kind, _, _ in KINDS[1:-1]}
        return context.window_manager.invoke_popup(self, width=350)

    def draw(self, context):
        self.layout.prop(self, "search", icon='VIEWZOOM')
        grid = self.layout.grid_flow(columns=3, even_columns=True)
        for kind, label, _ in KINDS[1:]:
            if self.search.casefold() in label.casefold():
                col = grid.column()
                if kind in self.icons:
                    col.template_icon(icon_value=self.icons[kind], scale=5)
                col.operator('paint.pattern_choose', text=label).selection = kind

    def execute(self, context):
        return {'FINISHED'}


class PAINT_OT_pattern_choose(bpy.types.Operator):
    bl_idname = "paint.pattern_choose"
    bl_label = "Choose Surface Pattern"
    bl_options = {'UNDO'}

    selection: EnumProperty(items=KINDS)

    def execute(self, context):
        context.scene.surface_pattern.kind = self.selection
        return {'FINISHED'}


class SCULPT_OT_pattern_settings(bpy.types.Operator):
    bl_idname = "sculpt.pattern_settings"
    bl_label = "Load Layer Settings"

    def execute(self, context):
        stack = context.object.data["_bp_sculpt_layers"]
        item = stack["layer_%d" % stack["active"]]
        source = context.scene.surface_pattern
        source.kind = KINDS[item["pattern"]][0]
        source.size, source.seed, source.depth = item["size"], item["seed"], item["depth"]
        return {'FINISHED'}


def draw_relief(box, context, source):
    stack = context.object.data.get("_bp_sculpt_layers")
    item = stack and stack.get("layer_%d" % stack["active"])
    live = item and item.get("pattern")
    if live:
        box.operator("sculpt.pattern_settings", icon='EYEDROPPER')
    if source.kind not in {'PORES', 'NOISE'}:
        return
    box.prop(source, 'depth')
    for update in range(2 if live else 1):
        op = box.operator("sculpt.layer_edit", text="Update Pattern" if update else "Add Pattern Layer")
        op.action = 'UPDATE_PATTERN' if update else 'PATTERN'
        op.name = "Skin Pores" if source.kind == 'PORES' else "Noise"
        op.pattern_type = 1 if source.kind == 'PORES' else 2
        op.pattern_seed, op.pattern_size, op.height_scale = source.seed, source.size, source.depth


def draw_picker(layout, context, *, layer=False):
    box = layout.box()
    source = context.scene.surface_pattern
    box.operator("paint.pattern_browser", icon='TEXTURE')
    if source.kind != 'NONE':
        box.prop(source, 'kind', text="Pattern")
        if source.kind == 'IMAGE':
            box.template_ID_preview(source, 'image', open="image.open", rows=2, cols=4)
            if source.missing():
                box.label(text="Open or relink an image", icon='INFO')
        else:
            box.prop(source, 'size')
            if source.kind == 'PORES' or layer:
                box.prop(source, 'seed')
        if not layer:
            box.operator('paint.surface_pattern', text="Use on Brush").action = 'APPLY'
    if layer and context.mode == 'SCULPT':
        draw_relief(box, context, source)
    brush = active_brush(context)
    if not layer and brush and brush.surface_pattern.kind != 'NONE':
        box.operator('paint.surface_pattern', text="Clear Pattern", icon='X').action = 'CLEAR'


classes = (SurfacePattern, SCULPT_OT_pattern_settings, PAINT_OT_surface_pattern, PAINT_OT_pattern_browser, PAINT_OT_pattern_choose)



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
