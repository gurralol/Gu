# SPDX-License-Identifier: GPL-2.0-or-later
"""Optional workspace, using Blender workspace copies and native area maximization."""
import bpy
from bpy.props import EnumProperty


def active(context):
    return bool(context.workspace and context.workspace.get("gu_material_paint"))


def area_of(screen, kind):
    return max((a for a in screen.areas if a.type == kind), key=lambda a: a.width*a.height, default=None)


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
            if props and props.x > window.width*.5:
                width = int(min(window.width*.32, 326*bpy.context.preferences.system.ui_scale))
                if props.width < width:
                    with bpy.context.temp_override(area=props):
                        bpy.ops.screen.area_move(x=props.x-1, y=props.y+props.height//2,
                                                 delta=props.width-width, snap=False)
            view.spaces.active.shading.type = 'MATERIAL'
            view.spaces.active.overlay.show_overlays = False
            left = area_of(screen, 'IMAGE_EDITOR')
            if left and left.x < view.x and left.width > window.width*.34:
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
                        bpy.ops.view3d.view_selected()
                if obj.mode == 'OBJECT' and obj.data.uv_layers.active and bpy.ops.paint.texture_paint_toggle.poll():
                    bpy.ops.paint.texture_paint_toggle()
                if obj.active_material and obj.active_material.paint_stack.active:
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
        if context.image_paint_object:
            draw_material_shelf(layout, context)
        draw_material_layers(layout, context, obj.active_material)


classes = (MATERIAL_OT_workspace, MATERIAL_OT_layout, MATERIAL_PT_workspace)
