# SPDX-License-Identifier: GPL-2.0-or-later
"""Limit the brushes of a painted material to a part of its surface."""
import bpy
from bpy.props import EnumProperty, IntProperty

# Map, channel and the values where brushes start to paint and paint fully.
KINDS = {
    'EDGES': ("Edges", 'CURVATURE', 0, .53, .58),
    'CREVICES': ("Crevices", 'CAVITY', 0, .02, .2),
    'EXPOSED': ("Open Areas", 'AO', 0, .7, .95),
    'SHELTERED': ("Sheltered Areas", 'AO', 0, .9, .6),
    'UPWARD': ("Facing Up", 'NORMAL', 2, .65, .85),
    'DOWNWARD': ("Facing Down", 'NORMAL', 2, .35, .15),
    'TOP': ("Upper Part", 'POSITION', 2, .3, .8),
}
NAMES = {'NONE': "Whole Surface", **{key: value[0] for key, value in KINDS.items()}, 'IMAGE': "Image"}
PADDING = 8


def pad(rgba, steps=PADDING):
    """Repeat the border of the UV islands, because strokes also cover the texels around them."""
    import numpy as np
    for _ in range(steps):
        known = rgba[..., 3] > 0
        if known.all() or not known.any():
            break
        total = np.zeros_like(rgba)
        count = np.zeros(known.shape, np.float32)
        for target, source in ((np.s_[1:, :], np.s_[:-1, :]), (np.s_[:-1, :], np.s_[1:, :]),
                               (np.s_[:, 1:], np.s_[:, :-1]), (np.s_[:, :-1], np.s_[:, 1:])):
            total[target] += rgba[source]*known[source][..., None]
            count[target] += known[source]
        border = ~known & (count > 0)
        rgba[border] = total[border]/count[border][:, None]
        rgba[border, 3] = 1
    return rgba


def mesh_map(context, mat, role):
    """Packed map of the evaluated mesh. An unchanged mesh keeps the one in use."""
    from .material_native import map_signature, target
    from .material_workspace import stack_tiles
    from .paint_maps import packed_tiles, rasterize_tiles
    obj, stack = target(context), mat.native_paint
    tiles = stack_tiles(stack)
    from .paint_bake import baked
    entry = baked(stack).get(role)
    if entry and entry.image.size[0] == stack.resolution and len(entry.image.tiles) == len(tiles):
        # Baked maps also know the detail of a sculpted or high-poly mesh.
        return entry.image
    slots = {i for i, slot in enumerate(obj.material_slots) if slot.material == mat}
    context.view_layer.update()
    evaluated = obj.evaluated_get(context.evaluated_depsgraph_get())
    mesh = evaluated.to_mesh()
    try:
        signature = map_signature(mesh, slots, stack.resolution, tiles)
        current = stack.limit_image
        if current and current.get("gu_map_role") == role and current.get("gu_map_signature") == signature:
            return current
        maps = rasterize_tiles(mesh, slots, stack.resolution, role, tiles)
        image = packed_tiles("Brush Limit", {tile: pad(values) for tile, values in maps.items()})
        image["gu_map_role"], image["gu_map_signature"] = role, signature
        return image
    finally:
        evaluated.to_mesh_clear()


def limit(context, mat, kind, image=None, *, keep=False):
    """Set the limit. Keep the chosen range when only the map is made again."""
    stack = mat.native_paint
    previous = stack.limit_image
    settings = stack.limit_start, stack.limit_end, stack.invert_limit
    if kind in KINDS:
        _, role, channel, start, end = KINDS[kind]
        stack.limit_to(kind, image=mesh_map(context, mat, role), channel=channel, start=start, end=end)
    else:
        stack.limit_to(kind, image=image)
    if keep:
        stack.limit_start, stack.limit_end, stack.invert_limit = settings
    if previous and previous != stack.limit_image and not previous.users and "gu_map_role" in previous:
        bpy.data.images.remove(previous)


