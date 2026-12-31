# SPDX-License-Identifier: GPL-2.0-or-later
"""Material Paint viewport inspector. Keep solo views out of material nodes, files and renders."""
from dataclasses import dataclass

import bpy
from bpy.props import EnumProperty, StringProperty

from . import material_stack_v2 as v2

CHANNELS = [('MATERIAL', "Material", "Return to the shaded surface"),
            *((key, c.label, "Isolate this channel over transparency checks") for key, c in v2.CHANNELS.items()),
            ('normal', "Tangent Normal", "Inspect height and authored normals in the selected convention"),
            ('MASK', "Mask", "White reveals the active layer"),
            ('OVERLAY', "Mask Overlay", "Tint masked regions red"),
            ('CHECK', "UV Checker", "Inspect texture scale and UV distortion")]
LABELS = {key: title for key, title, _ in CHANNELS}
LIGHT = ('use_scene_world', 'use_scene_lights', 'studio_light', 'studiolight_intensity',
         'studiolight_background_alpha', 'studiolight_rotate_z', 'use_studiolight_view_rotation')
GUIDES = ('show_floor', 'show_axis_x', 'show_axis_y', 'show_axis_z', 'show_ortho_grid', 'show_cursor',
          'show_outline_selected', 'show_relationship_lines', 'show_text', 'show_extras', 'show_annotation',
          'show_bones', 'show_object_origins', 'show_motion_paths', 'show_wireframes')
_views = {}
_suspended = {}
_handle = None


@dataclass
class View:
    channel: str = 'MATERIAL'
    checks: int = 16
    light: tuple | None = None
    guides: dict | None = None
    target: tuple | None = None
    pixels: object = None
    shader: object = None
    batch: object = None
    texture: object = None
    error: str = ""
    editor: tuple | None = None
    temporary: int = 0


def target(obj):
    from .paint_stack import layer_canvas
    mat = getattr(obj, 'active_material', None)
    if not mat or obj.type != 'MESH':
        return None
    stack = mat.paint_stack
    layer = stack.active
    if not layer or stack.version != 2 or v2.binding_error(stack, obj):
        return None
    image = layer_canvas(layer)
    tile = image.tiles.active.number if image and image.source == 'TILED' else stack.tiles[0].number
    return (obj.session_uid, obj.data.session_uid, obj.active_material_index, mat.session_uid, layer.uid, tile)


