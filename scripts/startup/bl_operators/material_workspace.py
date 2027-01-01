# SPDX-License-Identifier: GPL-2.0-or-later
"""Optional workspace, using Blender workspace copies and native area maximization."""
import bpy
from bpy.props import EnumProperty
from . import material_view, material_history, material_integrations


def active(context):
    return bool(context.workspace and context.workspace.get("gu_material_paint"))


def area_of(screen, kind):
    return max((a for a in screen.areas if a.type == kind), key=lambda a: a.width*a.height, default=None)


def frame_target(space, obj):
    """Fit the active mesh to the new pane without moving a camera or animating a stale layout."""
    from mathutils import Vector
    view = space.region_3d
    if not view or view.view_perspective == 'CAMERA' or not obj.data.vertices:
        return
    corners = [obj.matrix_world @ Vector(p) for p in obj.bound_box]
    center = sum(corners, Vector()) / len(corners)
    rotation = view.view_rotation.inverted()
    view.update()
    projection = view.window_matrix
    x_scale, y_scale = abs(projection[0][0]), abs(projection[1][1])
    points = [rotation @ (p-center) for p in corners]
    if view.view_perspective == 'PERSP':
        distance = max(max(p.z + max(abs(p.x)*x_scale, abs(p.y)*y_scale)/.82,
                           p.z + 2*space.clip_start) for p in points)
    else:
        distance = view.view_distance * max(max(abs(p.x)*x_scale, abs(p.y)*y_scale) for p in points)/.82
    if distance > 0 and x_scale and y_scale:
        view.view_location = center
        view.view_distance = distance


def setup_window(window, workspace_id, configure):
    if window not in bpy.context.window_manager.windows[:]:
        return
    if window.workspace.session_uid != workspace_id:
        return
    with bpy.context.temp_override(window=window):
        screen = window.screen
        view = area_of(screen, 'VIEW_3D')
        if not view:
            return
        if configure:
            props = area_of(screen, 'PROPERTIES')
            # The area-edge operator is unavailable while an editor owns the cursor.
            if props and props.x > window.width*.5 and bpy.ops.screen.area_move.poll():
                width = int(min(window.width*.32, 326*bpy.context.preferences.system.ui_scale))
                if props.width < width:
                    with bpy.context.temp_override(area=props):
                        bpy.ops.screen.area_move(x=props.x-1, y=props.y+props.height//2,
                                                 delta=props.width-width, snap=False)
            view.spaces.active.shading.type = 'MATERIAL'
            view.spaces.active.overlay.show_overlays = False
            left = area_of(screen, 'IMAGE_EDITOR')
            if left and left.x < view.x and left.width > window.width*.34 and bpy.ops.screen.area_move.poll():
                with bpy.context.temp_override(area=left):
                    bpy.ops.screen.area_move(x=view.x-1, y=left.y+left.height//2,
                                             delta=int(window.width*.34)-left.width, snap=False)
        if not area_of(screen, 'IMAGE_EDITOR'):
            previous = set(screen.areas)
            with bpy.context.temp_override(area=view):
                bpy.ops.screen.area_split(direction='VERTICAL', factor=.38)
            added = next((a for a in screen.areas if a not in previous), None)
            if added:
                added.type = 'IMAGE_EDITOR'
        image = area_of(screen, 'IMAGE_EDITOR')
        if image:
            image.spaces.active.mode = 'PAINT'
            if configure:
                image.spaces.active.show_region_asset_shelf = False
        obj = bpy.context.object
        if obj and obj.type == 'MESH' and obj.is_editable:
            with bpy.context.temp_override(area=view):
                if configure:
                    with bpy.context.temp_override(region=next(r for r in view.regions if r.type == 'WINDOW')):
                        frame_target(view.spaces.active, obj)
                if obj.mode == 'OBJECT' and obj.data.uv_layers.active and bpy.ops.paint.texture_paint_toggle.poll():
                    bpy.ops.paint.texture_paint_toggle()
                if obj.active_material and obj.active_material.native_paint.version:
                    mat, canvas, _ = current_target(bpy.context)
                    if canvas:
                        mat.native_paint.select(mat.native_paint.active_uid)
                        follow(mat, canvas)
                elif obj.active_material and obj.active_material.paint_stack.active:
                    from .paint_stack import select_canvas, layer_canvas
                    select_canvas(obj.active_material)
                    if image:
                        image.spaces.active.image = layer_canvas(obj.active_material.paint_stack.active)
            props = area_of(screen, 'PROPERTIES')
            if props:
                with bpy.context.temp_override(area=props):
                    props.spaces.active.context = 'MATERIAL'
        if configure and image and image.spaces.active.image:
            with bpy.context.temp_override(area=image, region=next(r for r in image.regions if r.type == 'WINDOW')):
                bpy.ops.image.view_all(fit_view=True)
        for area in screen.areas:
            area.tag_redraw()


