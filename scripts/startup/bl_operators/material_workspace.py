# SPDX-License-Identifier: GPL-2.0-or-later
"""Start painting in the current workspace and keep the brush target in sync."""
import bpy


def area_of(screen, kind):
    return max((a for a in screen.areas if a.type == kind), key=lambda a: a.width*a.height, default=None)


def show_paint(context):
    """Show materials in the current 3D view. Leave editors, areas and overlays alone."""
    screen = context.screen
    if not screen:
        return
    area = context.area if context.area and context.area.type == 'VIEW_3D' else area_of(screen, 'VIEW_3D')
    if area and area.spaces.active.shading.type in {'WIREFRAME', 'SOLID'}:
        area.spaces.active.shading.type = 'MATERIAL'


def standard_shader(mat):
    tree = mat.node_tree
    if not tree or len(tree.nodes) != 2 or len(tree.links) != 1:
        return False
    link = tree.links[0]
    return (link.from_node.type == 'BSDF_PRINCIPLED' and link.to_node.type == 'OUTPUT_MATERIAL'
            and link.to_socket.name == "Surface")


class MATERIAL_OT_new_paint_material(bpy.types.Operator):
    """Assign a new local material to the empty active slot"""
    bl_idname = "material.new_paint_material"
    bl_label = "New Paint Material"
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        obj = context.object
        return bool(obj and obj.type == 'MESH' and obj.is_editable and obj.data.is_editable
                    and not obj.active_material)

    def execute(self, context):
        obj = context.object
        mat = bpy.data.materials.new("Paint Material")
        if obj.material_slots:
            obj.active_material = mat
        else:
            obj.data.materials.append(mat)
        return {'FINISHED'}


class MATERIAL_OT_paint_unwrap(bpy.types.Operator):
    """Create UVs for the active mesh without changing other selected meshes"""
    bl_idname = "material.paint_unwrap"
    bl_label = "Create Paint UVs"
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        obj = context.object
        return (obj and obj.type == 'MESH' and obj.data.is_editable
                and not obj.data.uv_layers.active and len(obj.data.polygons) > 0)

    def execute(self, context):
        obj = context.object
        others = [o for o in context.selected_objects if o != obj]
        for other in others:
            other.select_set(False)
        if obj.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        try:
            bpy.ops.object.mode_set(mode='EDIT')
            bpy.ops.mesh.select_all(action='SELECT')
            bpy.ops.uv.smart_project(island_margin=.02)
        finally:
            bpy.ops.object.mode_set(mode='OBJECT')
            for other in others:
                other.select_set(True)
        return {'FINISHED'}


def stack_tiles(stack):
    """UDIM numbers of the canvases, 1001 without tiles."""
    return sorted({tile.number for item in stack.entries if item.image and item.image.source == 'TILED'
                   for tile in item.image.tiles}) or [1001]


def uv_tiles(obj, mat):
    """UDIM tiles that the faces of a material use, or 1001 when its UVs repeat across tiles."""
    import numpy as np
    mesh = obj.data
    slots = [i for i, slot in enumerate(obj.material_slots) if slot.material == mat]
    layer = mesh.uv_layers.active
    if not layer or not mesh.polygons:
        return [1001]
    starts = np.empty(len(mesh.polygons), np.int32)
    materials = np.empty(len(mesh.polygons), np.int32)
    mesh.polygons.foreach_get('loop_start', starts)
    mesh.polygons.foreach_get('material_index', materials)
    uv = np.empty(len(layer.uv)*2, np.float32)
    layer.uv.foreach_get('vector', uv)
    uv = uv.reshape(-1, 2)
    used = np.isin(np.clip(materials, 0, max(0, len(obj.material_slots)-1)), slots)
    # A corner on the border of a tile belongs to the tile of its face.
    low = np.floor(np.minimum.reduceat(uv, starts)[used] + 1e-4).astype(int)
    high = np.ceil(np.maximum.reduceat(uv, starts)[used] - 1e-4).astype(int) - 1
    high = np.maximum(high, low)
    if not len(low) or (low != high).any() or (low < 0).any() or (low[:, 0] > 9).any() or (low[:, 1] > 99).any():
        return [1001]
    return np.unique(1001 + low[:, 0] + 10*low[:, 1]).tolist()