def preview(stack, channel, tile, *, full=False, coverage=None):
    """Evaluate the requested channel and its inputs, keeping one texture of at most 1024² per view."""
    import numpy as np
    from . import material_eval
    from .paint_stack import tile_buffer
    if channel == 'CHECK':
        return np.ones((1, 1, 4), dtype=np.float32)
    obj = stack.source_object
    v2.validate(stack, obj)
    mip = max(0, (stack.resolution-1).bit_length()-10)
    if full:
        mip = 0
    if channel.startswith('bake:'):
        entry = stack.maps.get(channel.partition(':')[2])
        if not entry or not entry.image:
            raise ValueError("Choose a baked mesh map")
        return material_eval._read(entry.image, stack.resolution, 1001)
    if channel.startswith('crease:'):
        from . import material_generators as generators
        from .material_bake_tiles import extend_islands
        uid = channel.partition(':')[2]
        effect = next((e for e in stack.active.effects if e.uid == uid and e.kind == 'GENERATOR'), None)
        if not effect or effect.generator not in generators.CREASE_GENERATORS:
            raise ValueError("Select the layer containing this generator")
        role, = generators.GENERATORS[effect.generator].maps
        inputs = material_eval._Inputs(stack, obj, tile)
        entry = stack.maps.get(role if tile == 1001 else f"{role}.{tile}")
        data = generators.crease_map(inputs, effect, role, entry)
        step = 1 << mip
        rgba = data[::step, ::step].copy()
        if not full and not generators.baked_source(entry, effect):
            extend_islands(rgba, rgba[..., 3] > 0, 1)
        return rgba
    if channel.startswith('effect:'):
        from .material_effects import masks
        effect = next((e for e in stack.active.effects if e.uid == channel[7:]), None)
        if not effect or effect.target != 'MASK':
            raise ValueError("Select an existing mask")
        inputs = material_eval._Inputs(stack, obj, tile)
        inputs.pad_creases = coverage is not None
        data = masks(inputs, stack.active, [effect])
        if coverage is not None and inputs.crease_coverage is not None:
            coverage.append(inputs.crease_coverage)
        rgba = np.ones((stack.resolution, stack.resolution, 4), np.float32)
        if data is not None:
            rgba[..., :3] = data[..., None]
        return rgba
    if channel in {'OVERLAY', 'MASK'}:
        layer = stack.active
        painted = layer.use_mask and layer.mask
        if not painted and not any(e.enabled and e.target == 'MASK' for e in layer.effects):
            raise ValueError("Enable a mask on the selected layer")
        step = 1 << mip
        mask = material_eval.effective_mask(stack, layer, obj=obj, tile=tile, coverage=coverage)[::step, ::step]
        if painted:
            data = np.empty((stack.resolution, stack.resolution, 4), np.float32)
            tile_buffer(layer.mask, tile).pixels.foreach_get(data.ravel())
            alpha = data[::step, ::step, 3]
            mask = mask * (1.-alpha if layer.invert_mask else alpha)
        rgba = np.ones((*mask.shape, 4), np.float32)
        if channel == 'MASK':
            rgba[:, :, :3] = mask[..., None]
        else:
            rgba[:, :, :3] = (1., .08, .045)
            rgba[:, :, 3] = (1.-mask)*.72
        return rgba
    if channel in v2.CHANNELS:
        values, alpha = material_eval.evaluate(stack, channel, obj=obj, tile=tile, mip=mip, quality='PREVIEW')
        if v2.CHANNELS[channel].encoding == 'SIGNED_DATA':
            values = .5*(alpha+values)
    else:
        from . import material_channels
        # Height gradients and authored tangent normals must combine before decimation.
        inputs = {}
        if channel == 'normal':
            inputs['height'] = material_eval.evaluate(stack, 'height', obj=obj, tile=tile)
        if channel in material_channels.descriptors(stack):
            outputs = material_channels.evaluate(stack, tile, inputs, role_filter=channel)
            values, alpha = outputs[channel]
        elif channel == 'normal':
            from .paint_export import tangent_normal
            values = tangent_normal(inputs['height'][0], stack.normal_convention, stack.normal_strength)
            alpha = np.ones_like(inputs['height'][1])
        else:
            raise ValueError("Select an enabled material output")
        step = 1 << mip
        values = values[::step, ::step]
        alpha = alpha[::step, ::step]
    rgba = np.empty((*values.shape[:2], 4), np.float32)
    rgba[:, :, :3] = values
    rgba[:, :, 3:] = alpha
    return rgba


def geometry(mesh, slot, uv_name):
    """Per-corner UVs retain seams. Exclude every other material slot."""
    import numpy as np
    uv = mesh.uv_layers.get(uv_name)
    if not uv:
        raise ValueError("Restore the active UV map")
    corners = np.empty((len(mesh.loop_triangles), 3), np.int32)
    indices = np.empty(len(corners), np.int32)
    slots = np.empty(len(mesh.polygons), np.int32)
    mesh.loop_triangles.foreach_get("loops", corners.ravel())
    mesh.loop_triangles.foreach_get("polygon_index", indices)
    mesh.polygons.foreach_get("material_index", slots)
    selected = corners[slots[indices] == slot].ravel()
    if not selected.size:
        raise ValueError("Assign the selected material to visible faces")
    links = np.empty(len(mesh.loops), np.int32)
    positions = np.empty((len(mesh.vertices), 3), np.float32)
    coords = np.empty((len(mesh.loops), 2), np.float32)
    mesh.loops.foreach_get("vertex_index", links)
    mesh.vertices.foreach_get("co", positions.ravel())
    uv.uv.foreach_get("vector", coords.ravel())
    return dict(pos=positions[links[selected]], uv=coords[selected])