def standard_shader(mat):
    tree = mat.node_tree
    if not tree or len(tree.nodes) != 2 or len(tree.links) != 1:
        return False
    link = tree.links[0]
    return (link.from_node.type == 'BSDF_PRINCIPLED' and link.to_node.type == 'OUTPUT_MATERIAL'
            and link.to_socket.name == "Surface")


class MATERIAL_OT_paint_unwrap(bpy.types.Operator):
    """Create UVs for the active mesh without changing other selected meshes"""
    bl_idname = "material.paint_unwrap"
    bl_label = "Create Paint UVs"
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        obj = context.object
        return (obj and obj.type == 'MESH' and obj.mode == 'OBJECT' and obj.data.is_editable
                and not obj.data.uv_layers.active and len(obj.data.polygons) > 0)

    def execute(self, context):
        obj = context.object
        others = [o for o in context.selected_objects if o != obj]
        for other in others:
            other.select_set(False)
        try:
            bpy.ops.object.mode_set(mode='EDIT')
            bpy.ops.mesh.select_all(action='SELECT')
            bpy.ops.uv.smart_project(island_margin=.02)
        finally:
            bpy.ops.object.mode_set(mode='OBJECT')
            for other in others:
                other.select_set(True)
        return {'FINISHED'}


class MATERIAL_OT_native_start(bpy.types.Operator):
    """Create a native color canvas and open the split painting workspace"""
    bl_idname = "material.native_start"
    bl_label = "Start Painting"
    bl_options = {'UNDO'}
    resolution: bpy.props.IntProperty(default=2048, min=32, max=8192)

    @classmethod
    def poll(cls, context):
        obj = context.object
        return (obj and obj.type == 'MESH' and obj.is_editable and obj.mode in {'OBJECT', 'TEXTURE_PAINT'}
                and obj.data.uv_layers.active and obj.active_material and obj.active_material.is_editable
                and not obj.active_material.override_library and not obj.active_material.native_paint.version)

    def execute(self, context):
        mat = context.object.active_material
        if bpy.ops.paint.native_layer(action='START', name="Paint", resolution=self.resolution) != {'FINISHED'}:
            return {'CANCELLED'}
        context.tool_settings.image_paint.mode = 'MATERIAL'
        if standard_shader(mat):
            try:
                bpy.ops.paint.native_publish(live=True)
            except RuntimeError as error:
                self.report({'WARNING'}, str(error))
        else:
            self.report({'INFO'}, "Custom shader unchanged. Use Live to connect paint outputs")
        if context.object.mode == 'OBJECT' and bpy.ops.paint.texture_paint_toggle.poll():
            bpy.ops.paint.texture_paint_toggle()
        mat.native_paint.select(mat.native_paint.active_uid)
        if not bpy.app.background and not active(context):
            bpy.ops.material.paint_workspace()
        else:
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
    """Remove this layer or group and all its children"""
    bl_idname = "material.native_delete"
    bl_label = "Delete Layer or Group"
    bl_options = {"UNDO"}
    uid: bpy.props.StringProperty(options={'SKIP_SAVE'})

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event, message="Delete this item and its contents?")

    def execute(self, context):
        return bpy.ops.paint.native_layer(action='DELETE', uid=self.uid)


class MATERIAL_OT_workspace(bpy.types.Operator):
    """Open the optional Material Paint workspace, keeping original editor layouts intact"""
    bl_idname = "material.paint_workspace"
    bl_label = "Material Paint Workspace"

    def execute(self, context):
        win = context.window
        space = next((w for w in bpy.data.workspaces if w.get("gu_material_paint")), None)
        configure = not space
        if not space:
            source = bpy.data.workspaces.get("Texture Paint")
            if not source or not any(area_of(s, 'VIEW_3D') for s in source.screens):
                source = next((w for w in bpy.data.workspaces if any(area_of(s, 'VIEW_3D') and
                               area_of(s, 'PROPERTIES') for s in w.screens)), None)
            if not source:
                self.report({'WARNING'}, "Open a workspace containing a 3D Viewport and Properties")
                return {'CANCELLED'}
            space = source.copy()
            # RNA copies start with zero users. A window's active workspace is a weak link.
            space.use_fake_user = True
            space.name = "Material Paint"
            space["gu_material_paint"] = True
        uid = space.session_uid
        win.workspace = space
        bpy.app.timers.register(lambda: setup_window(win, uid, configure), first_interval=.12)
        return {'FINISHED'}