def publish_live(operator, mat):
    """Connect new output images after the tiles or channels changed."""
    if mat.get("_gu_native_live_v1"):
        try:
            bpy.ops.paint.native_publish(live=True)
        except RuntimeError as error:
            operator.report({'WARNING'}, f"Use Reconnect Live Preview. {error}")


class MATERIAL_OT_native_tiles(bpy.types.Operator):
    """Add empty UV tiles to every canvas of this material. Existing paint stays as it is"""
    bl_idname = "material.native_tiles"
    bl_label = "Add UV Tiles"
    bl_options = {'UNDO'}
    tiles: bpy.props.StringProperty(name="Tiles", description="UDIM numbers to add, such as 1002, 1011")

    @classmethod
    def poll(cls, context):
        mat = getattr(context.object, 'active_material', None)
        return bool(mat and mat.is_editable and mat.native_paint.version and context.object.type == 'MESH')

    def invoke(self, context, event):
        mat = context.object.active_material
        existing = stack_tiles(mat.native_paint)
        missing = [t for t in uv_tiles(context.object, mat) if t not in existing]
        self.tiles = ", ".join(map(str, missing or [max(existing)+1]))
        return context.window_manager.invoke_props_dialog(self, confirm_text="Add Tiles")

    def draw(self, context):
        existing = stack_tiles(context.object.active_material.native_paint)
        self.layout.label(text="Now: " + ", ".join(map(str, existing)))
        self.layout.prop(self, "tiles")

    def execute(self, context):
        from .material_native import refresh_maps
        mat = context.object.active_material
        try:
            bpy.ops.paint.native_tiles('EXEC_DEFAULT', False, tiles=self.tiles)
        except RuntimeError as error:
            self.report({'WARNING'}, str(error).removeprefix("Error: ").strip())
            return {'CANCELLED'}
        by_hand = refresh_maps(context, mat)
        if by_hand:
            self.report({'WARNING'}, "Bind these mesh maps again to cover the new tiles: " + ", ".join(by_hand))
        from .paint_images import bindings
        for uid, mapping in list(bindings(mat.native_paint)):
            try:
                bpy.ops.paint.native_layer('EXEC_DEFAULT', False, action='BIND_SURFACE', uid=uid, mapping=mapping)
            except RuntimeError as error:
                self.report({'WARNING'}, str(error).removeprefix("Error: ").strip())
        publish_live(self, mat)
        sync()
        return {'FINISHED'}


class MATERIAL_OT_native_start(bpy.types.Operator):
    """Create the first paint layer and start brushing in the current workspace"""
    bl_idname = "material.native_start"
    bl_label = "Start Painting"
    bl_options = {'UNDO'}
    resolution: bpy.props.IntProperty(default=2048, min=32, max=8192)
    tiles: bpy.props.StringProperty(description="UDIM numbers such as 1001, 1003. Empty to use the tiles of the UVs")

    @classmethod
    def poll(cls, context):
        obj = context.object
        return (obj and obj.type == 'MESH' and obj.is_editable
                and obj.data.uv_layers.active and obj.active_material and obj.active_material.is_editable
                and not obj.active_material.override_library and not obj.active_material.native_paint.version)

    def execute(self, context):
        if context.object.mode not in {'OBJECT', 'TEXTURE_PAINT'}:
            # For instance right after sculpting. Edit mode also holds back its UVs.
            bpy.ops.object.mode_set(mode='OBJECT')
        mat = context.object.active_material
        tiles = self.tiles.strip() or " ".join(map(str, uv_tiles(context.object, mat)))
        try:
            bpy.ops.paint.native_layer(action='START', name="Paint", resolution=self.resolution, tiles=tiles)
        except RuntimeError as error:
            self.report({'WARNING'}, str(error).removeprefix("Error: ").strip())
            return {'CANCELLED'}
        numbers = stack_tiles(mat.native_paint)
        if len(numbers) > 1:
            self.report({'INFO'}, "Started with UV tiles " + ", ".join(map(str, numbers)))
        context.tool_settings.image_paint.mode = 'MATERIAL'
        if standard_shader(mat):
            try:
                bpy.ops.paint.native_publish(live=True)
            except RuntimeError as error:
                self.report({'WARNING'}, str(error))
        else:
            self.report({'INFO'}, "Custom shader unchanged. Use Show on Model to connect the paint")
        if context.object.mode == 'OBJECT' and bpy.ops.paint.texture_paint_toggle.poll():
            bpy.ops.paint.texture_paint_toggle()
        mat.native_paint.select(mat.native_paint.active_uid)
        show_paint(context)
        sync()
        return {'FINISHED'}