class MATERIAL_OT_brush_limit(bpy.types.Operator):
    """Choose which part of the surface brushes can change"""
    bl_idname = "material.brush_limit"
    bl_label = "Limit Brush To"
    bl_options = {'UNDO', 'INTERNAL'}

    kind: EnumProperty(items=[(key, name, "") for key, name in NAMES.items()], options={'SKIP_SAVE'})
    image: IntProperty(options={'SKIP_SAVE'})
    update: bpy.props.BoolProperty(options={'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        mat = getattr(context.object, 'active_material', None)
        return bool(mat and mat.is_editable and not mat.override_library and mat.native_paint.version
                    and context.object.type == 'MESH')

    @classmethod
    def description(cls, context, properties):
        if properties.update:
            return "Measure the mesh again after changing its shape or UVs"
        prop = bpy.types.MaterialPaintData.bl_rna.properties["limit_kind"]
        return prop.enum_items[properties.kind].description

    def execute(self, context):
        mat = context.object.active_material
        kind = mat.native_paint.limit_kind if self.update else self.kind
        image = next((i for i in bpy.data.images if i.session_uid == self.image), None) if kind == 'IMAGE' else None
        if context.window:
            context.window.cursor_set('WAIT')
        try:
            limit(context, mat, kind, image, keep=self.update)
        except (ValueError, RuntimeError, MemoryError) as error:
            self.report({'WARNING'}, str(error).removeprefix("Error: ").strip())
            return {'CANCELLED'}
        finally:
            if context.window:
                context.window.cursor_set('DEFAULT')
        return {'FINISHED'}


class MATERIAL_OT_brush_stencil(bpy.types.Operator):
    """Add an empty stencil. The Mask brush draws on it, and other brushes do not paint there"""
    bl_idname = "material.brush_stencil"
    bl_label = "Create Stencil"
    bl_options = {'UNDO', 'INTERNAL'}

    @classmethod
    def poll(cls, context):
        return MATERIAL_OT_brush_limit.poll(context)

    def execute(self, context):
        size = context.object.active_material.native_paint.resolution
        image = bpy.data.images.new("Brush Stencil", size, size, alpha=False, is_data=True)
        image.pack()
        paint = context.tool_settings.image_paint
        paint.stencil_image, paint.use_stencil_layer, paint.invert_stencil = image, True, False
        return {'FINISHED'}


class MATERIAL_MT_brush_limit(bpy.types.Menu):
    """Part of the surface that brushes can change"""
    bl_idname = "MATERIAL_MT_brush_limit"
    bl_label = "Limit Brush To"

    def draw(self, context):
        layout = self.layout
        layout.operator("material.brush_limit", text=NAMES['NONE']).kind = 'NONE'
        layout.separator()
        for key, (name, *_) in KINDS.items():
            layout.operator("material.brush_limit", text=name).kind = key
        from .paint_images import choices
        images = choices(context.object.active_material.native_paint)
        images += [image for image in bpy.data.images if "missed" in image and image not in images]
        if images:
            layout.separator()
            layout.label(text="Bright Parts Of")
        for image in images[:20]:
            op = layout.operator("material.brush_limit", text=image.name, translate=False, icon='IMAGE_DATA')
            op.kind, op.image = 'IMAGE', image.session_uid


def draw_brush_help(layout, context, stack):
    """What the Mask and Clone brushes need before their first stroke, and a stencil that is on."""
    paint = context.tool_settings.image_paint
    kind = paint.brush.image_brush_type if paint.brush else ''
    if kind == 'CLONE' and not paint.use_clone_layer:
        layout.label(text="Ctrl-click the source, then draw", icon='INFO')
    if kind != 'MASK' and not (paint.use_stencil_layer and paint.stencil_image):
        return
    if not paint.stencil_image:
        layout.label(text="Protects areas from other brushes", icon='INFO')
        layout.operator("material.brush_stencil", icon='ADD')
        return
    row = layout.row(align=True)
    row.prop(paint, "use_stencil_layer", text="Use Stencil")
    row.prop(paint, "invert_stencil", text="", icon='ARROW_LEFTRIGHT')
    if kind == 'MASK':
        layout.label(text="Draw to protect, Ctrl-drag to release", icon='INFO')
    if stack.entries and any(e.image and e.image.source == 'TILED' for e in stack.entries):
        layout.label(text="Only covers the first UV tile", icon='ERROR')


def draw_limit(layout, stack):
    """One menu, and the range only while a limit is on."""
    limited = stack.limit_kind != 'NONE' and stack.limit_image
    split = layout.split(factor=.4)
    split.label(text="Limit Brush To")
    row = split.row(align=True)
    row.menu("MATERIAL_MT_brush_limit", text=NAMES[stack.limit_kind] if limited else NAMES['NONE'])
    if not limited:
        return
    row.prop(stack, "show_limit", text="", icon='HIDE_OFF' if stack.show_limit else 'HIDE_ON')
    if stack.limit_kind != 'IMAGE':
        row.operator("material.brush_limit", text="", icon='FILE_REFRESH').update = True
    row = layout.row(align=True)
    row.prop(stack, "limit_start", slider=True)
    row.prop(stack, "limit_end", slider=True)
    row.prop(stack, "invert_limit", text="", icon='ARROW_LEFTRIGHT')


classes = (MATERIAL_OT_brush_limit, MATERIAL_OT_brush_stencil, MATERIAL_MT_brush_limit)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