class MATERIAL_OT_layout(bpy.types.Operator):
    """Maximize the paint view or return to both editors"""
    bl_idname = "material.paint_layout"
    bl_label = "Paint View"
    view: EnumProperty(items=[('VIEW_3D', "3D", ""), ('IMAGE_EDITOR', "UV", ""), ('SPLIT', "Split", "")])

    @classmethod
    def poll(cls, context):
        return active(context)

    def execute(self, context):
        screen = context.screen
        if screen.show_fullscreen:
            return bpy.ops.screen.screen_full_area(use_hide_panels=False)
        if self.view == 'SPLIT':
            return {'FINISHED'}
        area = area_of(screen, self.view)
        if not area:
            self.report({'WARNING'}, "Restore the missing editor in this workspace")
            return {'CANCELLED'}
        region = next(r for r in area.regions if r.type == 'WINDOW')
        with context.temp_override(area=area, region=region):
            return bpy.ops.screen.screen_full_area(use_hide_panels=False)


def draw_header(self, context):
    if not active(context):
        return
    row = self.layout.row(align=True)
    if context.screen.show_fullscreen:
        row.operator("material.paint_layout", text="Split", icon='SCREEN_BACK').view = 'SPLIT'
    else:
        row.operator("material.paint_layout", text="3D", icon='VIEW3D').view = 'VIEW_3D'
        row.operator("material.paint_layout", text="UV", icon='UV').view = 'IMAGE_EDITOR'
    if context.area.type == 'VIEW_3D':
        material_view.header(row, context.space_data)
    mat, image, target = current_target(context)
    obj = context.object
    signature = (obj.session_uid if obj else None, mat.session_uid if mat else None, image.session_uid if image else None)
    if _observed.get(context.window.as_pointer()) != signature:
        _observed[context.window.as_pointer()] = signature
        changed()
    if context.area.type == 'IMAGE_EDITOR' and context.space_data.image != image and context.space_data.image:
        target = context.space_data.image.name
        if context.space_data.mode != 'VIEW':
            target += " · Other image"
    row.label(text=target, translate=False)


class MATERIAL_PT_workspace(bpy.types.Panel):
    bl_space_type = 'PROPERTIES'
    bl_region_type = 'WINDOW'
    bl_context = 'material'
    bl_label = "Material Paint"
    bl_order = 0

    @classmethod
    def poll(cls, context):
        return active(context) and context.object and context.object.type == 'MESH'

    def draw(self, context):
        from bl_ui.properties_material import draw_material_layers
        from .material_shelf import draw_material_shelf
        obj = context.object
        layout = self.layout
        if not obj.active_material:
            layout.label(text="Select or create a material", icon='INFO')
            layout.operator("material.new")
            return
        if context.image_paint_object and (obj.active_material.paint_stack.version or obj.active_material.native_paint.version):
            draw_material_shelf(layout, context)
        draw_material_layers(layout, context, obj.active_material)


classes = (MATERIAL_OT_native_canvas, MATERIAL_OT_native_name, MATERIAL_OT_native_delete, MATERIAL_OT_paint_unwrap, MATERIAL_OT_native_start, MATERIAL_OT_workspace, MATERIAL_OT_layout, MATERIAL_PT_workspace)