class MATERIAL_OT_native_canvas(bpy.types.Operator):
    """Add a channel canvas and refresh an existing live shader connection"""
    bl_idname = "material.native_canvas"
    bl_label = "Add Paint Canvas"
    bl_options = {'UNDO'}
    uid: bpy.props.StringProperty(options={'SKIP_SAVE'})
    channel: bpy.props.StringProperty(options={'SKIP_SAVE'})

    def execute(self, context):
        mat = context.object.active_material
        status = bpy.ops.paint.native_layer(action='CANVAS', uid=self.uid, channel=self.channel,
                                            name=self.channel.title())
        if status == {'FINISHED'} and self.channel == 'height' and mat.get("_gu_native_live_v1"):
            try:
                bpy.ops.paint.native_publish(live=True)
            except RuntimeError as error:
                self.report({'WARNING'}, f"Height canvas created. Check Live output. {error}")
        return status


PAINT_CHANNELS = ('color', 'roughness', 'metallic', 'height')


def paint_layer(stack):
    """Return the layer that owns the active canvas or mask."""
    entry = stack.entries.get(stack.active_uid)
    while entry and entry.kind != 'LAYER':
        entry = stack.entries.get(entry.parent_uid)
    return entry


class MATERIAL_OT_native_stroke_canvases(bpy.types.Operator):
    """Add the canvases needed to paint the chosen channels together"""
    bl_idname = "material.native_stroke_canvases"
    bl_label = "Add Channel Canvases"
    bl_options = {'UNDO', 'INTERNAL'}

    def execute(self, context):
        stack = context.object.active_material.native_paint
        channels = context.tool_settings.image_paint.channels
        layer, active = paint_layer(stack), stack.active_uid
        if not layer or layer.locked or layer.fill or stack.entries[active].kind != 'TARGET':
            return {'CANCELLED'}
        uid = layer.uid
        try:
            for role in PAINT_CHANNELS:
                if not getattr(channels, "use_" + role):
                    continue
                owner = next((e for e in stack.entries if e.kind == 'CHANNEL' and e.parent_uid == uid
                              and e.role == role), None)
                if not owner or not any(e.kind == 'TARGET' and e.parent_uid == owner.uid for e in stack.entries):
                    bpy.ops.material.native_canvas(uid=uid, channel=role)
                elif owner.locked:
                    bpy.ops.material.native_use_channel(uid=owner.uid)
        except RuntimeError as error:
            self.report({'WARNING'}, str(error))
        if stack.active_uid != active:
            bpy.ops.paint.native_layer(action='SELECT', uid=active)
        return {'FINISHED'}


class MATERIAL_OT_native_target(bpy.types.Operator):
    """Choose what the brush changes, adding the canvas or mask the first time"""
    bl_idname = "material.native_target"
    bl_label = "Paint This"
    bl_options = {'UNDO'}
    uid: bpy.props.StringProperty(options={'SKIP_SAVE'})
    channel: bpy.props.StringProperty(options={'SKIP_SAVE'})

    def execute(self, context):
        stack = context.object.active_material.native_paint
        if self.channel == 'mask':
            target = next((e for e in stack.entries if e.kind == 'MASK' and e.parent_uid == self.uid), None)
        else:
            owner = next((e for e in stack.entries if e.kind == 'CHANNEL' and e.parent_uid == self.uid
                          and e.role == self.channel), None)
            target = owner and next((e for e in stack.entries if e.kind == 'TARGET' and e.parent_uid == owner.uid), None)
        try:
            if target:
                status = bpy.ops.paint.native_layer(action='SELECT', uid=target.uid)
            elif self.channel == 'mask':
                status = bpy.ops.paint.native_layer(action='MASK', uid=self.uid, name="Layer Mask")
            else:
                status = bpy.ops.material.native_canvas(uid=self.uid, channel=self.channel)
        except RuntimeError as error:
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}
        changed()
        return status