def shader_create():
    import gpu
    varying = gpu.types.GPUStageInterfaceInfo("paint_inspector")
    varying.smooth('VEC2', "paint_uv")
    info = gpu.types.GPUShaderCreateInfo()
    info.push_constant('MAT4', "transform")
    info.push_constant('VEC2', "tile_offset")
    info.push_constant('VEC2', "sample_offset")
    info.push_constant('FLOAT', "frequency")
    info.push_constant('INT', "mode")
    info.sampler(0, 'FLOAT_2D', "paint_channel")
    info.vertex_in(0, 'VEC3', "pos")
    info.vertex_in(1, 'VEC2', "uv")
    info.vertex_out(varying)
    info.fragment_out(0, 'VEC4', "result")
    info.vertex_source("""
        void main() {
            paint_uv = uv - tile_offset;
            gl_Position = transform * vec4(pos, 1.0);
            gl_Position.xy += sample_offset * gl_Position.w;
            gl_Position.z -= 0.000002 * gl_Position.w;
        }
    """)
    info.fragment_source("""
        void main() {
            if (any(lessThan(paint_uv, vec2(0.0))) || any(greaterThan(paint_uv, vec2(1.0)))) discard;
            vec2 cell = floor(paint_uv * frequency);
            float checker = mix(0.24, 0.46, mod(cell.x + cell.y, 2.0));
            vec4 value = texture(paint_channel, paint_uv);
            result = vec4(value.rgb + checker * (1.0 - value.a), 1.0);
            if (mode == 1) result = value;
            if (mode == 2) result = vec4(vec3(checker), 1.0);
        }
    """)
    return gpu.shader.create_from_info(info)