def current_target(context):
    from .paint_stack import layer_canvas
    from .material_stack_v2 import binding_error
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
        if not target or target.kind != 'TARGET' or not target.image:
            return mat, None, target.name if target else "Select a paint canvas"
        parent = stack.entries.get(target.parent_uid)
        role = "Mask" if target.kind == 'MASK' else (parent.role.title() if parent else target.name)
        layer = parent
        while layer and layer.kind != 'LAYER':
            layer = stack.entries.get(layer.parent_uid)
        return mat, target.image, f"{mat.name} · {layer.name if layer else target.name} · {role}"
    if not mat.paint_stack.version:
        return None, None, mat.name
    if not mat.paint_stack.active:
        return None, None, "Select a paint layer"
    stack = mat.paint_stack
    problem = binding_error(stack, obj) if stack.version == 2 else None
    if problem:
        return None, None, problem
    layer = stack.active
    image = layer_canvas(layer)
    if not image:
        return mat, None, layer.name + " · Procedural"
    kind = "Mask" if image == layer.mask else "Color" if layer.paint_rgb or image == layer.pigment else "Coverage"
    if layer.paint_rgb and image != layer.mask:
        from .material_channel_paint import label
        kind = label(layer, layer.paint_target)
    if layer.edit_effect:
        kind = next((e.name for e in layer.effects if e.uid == layer.edit_effect), "Paint Mask")
    number = f" · {image.tiles.active.number}" if image.source == 'TILED' else ""
    return mat, image, f"{layer.name} · {kind}{number}"


def follow(mat, image):
    ctx = bpy.context
    if not getattr(ctx, 'window', None) or not active(ctx) or getattr(ctx.object, 'active_material', None) != mat:
        return
    for area in ctx.screen.areas:
        if area.type == 'IMAGE_EDITOR':
            space = area.spaces.active
            if space.mode == 'PAINT' and not space.use_image_pin and space.image != image:
                _observed.pop(ctx.window.as_pointer(), None)
                previous = space.image
                tile = previous.tiles.active.number if previous and previous.source == 'TILED' else None
                space.image = image
                if image and image.source == 'TILED' and tile:
                    image.tiles.active_index = next((i for i, t in enumerate(image.tiles) if t.number == tile), 0)
                area.tag_redraw()


def sync():
    from .paint_stack import select_canvas
    ctx = bpy.context
    for window in ctx.window_manager.windows:
        if not window.workspace.get("gu_material_paint"):
            continue
        with ctx.temp_override(window=window):
            mat, image, _ = current_target(ctx)
            if mat and mat.native_paint.version:
                follow(mat, image)
            elif mat and image and mat.is_editable:
                select_canvas(mat)
            else:
                follow(getattr(ctx.object, 'active_material', None), None)


_owner = object()
_observed = {}


def changed():
    if not bpy.app.timers.is_registered(sync):
        bpy.app.timers.register(sync, first_interval=.01)


@bpy.app.handlers.persistent
def subscribe(_unused):
    _observed.clear()
    bpy.msgbus.clear_by_owner(_owner)
    for cls, prop in ((bpy.types.Object, 'active_material_index'), (bpy.types.LayerObjects, 'active'),
                      (bpy.types.UVLoopLayers, 'active_index')):
        bpy.msgbus.subscribe_rna(key=(cls, prop), owner=_owner, args=(), notify=changed)


def listen(enable):
    material_view.listen(enable)
    material_history.listen(enable)
    material_integrations.listen(enable)
    if enable:
        subscribe(None)
        bpy.app.handlers.load_post.append(subscribe)
    else:
        bpy.msgbus.clear_by_owner(_owner)
        bpy.app.handlers.load_post.remove(subscribe)
        if bpy.app.timers.is_registered(sync):
            bpy.app.timers.unregister(sync)


_tiles = [(str(n), str(n), "", n) for n in range(1001, 2001)]


def tile_items(self, context):
    mat = getattr(context.object, 'active_material', None)
    if not mat:
        return []
    return [_tiles[t.number - 1001] for t in mat.paint_stack.tiles if 1001 <= t.number <= 2000]


class MATERIAL_OT_paint_udim(bpy.types.Operator):
    """Select the same active tile in this set's canvas and mask images"""
    bl_idname = "material.paint_udim"
    bl_label = "Select Paint Tile"

    tile: EnumProperty(items=tile_items, options={'SKIP_SAVE'})

    def execute(self, context):
        mat, image, label = current_target(context)
        if not mat or not image or not self.tile:
            self.report({'WARNING'}, label)
            return {'CANCELLED'}
        from .paint_stack import layer_images, image_issues
        issue = next(image_issues(mat.paint_stack), None)
        if issue:
            self.report({'WARNING'}, issue)
            return {'CANCELLED'}
        for layer in mat.paint_stack.layers:
            for data in layer_images(layer):
                if data and data.source == 'TILED':
                    data.tiles.active_index = next(i for i, t in enumerate(data.tiles) if str(t.number) == self.tile)
        follow(mat, image)
        return {'FINISHED'}


classes += (MATERIAL_OT_paint_udim,) + material_view.classes + material_history.classes + material_integrations.classes
