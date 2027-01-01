# SPDX-License-Identifier: GPL-2.0-or-later
"""Optional graph workspace. Uses the user's normal Image Editor and a read-only 3D preview."""
from dataclasses import dataclass, field
from types import SimpleNamespace

import bpy
import numpy as np
from bpy.props import StringProperty
from . import material_graph as graph, material_graph_paint as paint, material_studio
from .material_workspace import area_of
from .material_nodes import OPERATIONS


@dataclass
class Preview:
    stamp: object = None
    studio: object = None
    error: str = ""
    output: str = ""
    image: str = ""
    updates: int = 0
    profile: graph.Profile = field(default_factory=graph.Profile)
    paused: bool = False
    pending: object = None
    displayed: object = None


_views = {}
_handle = None


def enabled(context):
    return context.workspace and context.workspace.get("gu_material_designer")


def view(context):
    return _views.setdefault(context.window.as_pointer(), Preview())


def image_stamp(image, number=1001):
    if not image:
        return None
    tile = next((t for t in image.tiles if t.number == number), None) if image.source == 'TILED' else image.tiles[0]
    return (image.session_uid, tile.pixel_revision if tile else -1, image.is_dirty)


def native_inputs(stack, tree, plan, uses_source):
    """Build a numeric invalidation key without retaining RNA or reading pixel arrays."""
    selected = stack.entries.get(stack.active_uid)
    tiled = selected.image if selected and selected.image and selected.image.source == 'TILED' else next(
        (e.image for e in stack.entries if e.image and e.image.source == 'TILED'), None)
    tile = tiled.tiles.active.number if tiled else 1001
    layer = paint.native_layer(stack)
    owner = paint.native_instance(stack, layer)
    before = None
    if owner and owner.get('graph_source') == tree and owner.get('graph_kind') == 'filter':
        before = layer
    if uses_source:
        stamp = tuple((e.uid, e.parent_uid, e.source_uid, e.kind, e.role, e.opacity, e.blend,
                       tuple(e.value), e.hidden, e.locked, e.fill, e.clip, e.invert, e.paint_rgb,
                       image_stamp(e.image, tile)) for e in stack.entries)
    else:
        stamp = tuple((e.uid, e.role, e.hidden, image_stamp(e.image, tile))
                      for e in stack.entries if e.kind == 'TARGET' and e.role in plan.roles)
    return tile, before, (before.uid if before else '', stamp)


def signature(plan):
    tree = plan.tree
    state = [tree.session_uid, tree.size, tree.wrap, tree.seed, tree.sizing, tree.scale,
             tree.width_px, tree.height_px, tree.budget_mib]
    for node, sockets in plan.steps.items():
        state.append((node.name, node.bl_idname))
        if node.bl_idname == "MaterialDesignerInput":
            state.append(node.port)
        elif node in plan.groups:
            state.append((signature(plan.groups[node]), graph.local_settings(node, {})))
        else:
            state.extend(getattr(node, 'p_' + key) for key in OPERATIONS[node.op].params)
        if getattr(node, 'image', None):
            state.append(image_stamp(node.image))
        for port, source in sockets.items():
            state.append((source.node.name, source.name) if source else
                         tuple(np.atleast_1d(port.default_value)) if port.has_default else None)
    state.extend((key, port.node.name, port.name) for key, port in plan.sinks.items())
    return tuple(state)


def selected(tree, fields):
    if tree.pinned and tree.inspect:
        if tree.inspect not in fields:
            raise ValueError("Pinned output removed. Unpin or choose another output")
        return tree.inspect
    node = tree.nodes.active
    if node and node.bl_idname == "MaterialDesignerOutput" and node.channel.lower() in fields:
        return node.channel.lower()
    return "color" if "color" in fields else next(iter(fields))


def rgba(value):
    out = np.ones((*value.shape[:2], 4), np.float32)
    if value.dtype == np.uint32:
        for i in range(3):
            out[..., i] = ((value[..., 0] * (37 + 64*i)) % 251)/250.
    else:
        out[..., :min(4, value.shape[-1])] = value
        if value.shape[-1] == 1:
            out[..., 1:3] = value
    return out