class MATERIAL_OT_native_offer_target(bpy.types.Operator):
    """Offer a mask or a paint layer after trying to brush a layer without a canvas"""
    bl_idname = "material.native_offer_target"
    bl_label = "Choose What to Paint"
    bl_options = {'INTERNAL'}

    def invoke(self, context, event):
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def modal(self, context, event):
        if event.type in {'ESC', 'RIGHTMOUSE', 'WINDOW_DEACTIVATE'}:
            return {'CANCELLED'}
        if event.type == 'LEFTMOUSE' and event.value == 'RELEASE':
            bpy.ops.wm.call_menu(name="MATERIAL_MT_native_no_canvas")
            return {'FINISHED'}
        return {'RUNNING_MODAL'}


class MATERIAL_OT_native_use_channel(bpy.types.Operator):
    """Let this layer change the channel, or leave the layers below visible"""
    bl_idname = "material.native_use_channel"
    bl_label = "Use Channel"
    bl_options = {'UNDO'}
    uid: bpy.props.StringProperty(options={'SKIP_SAVE'})

    def execute(self, context):
        mat = context.object.active_material
        channel = mat.native_paint.entries.get(self.uid)
        if not channel or channel.kind != 'CHANNEL':
            return {'CANCELLED'}
        channel.locked = not channel.locked
        if channel.role == 'height' and not channel.locked and mat.get("_gu_native_live_v1"):
            try:
                bpy.ops.paint.native_publish(live=True)
            except RuntimeError as error:
                self.report({'WARNING'}, str(error))
        return {'FINISHED'}


class MATERIAL_OT_native_name(bpy.types.Operator):
    """Rename a paint layer or group without changing its identity"""
    bl_idname = "material.native_name"
    bl_label = "Rename Layer or Group"
    bl_options = {"UNDO"}
    uid: bpy.props.StringProperty(options={'SKIP_SAVE'})
    name: bpy.props.StringProperty(name="Name", maxlen=63, options={'SKIP_SAVE'})

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def draw(self, context):
        self.layout.prop(self, "name")

    def execute(self, context):
        return bpy.ops.paint.native_layer(action='RENAME', uid=self.uid, name=self.name.strip())


class MATERIAL_OT_native_delete(bpy.types.Operator):
    """Remove the selected layers and groups with their contents"""
    bl_idname = "material.native_delete"
    bl_label = "Delete Layer or Group"
    bl_options = {"UNDO"}
    uid: bpy.props.StringProperty(options={'SKIP_SAVE'})

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event, message="Delete the selected layers and their contents?")

    def execute(self, context):
        return bpy.ops.paint.native_layer(action='DELETE', uid=self.uid, selected=not self.uid)


classes = (
    MATERIAL_OT_new_paint_material,
    MATERIAL_OT_native_tiles,
    MATERIAL_OT_native_canvas,
    MATERIAL_OT_native_stroke_canvases,
    MATERIAL_OT_native_target,
    MATERIAL_OT_native_use_channel,
    MATERIAL_OT_native_offer_target,
    MATERIAL_OT_native_name,
    MATERIAL_OT_native_delete,
    MATERIAL_OT_paint_unwrap,
    MATERIAL_OT_native_start,
)


def current_target(context):
    obj = context.object
    if not obj or obj.type != 'MESH':
        return None, None, "Select a mesh"
    if not obj.data.uv_layers.active:
        return None, None, "Unwrap the mesh"
    mat = obj.active_material
    if not mat:
        return None, None, "Select a material"
    if mat.native_paint.version:
        stack = mat.native_paint
        target = stack.entries.get(stack.active_uid)
        if not target or target.kind not in {'MASK', 'TARGET'} or not target.image:
            return mat, None, target.name if target else "Select a paint canvas"
        parent = stack.entries.get(target.parent_uid)
        role = "Mask" if target.kind == 'MASK' else (parent.role.title() if parent else target.name)
        layer = parent
        seen = set()
        while layer and layer.kind != 'LAYER':
            if layer.uid in seen:
                return mat, None, "Invalid paint hierarchy"
            seen.add(layer.uid)
            layer = stack.entries.get(layer.parent_uid)
        return mat, target.image, f"{mat.name} · {layer.name if layer else target.name} · {role}"
    return None, None, mat.name


def brush_color(context):
    settings = context.tool_settings.image_paint
    if not settings.brush:
        return None
    return settings.unified_paint_settings if settings.brush.use_unified_color else settings.brush


_picked = None


def get_value(_material):
    owner = brush_color(bpy.context)
    return owner.color[0] if owner else 0.