def draw():
    context = bpy.context
    view = _views.get(context.space_data.as_pointer())
    if not view or view.channel == 'MATERIAL' or view.error or not context.workspace.get("gu_material_paint"):
        return
    obj = context.object
    if view.target != target(obj):
        schedule()
        return
    if not obj or not obj.visible_get(viewport=context.space_data):
        return
    import gpu
    from gpu_extras.batch import batch_for_shader
    state = gpu.state
    depth, mask, blend = state.depth_test_get(), state.depth_mask_get(), state.blend_get()
    try:
        evaluated = obj.evaluated_get(context.evaluated_depsgraph_get())
        if not view.shader:
            view.shader = shader_create()
        if not view.batch:
            mesh = geometry(evaluated.data, obj.active_material_index, obj.active_material.paint_stack.uv_map)
            view.batch = batch_for_shader(view.shader, 'TRIS', mesh)
        if not view.texture:
            data = view.pixels
            buf = gpu.types.Buffer('FLOAT', data.size, data.ravel())
            view.texture = gpu.types.GPUTexture(data.shape[1::-1], format='RGBA16F', data=buf)
            view.pixels = None
        shader = view.shader
        number = view.target[-1] - 1001
        if view.channel.startswith('bake:'):
            suffix = view.channel.rpartition('.')[2]
            number = int(suffix) - 1001 if suffix.isdigit() else 0
        shader.uniform_sampler("paint_channel", view.texture)
        shader.uniform_float("transform", context.region_data.perspective_matrix @ evaluated.matrix_world)
        shader.uniform_float("tile_offset", (number % 10, number // 10))
        shader.uniform_float("frequency", float(view.checks))
        shader.uniform_int("mode", {'OVERLAY': 1, 'CHECK': 2}.get(view.channel, 0))
        state.depth_test_set('LESS_EQUAL')
        state.depth_mask_set(False)
        state.blend_set('ALPHA' if view.channel == 'OVERLAY' else 'NONE')
        if view.channel.startswith(('bake:', 'crease:', 'effect:')) or view.channel == 'MASK':
            # Material Preview antialiases the base surface before POST_VIEW.
            # Cover the remaining subpixel fringe, then draw exact interior samples last.
            _, _, width, height = state.viewport_get()
            for dx, dy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
                shader.uniform_float("sample_offset", (dx / width, dy / height))
                view.batch.draw(shader)
        shader.uniform_float("sample_offset", (0., 0.))
        view.batch.draw(shader)
    except (ValueError, RuntimeError, TypeError, MemoryError) as ex:
        view.error = str(ex) or "Viewport inspection unavailable"
        print("Material Paint inspector:", view.error)
    finally:
        state.depth_mask_set(mask)
        state.depth_test_set(depth)
        state.blend_set(blend)


def _image(uid):
    return next((im for im in bpy.data.images if im.session_uid == uid), None)


def unpair(view):
    """Release only the editor and temporary image owned by this inspection."""
    if view.editor:
        pointer, uid, mode, shown = view.editor
        for screen in bpy.data.screens:
            for area in screen.areas:
                space = area.spaces.active
                if space.as_pointer() != pointer:
                    continue
                if not space.image or space.image.session_uid == shown:
                    space.image = _image(uid)
                    space.mode = mode
                    area.tag_redraw()
        view.editor = None
    if view.temporary:
        image = _image(view.temporary)
        if image and not image.users:
            bpy.data.images.remove(image)
        view.temporary = 0


def preview_name(stack, channel):
    kind, _, key = channel.partition(':')
    if kind == 'bake':
        return key.replace('_', ' ').title()
    effect = next((e for e in stack.active.effects if e.uid == key), None)
    if effect and kind == 'crease':
        from .material_generators import GENERATORS
        return GENERATORS[effect.generator].maps[0].title() + " Preview"
    return (effect.name if effect else "Combined Mask") + " Preview"


def pair(view, stack, channel, data):
    from .material_bake import _editor
    import numpy as np
    area = _editor(bpy.context)
    if not area:
        return
    space = area.spaces.active
    pointer = space.as_pointer()
    if view.editor and view.editor[0] != pointer:
        unpair(view)
    if channel.startswith('bake:'):
        image = stack.maps[channel.partition(':')[2]].image
    else:
        image = _image(view.temporary)
        if not image:
            image = bpy.data.images.new("Mask Preview", len(data), len(data), alpha=True, float_buffer=True)
            image.colorspace_settings.name = 'Non-Color'
            image.alpha_mode = 'CHANNEL_PACKED'
            view.temporary = image.session_uid
        name = preview_name(stack, channel)
        if not image.name.startswith(name[:55]):
            image.name = name
        if image.size[0] != len(data):
            image.scale(len(data), len(data))
        current = np.empty(data.size, np.float32)
        image.pixels.foreach_get(current)
        if not np.array_equal(current, data.ravel()):
            image.pixels.foreach_set(data.ravel())
            image.update()
    if not view.editor:
        view.editor = (pointer, space.image.session_uid if space.image else 0, space.mode, 0)
    view.editor = (*view.editor[:3], image.session_uid)
    if space.mode != 'VIEW':
        space.mode = 'VIEW'
    if space.image != image:
        space.image = image
    area.tag_redraw()


def viewport_pixels(data, channel, coverage):
    """Filter a private copy across UV borders. Keep the editor and export pixels exact."""
    from .material_bake_tiles import extend_islands
    step = 1 << max(0, (len(data)-1).bit_length()-10)
    pixels = data[::step, ::step].copy()
    if channel.startswith(('crease:', 'bake:')):
        extend_islands(pixels, pixels[..., 3] > 0)
        # The unlit 3D inspector already has the mesh silhouette. Alpha tracks UV
        # occupancy here and must not mix in the transparency checkerboard.
        pixels[..., 3] = 1
    elif coverage:
        extend_islands(pixels, coverage[0][::step, ::step])
    return pixels


def update(view, obj, channel):
    key = target(obj)
    if not key:
        raise ValueError("Select an editable paint stack and its bound UV map")
    stack = obj.active_material.paint_stack
    paired = channel.startswith(('crease:', 'bake:', 'effect:')) or channel == 'MASK'
    coverage = [] if paired else None
    data = preview(stack, channel, key[-1], full=paired, coverage=coverage)
    if paired:
        pair(view, stack, channel, data)
        data = viewport_pixels(data, channel, coverage)
    else:
        unpair(view)
    view.channel, view.target = channel, key
    view.pixels = data
    view.texture = view.batch = None
    view.error = ""


def refresh():
    ctx = bpy.context
    for win in ctx.window_manager.windows:
        if not win.workspace.get("gu_material_paint"):
            continue
        with ctx.temp_override(window=win):
            for area in win.screen.areas:
                if area.type != 'VIEW_3D':
                    continue
                view = _views.get(area.spaces.active.as_pointer())
                if view and view.channel != 'MATERIAL':
                    try:
                        if view.editor and target(ctx.object) != view.target:
                            raise ValueError("Paint target changed")
                        update(view, ctx.object, view.channel)
                    except (ValueError, RuntimeError, MemoryError) as ex:
                        if view.editor or view.channel.startswith(('crease:', 'bake:', 'effect:')):
                            unpair(view)
                            from . import material_workspace
                            material_workspace.changed()
                            # The effect or its layer may have been removed during inspection.
                            display(view, area.spaces.active.overlay, False)
                            view.channel, view.pixels, view.texture, view.batch = 'MATERIAL', None, None, None
                        else:
                            view.error = str(ex) or "Insufficient memory for preview"
                    area.tag_redraw()


def schedule():
    if not bpy.app.timers.is_registered(refresh):
        bpy.app.timers.register(refresh, first_interval=.12)


@bpy.app.handlers.persistent
def changed(_scene, graph):
    if not any(view.channel != 'MATERIAL' for view in _views.values()):
        return
    if any(graph.id_type_updated(kind) for kind in ('MATERIAL', 'IMAGE', 'MESH', 'OBJECT')):
        schedule()


@bpy.app.handlers.persistent
def clear(_unused):
    _views.clear()
    _suspended.clear()
    if bpy.app.timers.is_registered(refresh):
        bpy.app.timers.unregister(refresh)


def spaces():
    if _views:
        # On shutdown Blender restricts access to file data before unregistering
        # startup modules. There are no editable workspaces left to restore then.
        for screen in getattr(bpy.data, 'screens', ()):
            for area in screen.areas:
                for space in area.spaces:
                    if space.type == 'VIEW_3D' and (view := _views.get(space.as_pointer())):
                        yield space, view


@bpy.app.handlers.persistent
def suspend(_unused):
    """Keep transient inspector lighting and overlay settings out of saved workspaces."""
    for space, view in spaces():
        key = space.as_pointer()
        if key in _suspended:
            continue
        unpair(view)
        lighting = snapshot(space.shading) if view.light else None
        _suspended[key] = (lighting, view.guides is not None)
        display(view, space.overlay, False)
        restore(space.shading, view.light)


@bpy.app.handlers.persistent
def resume(_unused):
    for space, view in spaces():
        prior = _suspended.get(space.as_pointer())
        if prior:
            lighting, show = prior
            restore(space.shading, lighting)
            display(view, space.overlay, show)
    _suspended.clear()
    if _views:
        schedule()


def listen(enable):
    global _handle
    if bpy.app.background:
        return
    handlers = bpy.app.handlers
    callbacks = ((handlers.depsgraph_update_post, changed), (handlers.load_pre, clear),
                 (handlers.save_pre, suspend), (handlers.save_post, resume), (handlers.save_post_fail, resume))
    if enable:
        if _handle is None:
            _handle = bpy.types.SpaceView3D.draw_handler_add(draw, (), 'WINDOW', 'POST_VIEW')
            for group, callback in callbacks:
                group.append(callback)
    elif _handle is not None:
        suspend(None)
        clear(None)
        bpy.types.SpaceView3D.draw_handler_remove(_handle, 'WINDOW')
        _handle = None
        for group, callback in callbacks:
            if callback in group:
                group.remove(callback)


def snapshot(shading):
    original = shading.type
    shading.type = 'MATERIAL'
    return original, {prop: getattr(shading, prop) for prop in LIGHT}


def neutral(shading):
    saved = snapshot(shading)
    try:
        shading.use_scene_world = shading.use_scene_lights = False
        shading.studio_light = 'studio.exr'
        shading.studiolight_intensity = 1.
        shading.studiolight_background_alpha = 0.
        shading.studiolight_rotate_z = 0.
        shading.use_studiolight_view_rotation = False
    except (TypeError, ValueError):
        restore(shading, saved)
        raise ValueError("Install the standard studio.exr environment")
    return saved


def restore(shading, prior):
    if prior:
        original, saved = prior
        shading.type = 'MATERIAL'
        try:
            for prop, value in saved.items():
                try:
                    setattr(shading, prop, value)
                except TypeError:
                    # A temporary studio environment may have been removed during inspection.
                    if prop != 'studio_light':
                        raise
        finally:
            shading.type = original


def display(view, overlay, enable):
    # POST_VIEW draws into the overlay framebuffer, which is hidden in a clean paint viewport.
    if enable and not overlay.show_overlays:
        if view.guides is None:
            view.guides = {prop: getattr(overlay, prop) for prop in GUIDES}
        for prop in GUIDES:
            setattr(overlay, prop, False)
        overlay.show_overlays = True
    elif not enable and view.guides is not None:
        overlay.show_overlays = False
        for prop, value in view.guides.items():
            setattr(overlay, prop, value)
        view.guides = None


class MATERIAL_OT_paint_view(bpy.types.Operator):
    """Isolate a channel on the active tile, with no change to materials or renders"""
    bl_idname = "material.paint_view"
    bl_label = "Inspect Paint View"
    bl_property = "mode"

    mode: EnumProperty(items=CHANNELS + [
        ('EXTRA', "Additional Channels", "Choose another enabled material output"),
        ('LIGHT', "Neutral Lighting", "Temporarily use the studio environment"),
        ('RESTORE', "Restore View", "Return to the previous lighting and shaded surface"),
    ], options={'SKIP_SAVE'})
    output: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def description(cls, _context, properties):
        return next((help_text for key, _, help_text in CHANNELS if properties.mode == key), cls.__doc__)

    @classmethod
    def poll(cls, context):
        return (context.area and context.area.type == 'VIEW_3D' and
                bool(context.workspace.get("gu_material_paint")))

    def invoke(self, context, _event):
        if self.properties.is_property_set("mode"):
            return self.execute(context)
        context.window_manager.invoke_search_popup(self)
        return {'INTERFACE'}

    def execute(self, context):
        space = context.space_data
        key = space.as_pointer()
        view = _views.get(key) or View()
        try:
            if self.mode == 'EXTRA' and not self.output:
                return bpy.ops.wm.call_menu(name="MATERIAL_MT_extra_view")
            if self.mode in {'RESTORE', 'MATERIAL'}:
                unpair(view)
            if self.mode == 'RESTORE':
                display(view, space.overlay, False)
                restore(space.shading, view.light)
                _views.pop(key, None)
                context.area.tag_redraw()
                return {'FINISHED'}
            if self.mode == 'LIGHT':
                if view.light:
                    restore(space.shading, view.light)
                    view.light = None
                else:
                    view.light = neutral(space.shading)
            elif self.mode == 'MATERIAL':
                display(view, space.overlay, False)
                view = View(checks=view.checks, light=view.light)
            else:
                update(view, context.object, self.output if self.mode == 'EXTRA' else self.mode)
                display(view, space.overlay, True)
        except (ValueError, RuntimeError, TypeError, MemoryError) as ex:
            self.report({'WARNING'}, str(ex) or "Insufficient memory for preview")
            return {'CANCELLED'}
        _views[key] = view
        context.area.tag_redraw()
        return {'FINISHED'}


def crease_view(context):
    from .material_workspace import active, area_of
    if active(context):
        area = area_of(context.screen, 'VIEW_3D')
        if area:
            view = _views.get(area.spaces.active.as_pointer())
            return area, view.channel if view else 'MATERIAL'
    return None, None


def toggle_map(context, channel):
    area, current = crease_view(context)
    if not area:
        return {'CANCELLED'}
    with context.temp_override(area=area, region=next(r for r in area.regions if r.type == 'WINDOW')):
        return bpy.ops.material.paint_view(mode='MATERIAL' if current == channel else 'EXTRA', output=channel)


class MATERIAL_OT_inspect_crease(bpy.types.Operator):
    """Show the raw map in the viewport and unpinned Image Editor. Click again to return to the material"""
    bl_idname = "material.inspect_crease"
    bl_label = "Inspect Generator Map"
    bl_options = {'INTERNAL'}
    uid: StringProperty(options={'SKIP_SAVE'})

    def execute(self, context):
        return toggle_map(context, 'crease:' + self.uid)


class MATERIAL_OT_paint_checks(bpy.types.Operator):
    """Set the number of checker squares per UV tile"""
    bl_idname = "material.paint_checks"
    bl_label = "Checker Scale"
    count: EnumProperty(items=[(str(n), str(n), "") for n in (8, 16, 32, 64)])

    @classmethod
    def poll(cls, context):
        return MATERIAL_OT_paint_view.poll(context)

    def execute(self, context):
        _views.setdefault(context.space_data.as_pointer(), View()).checks = int(self.count)
        context.area.tag_redraw()
        return {'FINISHED'}


def other_outputs(obj):
    from .material_channels import descriptors
    try:
        outputs = descriptors(obj.active_material.paint_stack) if target(obj) else {}
    except ValueError:
        return {}
    return {role: item.label for role, item in outputs.items() if role not in LABELS}


class MATERIAL_MT_extra_view(bpy.types.Menu):
    bl_label = "Additional Channels"

    def draw(self, context):
        outputs = other_outputs(context.object)
        if not outputs:
            self.layout.label(text="Enable a layer output first", icon='INFO')
        for role, title in outputs.items():
            action = self.layout.operator('material.paint_view', text=title, translate=False)
            action.mode, action.output = 'EXTRA', role


class VIEW3D_PT_paint_view(bpy.types.Panel):
    bl_label = "Inspect Paint View"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'HEADER'
    bl_ui_units_x = 13

    def draw(self, context):
        layout = self.layout
        space = context.space_data
        view = _views.get(space.as_pointer()) or View()
        if view.error:
            layout.label(text=view.error, icon='ERROR', translate=False)
        key = target(context.object)
        layer = key and context.object.active_material.paint_stack.active
        mask = layer and ((layer.mask and layer.use_mask) or
                          any(e.enabled and e.target == 'MASK' for e in layer.effects))
        col = layout.column(align=True)
        for channel, title, _ in CHANNELS:
            row = col.row()
            row.enabled = bool(key) or channel == 'MATERIAL'
            if channel in {'MASK', 'OVERLAY'} and not mask:
                row.enabled = False
            row.operator('material.paint_view', text=title, depress=view.channel == channel).mode = channel
        if other_outputs(context.object):
            col.menu('MATERIAL_MT_extra_view')
        if not key:
            layout.label(text="Select a paint stack", icon='INFO')
        elif context.object.active_material.paint_stack.tile_count > 1:
            layout.label(text=f"Active tile · {key[-1]}", icon='UV')
        layout.label(text="Checker Scale")
        row = layout.row(align=True)
        for n in (8, 16, 32, 64):
            row.operator('material.paint_checks', text=str(n), depress=view.checks == n).count = str(n)
        layout.separator()
        layout.operator('material.paint_view', text="Neutral Lighting", icon='LIGHT_SUN',
                        depress=bool(view.light)).mode = 'LIGHT'
        if view.light and space.shading.type == 'MATERIAL':
            layout.prop(space.shading, "studiolight_rotate_z", text="Rotation")
        if view.light or view.channel != 'MATERIAL':
            layout.operator('material.paint_view', text="Restore View", icon='LOOP_BACK').mode = 'RESTORE'


def header(row, space):
    view = _views.get(space.as_pointer())
    text = "Inspect"
    if view and view.channel != 'MATERIAL':
        if view.channel.startswith(('crease:', 'effect:')) and getattr(bpy.context.object, "active_material", None):
            text = preview_name(bpy.context.object.active_material.paint_stack, view.channel)
        elif view.channel.startswith('bake:'):
            text = view.channel[5:].replace('_', ' ').title()
        else:
            text = LABELS.get(view.channel) or other_outputs(bpy.context.object).get(view.channel, "Output")
    row.popover(panel="VIEW3D_PT_paint_view", text=text, icon='ERROR' if view and view.error else 'SHADING_TEXTURE')
    if view and (view.light or view.channel != 'MATERIAL'):
        row.operator("material.paint_view", text="", icon='LOOP_BACK').mode = 'RESTORE'


classes = (MATERIAL_OT_paint_view, MATERIAL_OT_inspect_crease, MATERIAL_OT_paint_checks,
           MATERIAL_MT_extra_view, VIEW3D_PT_paint_view)