def _region(area):
    return next(r for r in area.regions if r.type == 'WINDOW')


def display(ctx, state, value):
    size = value.shape[1::-1]
    area = area_of(ctx.screen, 'IMAGE_EDITOR')
    if not area:
        return
    image = bpy.data.images.get(state.image)
    if not image and area.spaces.active.image and area.spaces.active.image.get("designer_preview"):
        image = area.spaces.active.image
        state.image = image.name
    if not image or not image.get("designer_preview"):
        image = bpy.data.images.new(".Designer Preview", *size, float_buffer=True, alpha=True)
        image["designer_preview"] = True
        state.image = image.name
    elif image.size[:] != size:
        image.scale(*size)
    image.pixels.foreach_set(rgba(value).ravel())
    image.update()
    # Keep the read-only preview out of the list of unsaved user images.
    image.pack()
    editor = area.spaces.active
    if editor.image != image:
        editor.image = image
        with ctx.temp_override(area=area, region=_region(area)):
            bpy.ops.image.view_all(fit_view=True)
    area.tag_redraw()


def refresh(ctx, tree, force=False):
    state = view(ctx)
    if state.paused and not force:
        return
    try:
        if not tree:
            raise ValueError("Create or open a material graph")
        plan = graph.Plan(tree)
        name = selected(tree, plan.sinks)
        obj = ctx.object
        mat = getattr(obj, 'active_material', None)
        from .material_templates import _uses_source
        uses_source = _uses_source(plan)
        native = mat.native_paint if mat and mat.native_paint.version else None
        stack = mat.paint_stack if mat and mat.paint_stack.version else None
        if native:
            tile, before, inputs = native_inputs(native, tree, plan, uses_source)
        else:
            tile = paint.active_tile(stack)
            inputs = tuple((m.name, image_stamp(m.image), m.stale) for m in stack.maps
                           if m.name.split('.')[0] in plan.roles) if stack else ()
        stamp = (signature(plan), tree.preview_shape, tree.repeats, name, tree.preview_size,
                 obj.session_uid if obj else None, mat.session_uid if mat else None, tile, inputs)
        if not force and state.stamp == stamp:
            state.pending = None
            return
        if not force and state.pending != stamp:
            # Coalesce interactive changes and allow cancelling a pending recompute.
            state.pending = stamp
            return
        state.pending = None
        maps = paint.native_maps(native, plan.roles, tile) if native else paint.maps_for(ctx, stack, plan.roles)
        source = None
        if uses_source:
            source = (paint.native_filter_input(before, tile) if native else
                      paint.source_image(stack, stack.active_index+1 if stack else 0))
        size = int(tree.preview_size)
        state.profile.cache.resize(min(128, tree.budget_mib//3) << 20)
        fields = graph.evaluate(tree, size, size, maps=maps, source=source, profile=state.profile,
                                cancel=lambda: state.paused)
        state.output = name
        field = fields[name]
        if isinstance(field, dict):
            field = field.get("color", next(iter(field.values())))
        pinned = (name, tree.preview_size, signature(graph.Plan(tree, (name,))), stamp[5:])
        if force or not tree.pinned or pinned != state.displayed:
            display(ctx, state, field)
            state.displayed = pinned
            state.updates += 1
        state.studio = material_studio.Studio(tree, paint.channels(fields), obj)
        state.error, state.stamp = "", stamp
    except (RuntimeError, ValueError, MemoryError, KeyError) as error:
        if not force and state.error == str(error):
            return
        state.error = str(error) or "Reduce preview resolution"
        state.stamp = state.studio = None
    for area in ctx.screen.areas:
        area.tag_redraw()


def tick():
    ctx = bpy.context
    for win in ctx.window_manager.windows:
        if not win.workspace.get("gu_material_designer"):
            continue
        area = next((a for a in win.screen.areas if a.ui_type == "MaterialDesignerTree"), None)
        if area:
            with ctx.temp_override(window=win, area=area):
                # Keep the complete parent context while editing a group with external inputs.
                refresh(ctx, area.spaces.active.node_tree)
    return .15


def draw():
    ctx = bpy.context
    if enabled(ctx):
        studio = view(ctx).studio
        if studio:
            studio.draw(ctx)


def show_params(ctx, area):
    with ctx.temp_override(area=area, region=_region(area)):
        if area.spaces.active.node_tree and area.spaces.active.node_tree.nodes:
            bpy.ops.node.view_all()
        panel = next((r for r in area.regions if r.type == 'UI'), None)
        if panel and area.spaces.active.show_region_ui:
            panel.active_panel_category = 'Designer'


def setup(win, uid, configure):
    from . import material_designer as md, material_examples
    ctx = bpy.context
    if win not in ctx.window_manager.windows[:] or win.workspace.session_uid != uid:
        return
    with ctx.temp_override(window=win):
        screen = win.screen
        node = area_of(screen, 'NODE_EDITOR')
        viewport = area_of(screen, 'VIEW_3D')
        if not node or not viewport:
            return
        if configure:
            image = area_of(screen, 'SPREADSHEET')
            if not image:
                with ctx.temp_override(area=viewport):
                    bpy.ops.screen.area_split(direction='VERTICAL', factor=.45)
                image = next(a for a in screen.areas if a.type == 'VIEW_3D' and a != viewport)
            image.type = 'IMAGE_EDITOR'
            image.spaces.active.mode = 'VIEW'
            image.spaces.active.show_region_ui = False
            node.ui_type = md.TREE
            props = area_of(screen, 'PROPERTIES')
            node.spaces.active.show_region_ui = not props
            if props:
                props.spaces.active.context = 'SCENE'
                if props.width < 294 and bpy.ops.screen.area_move.poll():
                    with ctx.temp_override(area=props):
                        bpy.ops.screen.area_move(x=props.x-1, y=props.y+props.height//2,
                                                 delta=props.width-294, snap=False)
            space = viewport.spaces.active
            space.overlay.show_overlays = False
            space.show_gizmo = False
            space.show_region_ui = space.show_region_toolbar = False
            for key in space.bl_rna.properties.keys():
                if key.startswith("show_object_viewport_"):
                    setattr(space, key, False)
            space.region_3d.view_distance = 3.25
            space.region_3d.view_location = (0, 0, 0)
            space.region_3d.view_rotation = (.86, .48, .1, .17)
            space.shading.type = 'SOLID'
        tree = ctx.scene.material_designer or node.spaces.active.node_tree
        if not tree:
            tree = material_examples.tiny("Color")
            tree.nodes.active = next(n for n in tree.nodes if getattr(n, 'op', '') == "FRACTAL")
        with ctx.temp_override(area=node):
            md.activate(ctx, tree)
            refresh(ctx, tree, force=True)
        if configure:
            def fit():
                if win in ctx.window_manager.windows[:] and win.workspace.session_uid == uid:
                    with ctx.temp_override(window=win):
                        show_params(ctx, area_of(win.screen, 'NODE_EDITOR'))
            bpy.app.timers.register(fit, first_interval=.28)


class MATERIAL_OT_designer_workspace(bpy.types.Operator):
    """Open Material Designer with a graph, 2D inspection and a shaded turntable"""
    bl_idname = "material.designer_workspace"
    bl_label = "Material Designer Workspace"
    graph: StringProperty()

    def execute(self, context):
        win = context.window
        if self.graph:
            context.scene.material_designer = bpy.data.node_groups.get(self.graph)
        space = next((w for w in bpy.data.workspaces if w.get("gu_material_designer")), None)
        configure = not space
        if configure:
            candidates = sorted(bpy.data.workspaces, key=lambda w: w.name != "Geometry Nodes")
            source = next((w for w in candidates if any(area_of(s, 'NODE_EDITOR') and
                           area_of(s, 'VIEW_3D') for s in w.screens)), None)
            if not source:
                self.report({'WARNING'}, "Open a workspace containing a node editor and a 3D Viewport")
                return {'CANCELLED'}
            space = source.copy()
            # RNA copies start with zero users. A window's active workspace is a weak link.
            space.use_fake_user = True
            space.name = "Material Designer"
            space["gu_material_designer"] = True
        uid = space.session_uid
        win.workspace = space
        bpy.app.timers.register(lambda: setup(win, uid, configure), first_interval=.18)
        return {'FINISHED'}


class MATERIAL_OT_graph_preview(bpy.types.Operator):
    """Cancel pending previews and pause updates, or resume and refresh the view"""
    bl_idname = "material.graph_preview"
    bl_label = "Pause Preview"
    action: StringProperty()

    def execute(self, context):
        state = view(context)
        state.pending = None
        state.paused = self.action == 'PAUSE'
        if not state.paused:
            if self.action == 'REFRESH':
                state.profile.cache.clear()
            refresh(context, preview_tree(context), force=True)
        return {'FINISHED'}


class MATERIAL_OT_graph_scopes(bpy.types.Operator):
    """Show the Image Editor histogram. Hold the sample tool over a pixel to read its values"""
    bl_idname = "material.graph_scopes"
    bl_label = "Histogram and Samples"

    def execute(self, context):
        space = context.space_data
        panel = next(r for r in context.area.regions if r.type == 'UI')
        if space.show_region_ui and panel.active_panel_category == 'Scopes':
            space.show_region_ui = False
        else:
            space.show_region_ui = True
            area = context.area
            win = context.window

            def scopes():
                if win in bpy.context.window_manager.windows[:] and area in win.screen.areas[:]:
                    region = next((r for r in area.regions if r.type == 'UI'), None)
                    if region and not region.is_property_readonly("active_panel_category"):
                        region.active_panel_category = 'Scopes'
                        area.tag_redraw()
            bpy.app.timers.register(scopes, first_interval=.2)
        return {'FINISHED'}


class MATERIAL_OT_inspect_graph(bpy.types.Operator):
    """Pin this output in the Image Editor while editing other nodes, or unpin to follow selection"""
    bl_idname = "material.inspect_graph"
    bl_label = "Pin 2D Output"
    channel: StringProperty()

    def execute(self, context):
        tree = preview_tree(context)
        if not tree:
            return {'CANCELLED'}
        view(context).paused = False
        tree.pinned = bool(self.channel)
        tree.inspect = self.channel
        refresh(context, tree, force=True)
        return {'FINISHED'}


class NODE_PT_designer_graph(bpy.types.Panel):
    bl_label = "Graph"
    bl_category = 'Designer'
    bl_space_type = 'NODE_EDITOR'
    bl_region_type = 'UI'
    bl_order = 4

    @classmethod
    def poll(cls, context):
        return context.space_data.tree_type == 'MaterialDesignerTree' and context.space_data.edit_tree

    def draw(self, context):
        from .material_designer import active
        tree = active(context)
        layout = self.layout
        if enabled(context):
            state = view(context)
            error = state.error or (state.studio.error if state.studio else "")
            if error:
                layout.label(text=error, icon='ERROR')
            layout.prop(tree, 'preview_size')
            layout.prop(tree, 'preview_shape')
            layout.prop(tree, 'repeats')
        else:
            layout.operator("material.designer_workspace", icon='NODETREE').graph = tree.name
        layout.prop(tree, 'size')
        layout.prop(tree, 'seed')
        layout.prop(tree, 'wrap')
        layout.prop(tree, 'sizing')
        if tree.sizing == 'RELATIVE':
            layout.prop(tree, 'scale')
        else:
            row = layout.row(align=True)
            row.prop(tree, 'width_px')
            row.prop(tree, 'height_px')
        layout.prop(tree, 'budget_mib')


class NODE_PT_designer_publish(bpy.types.Panel):
    bl_category = 'Designer'
    bl_space_type = 'NODE_EDITOR'
    bl_region_type = 'UI'

    @classmethod
    def poll(cls, context):
        return NODE_PT_designer_graph.poll(context)

    bl_label = "Publish"
    bl_order = 20

    def draw(self, context):
        from . import material_publish, material_exchange
        from .material_designer import active
        tree = active(context)
        material_publish.draw_publish(self.layout, tree)
        material_exchange.draw_exchange(self.layout, tree)


class SCENE_PT_designer(bpy.types.Panel):
    bl_label = "Material Designer"
    bl_space_type = 'PROPERTIES'
    bl_region_type = 'WINDOW'
    bl_context = 'scene'

    @classmethod
    def poll(cls, context):
        return enabled(context)

    def draw(self, context):
        from .material_designer import active
        from .material_parameters import NODE_PT_material_controls
        from .material_graph_paint import NODE_PT_material_paint
        layout = self.layout
        tree = active(context)
        if not tree:
            layout.operator("material.designer_new", icon='ADD')
            return
        state = view(context)
        row = layout.row(align=True)
        row.label(text=tree.name, icon='NODETREE')
        row.operator("material.graph_preview", text="", icon='FILE_REFRESH').action = 'REFRESH'
        row.operator("material.graph_preview", text="", icon='PLAY' if state.paused else 'PAUSE').action = (
            'RESUME' if state.paused else 'PAUSE')
        error = state.error or (state.studio.error if state.studio else "")
        if error:
            import textwrap
            box = layout.box()
            box.alert = True
            for line in textwrap.wrap(error, max(20, context.region.width//9)):
                box.label(text=line)
        else:
            label = 'Paused' if state.paused else 'Preview ' + tree.preview_size + ' px'
            layout.label(text=f"{label}  ·  {state.profile.cache.used / (1<<20):.1f} MiB cached")
            node = tree.nodes.active
            if node and node.name in state.profile.timings:
                elapsed, hit = state.profile.timings[node.name]
                layout.label(text=f"{node.name}  ·  {elapsed:.2f} ms" + ("  ·  Cached" if hit else ""))
        for panel in (NODE_PT_material_controls, NODE_PT_designer_graph, NODE_PT_material_paint,
                      NODE_PT_designer_publish):
            heading, content = layout.panel(panel.__name__, default_closed=panel == NODE_PT_designer_graph)
            heading.label(text=panel.bl_label)
            if content:
                panel.draw(SimpleNamespace(layout=content), context)


def preview_tree(context):
    return next((area.spaces.active.node_tree for area in context.screen.areas
                 if area.ui_type == "MaterialDesignerTree"), None)


def header(self, context):
    if not enabled(context):
        return
    tree = preview_tree(context)
    if not tree:
        return
    row = self.layout.row(align=True)
    if view(context).error:
        row.label(text="Preview unavailable", icon='ERROR')
    if context.area.type == 'VIEW_3D':
        row.prop(tree, "preview_shape", text="")
        row.prop(tree, "repeats", text="Repeats")
        return
    row.operator("material.graph_scopes", text="", icon='FCURVE')
    row.operator("material.inspect_graph", text="", icon='PINNED' if tree.pinned else 'UNPINNED',
                 depress=tree.pinned).channel = "" if tree.pinned else view(context).output
    for node in tree.nodes:
        if node.bl_idname == 'MaterialDesignerOutput':
            name = node.channel.strip().lower()
            row.operator("material.inspect_graph", text=name.title(), depress=view(context).output == name).channel = name


@bpy.app.handlers.persistent
def clear(*args):
    _views.clear()


def listen(enable):
    global _handle
    if bpy.app.background:
        return
    if enable:
        bpy.app.handlers.load_pre.append(clear)
        bpy.app.timers.register(tick, first_interval=.8, persistent=True)
        _handle = bpy.types.SpaceView3D.draw_handler_add(draw, (), 'WINDOW', 'POST_VIEW')
    else:
        bpy.app.handlers.load_pre.remove(clear)
        if bpy.app.timers.is_registered(tick):
            bpy.app.timers.unregister(tick)
        if _handle:
            bpy.types.SpaceView3D.draw_handler_remove(_handle, 'WINDOW')
            _handle = None
        clear()


classes = (MATERIAL_OT_graph_preview, MATERIAL_OT_graph_scopes, SCENE_PT_designer, MATERIAL_OT_designer_workspace, MATERIAL_OT_inspect_graph, NODE_PT_designer_graph, NODE_PT_designer_publish)