def set_value(_material, value):
    """Scalar canvases read the red brush component. Keep the artist's color for later."""
    global _picked
    owner = brush_color(bpy.context)
    if not owner:
        return
    if _picked is None or tuple(owner.color) != _picked[1]:
        _picked = (tuple(owner.color), None)
    owner.color = (value, value, value)
    _picked = (_picked[0], tuple(owner.color))


def restore_color(context, mat):
    """Return to the picked color after painting values, unless a new one was chosen."""
    global _picked
    stack = mat.native_paint
    target = stack.entries.get(stack.active_uid)
    channel = stack.entries.get(target.parent_uid) if target and target.kind == 'TARGET' else None
    owner = brush_color(context)
    several = context.tool_settings.image_paint.channels.use_channels
    if _picked and owner and channel and (channel.role == 'color' or several):
        if tuple(owner.color) == _picked[1]:
            owner.color = _picked[0]
        _picked = None


def follow(mat, image):
    """Show the active canvas in unpinned Image Editors that are in Paint mode."""
    ctx = bpy.context
    if not image or not getattr(ctx, 'window', None) or getattr(ctx.object, 'active_material', None) != mat:
        return
    for area in ctx.screen.areas:
        if area.type == 'IMAGE_EDITOR':
            space = area.spaces.active
            if space.mode == 'PAINT' and not space.use_image_pin and space.image != image:
                previous = space.image
                tile = previous.tiles.active.number if previous and previous.source == 'TILED' else None
                space.image = image
                if image.source == 'TILED' and tile:
                    image.tiles.active_index = next((i for i, t in enumerate(image.tiles) if t.number == tile), 0)
                area.tag_redraw()


def sync():
    ctx = bpy.context
    for window in ctx.window_manager.windows:
        with ctx.temp_override(window=window):
            mat, image, _ = current_target(ctx)
            if mat and mat.native_paint.version:
                follow(mat, image)
                if window == ctx.window_manager.windows[0]:
                    restore_color(ctx, mat)


def opened():
    """An editor was opened or switched. An empty Image Editor shows the paint, ready for the brush."""
    def show():
        ctx = bpy.context
        for window in ctx.window_manager.windows:
            obj = window.view_layer.objects.active
            if not obj or obj.mode != 'TEXTURE_PAINT' or not obj.active_material or \
                    not obj.active_material.native_paint.version:
                continue
            for area in window.screen.areas:
                space = area.spaces.active
                if area.type == 'IMAGE_EDITOR' and area.ui_type == 'IMAGE_EDITOR' and not space.image \
                        and not space.use_image_pin and space.ui_mode == 'VIEW':
                    space.ui_mode = 'PAINT'
        sync()
    bpy.app.timers.register(show, first_interval=.01)


_owner = object()


def changed():
    if not bpy.app.timers.is_registered(sync):
        bpy.app.timers.register(sync, first_interval=.01)


@bpy.app.handlers.persistent
def subscribe(_unused):
    bpy.msgbus.clear_by_owner(_owner)
    for cls, prop in ((bpy.types.Object, 'active_material_index'), (bpy.types.LayerObjects, 'active'),
                      (bpy.types.UVLoopLayers, 'active_index'), (bpy.types.MaterialPaintData, 'active_index'),
                      (bpy.types.PaintChannelSettings, 'use_channels')):
        bpy.msgbus.subscribe_rna(key=(cls, prop), owner=_owner, args=(), notify=changed)
    bpy.msgbus.subscribe_rna(key=(bpy.types.SpaceImageEditor, 'ui_mode'), owner=_owner, args=(), notify=changed)
    for prop in ('type', 'ui_type'):
        bpy.msgbus.subscribe_rna(key=(bpy.types.Area, prop), owner=_owner, args=(), notify=opened)


def listen(enable):
    if enable:
        bpy.types.Material.paint_value = bpy.props.FloatProperty(
            name="Value", min=0, max=1, subtype='FACTOR', get=get_value, set=set_value,
            description="Value painted into this channel")
        subscribe(None)
        bpy.app.handlers.load_post.append(subscribe)
    else:
        del bpy.types.Material.paint_value
        bpy.msgbus.clear_by_owner(_owner)
        bpy.app.handlers.load_post.remove(subscribe)
        if bpy.app.timers.is_registered(sync):
            bpy.app.timers.unregister(sync)
