# SPDX-License-Identifier: GPL-2.0-or-later
"""Material graph instances. Generated images are independent of coverage and painted masks."""
import bpy
import numpy as np
from bpy.props import EnumProperty, IntProperty, StringProperty
from . import material_graph as graph, material_parameters as controls

KINDS = [('material', "Material", "Insert all channels above the active layer"),
         ('fill', "Fill", "Insert one chosen output"),
         ('mask', "Mask", "Multiply the active layer by a generated mask"),
         ('filter', "Filter", "Process the visible base color up to the active layer"),
         ('brush', "Brush Alpha", "Equip a local Draw brush in Texture Paint")]
AUTO_MAPS = {'AO', 'POSITION', 'NORMAL', 'CURVATURE', 'CAVITY', 'COVERAGE'}


def active_tile(stack):
    from .paint_stack import layer_canvas, tile_numbers
    if not stack:
        return 1001
    image = layer_canvas(stack.active) if stack.active else None
    if image and image.source == 'TILED':
        return image.tiles.active.number
    return next(iter(tile_numbers(stack)), 1001)


def maps_for(context, stack, roles, *, bake=False, tile=None):
    from . import material_recipe, paint_maps
    if not roles:
        return {}
    if not stack:
        raise ValueError("Select a painted mesh for " + ", ".join(sorted(roles)))
    if bake and roles & AUTO_MAPS:
        from .paint_stack import tile_numbers
        if tuple(tile_numbers(stack)) == (1001,):
            material_recipe.bind_maps(context, stack, sorted(roles & AUTO_MAPS))
        else:
            from .material_bake import bake_roles
            bake_roles(context, sorted(roles & AUTO_MAPS))
    tile = tile or active_tile(stack)
    return {role: paint_maps.map_values(stack, role, tile) for role in roles}


def source_image(stack, index, tile=None):
    from . import material_eval as ev
    if not stack or index < 1:
        raise ValueError("Add a base color layer below the filter")
    data = ev._Inputs(stack, stack.source_object, tile or active_tile(stack))
    data.layers = data.layers[:index]
    color, alpha = ev._evaluate(data, 'color', None, 0, None)
    if not np.any(alpha):
        raise ValueError("Paint a visible base color before filtering")
    return np.concatenate((color / np.maximum(alpha, 1.e-8), alpha), axis=-1)


def channels(result):
    fields = {}
    for key, value in result.items():
        for name, field in (value.items() if isinstance(value, dict) else [(key, value)]):
            if name in fields:
                raise ValueError("Duplicate material channel " + name)
            fields[name] = field
    return fields


def _mask(fields, channel):
    key = channel or next((k for k in ('mask', 'height', 'opacity') if k in fields), None)
    if key not in fields or fields[key].shape[2] != 1:
        raise ValueError("Choose a scalar mask or height output")
    return np.clip(fields[key], 0, 1)


def _brush(context, name, mask):
    from .material_shelf_io import equip_image
    image = bpy.data.images.new(name, mask.shape[1], mask.shape[0], float_buffer=True, alpha=True)
    image.colorspace_settings.name = 'Non-Color'
    rgba = np.ones((*mask.shape[:2], 4), np.float32)
    rgba[..., :3] = mask
    image.pixels.foreach_set(rgba.ravel())
    image.update()
    image.pack()
    equip_image(context, image, {'title': name, 'kind': 'alpha'})
    return context.tool_settings.image_paint.brush


def _write(stack, images, tile, fields, kind, channel):
    from . import material_channels, material_flatten as flat, material_stack_v2 as v2, paint_stack

    def write(role, data, alpha):
        if role not in images:
            image = paint_stack.new_canvas(stack, "Graph · " + role.title(), floating=True)
            image.alpha_mode = 'CHANNEL_PACKED'
            images[role] = image
        flat.write(stack, images[role], tile, data, alpha, premultiplied=False)

    if kind == 'mask':
        write('mask', 1., _mask(fields, channel))
        return
    if kind == 'filter':
        if 'color' not in fields:
            raise ValueError("Filters need a color output")
        fields = {'color': fields['color']}
    if kind == 'fill':
        key = channel or next((k for k in v2.ROLES if k in fields), None)
        if key not in fields:
            raise ValueError("Choose the channel to fill")
        fields = {key: fields[key]}
    available = {**v2.CHANNELS, **material_channels.BUILTIN}
    fields = {k: v for k, v in fields.items() if k in available}
    if not fields:
        raise ValueError("Name a paint channel such as color, roughness, metallic, height or normal")
    for role, field in fields.items():
        if field.shape[2] not in ((3, 4) if available[role].components == 3 else (1,)):
            raise ValueError(f"{role} needs {available[role].components} component(s)")
    alpha = fields['color'][..., 3:] if 'color' in fields and fields['color'].shape[-1] == 4 else 1.
    for key in v2.ROLES:
        write(key, fields[key][..., :3] if key in fields else 0., alpha if key == 'color' and key in fields else float(key in fields))
    write("signal", alpha, alpha)
    for role in material_channels.BUILTIN:
        if role in fields:
            write(role, fields[role][..., :3], 1.)


def _connect(layer, images, create):
    from . import material_channels, material_flatten as flat
    for role in material_channels.BUILTIN:
        if role in images:
            item = layer.material_outputs.get(role) or material_channels.add_output(layer, role)
            item.source = 'IMAGE'
            item.image = images.pop(role)
    if create:
        flat.connect(layer, images)
    else:
        for node in layer.id_data.node_tree.nodes:
            role = node.get('paint_role', '')
            if node.get('paint_uid') == layer.uid and role.startswith("raster_") and role[7:] in images:
                node.image = images[role[7:]]


def _install(context, stack, tree, kind, overrides, channel, layer=None, mask_effect=None):
    from . import material_recipe as recipe, material_stack_v2 as v2, paint_stack
    size = stack.resolution
    roles = graph.required_maps(tree)
    if kind == 'mask':
        layer = layer or stack.active
        if not layer or layer.locked:
            raise ValueError("Select an unlocked paint layer to mask")
    index = stack.layers[:].index(layer) if layer else stack.active_index + 1
    # Stage each physical tile in the same Blender image. Never bind a partially evaluated graph.
    images = {}
    try:
        for i, tile in enumerate(paint_stack.tile_numbers(stack)):
            maps = maps_for(context, stack, roles, bake=i == 0, tile=tile)
            source = source_image(stack, index, tile) if kind == 'filter' else None
            fields = channels(graph.evaluate(tree, size, size, maps=maps, overrides=overrides, source=source))
            _write(stack, images, tile, fields, kind, channel)
            del fields
        for image in images.values():
            image.update()
            image.pack()
    except Exception:
        for image in images.values():
            if not image.users:
                bpy.data.images.remove(image)
        raise
    if kind == 'mask':
        owner = mask_effect or v2.add_effect(layer, tree.name, kind="GRAPH")
        owner.frozen = images['mask']
        recipe.sync_effects(layer)
    else:
        create = layer is None
        if create:
            layer = recipe.insert_layer(stack.id_data, tree.name, fill=False)
            pixels = np.ones(size*size*4, np.float32)
            for tile in paint_stack.tile_numbers(stack):
                paint_stack.tile_buffer(layer.coverage, tile).pixels.foreach_set(pixels)
            layer.coverage.update()
            layer.coverage.pack()
        _connect(layer, images, create)
        owner = layer
    if 'graph_source' not in owner:
        owner['graph_source'] = tree
        owner['graph_kind'] = kind
        owner['graph_channel'] = channel
        for p in controls.parameters(tree):
            owner[p.uid] = float(controls.checked(p, overrides.get(p.uid, p.value)))
            owner.id_properties_ui(p.uid).update(min=p.minimum, max=p.maximum, default=p.default,
                                                 description=p.description)
    return layer


def native_layer(stack):
    entry = stack.entries.get(stack.active_uid)
    while entry and entry.kind != 'LAYER':
        entry = stack.entries.get(entry.parent_uid)
    return entry


def native_instance(stack, layer, effect=""):
    if effect:
        return next((e.image for e in stack.entries if e.parent_uid == effect and e.kind == 'TARGET'), None)
    if not layer or layer.role != 'DESIGNER':
        return None
    raster = next((e for e in stack.entries if e.parent_uid == layer.uid and e.role == 'RASTER'), None)
    if raster:
        return next((e.image for e in stack.entries if e.parent_uid == raster.uid and e.role == 'signal'), None)


def native_filter_input(layer, tile):
    from uuid import uuid4
    name = "Filter Input " + uuid4().hex
    result = bpy.ops.paint.native_evaluate('EXEC_DEFAULT', False, graph_input=True, output=name,
                                           channel='color', tile=tile, before_uid=layer.uid if layer else '')
    if result != {'FINISHED'}:
        raise ValueError("Select an editable native paint material")
    image = bpy.data.images[name]
    try:
        return graph.pixels(image)
    finally:
        bpy.data.images.remove(image)


def native_maps(stack, roles, tile):
    """Snapshot one tile from the material's packed, explicitly bound mesh bakes."""
    from .paint_stack import tile_buffer
    groups = {item.uid for item in stack.entries if item.kind == 'GROUP' and item.role == 'GRAPH_MAPS'}
    inputs = {item.role: item for item in stack.entries
              if item.kind == 'TARGET' and item.parent_uid in groups}
    result = {}
    for role in roles:
        item = inputs.get(role)
        image = item.image if item and not item.hidden else None
        if (not image or not image.is_float or image.is_dirty or image.is_missing or
                len(image.packed_files) != len(image.tiles)):
            raise ValueError(f"Bind a current packed {role} map for tile {tile}")
        source = tile_buffer(image, tile)
        if source.size[:] != (stack.resolution, stack.resolution) or source.channels != 4:
            raise ValueError(f"Rebake {role} on tile {tile} at {stack.resolution} px")
        data = np.empty((stack.resolution, stack.resolution, 4), dtype=np.float32)
        source.pixels.foreach_get(data.ravel())
        if not np.isfinite(data).all():
            raise ValueError(f"Invalid {role} values on tile {tile}")
        result[role] = data
    return result


def install_native(context, tree, stack, kind, overrides, channel, layer=None, effect=""):
    """Stage outputs away from visible paint, then commit a single native edit."""
    from types import SimpleNamespace
    from . import material_channels, material_stack_v2 as v2
    if kind not in {'material', 'fill', 'mask', 'filter'}:
        raise ValueError("Choose a material, filter, mask or channel fill for this native layer")
    mask = kind == 'mask'
    if mask:
        layer = layer or native_layer(stack)
        if not layer or layer.locked:
            raise ValueError("Select an unlocked paint layer to mask")
    numbers = sorted({t.number for e in stack.entries if e.image and e.image.source == 'TILED'
                      for t in e.image.tiles}) or [1001]
    size = stack.resolution
    plan = graph.Plan(tree)
    inputs = plan.roles
    # Channel fills may select a member of an output bundle by its flattened name.
    selected = channel if kind == 'fill' and channel in plan.sinks else None
    input_bytes = size*size*16*len(inputs)
    if input_bytes + size*size*len(numbers)*(16 if mask else 84) > 1024**3:
        raise ValueError("Generated fields exceed the 1 GiB material budget")
    layout = SimpleNamespace(tiles=[SimpleNamespace(number=n) for n in numbers],
                             version=2, layers=[], resolution=size)
    active = context.object.active_material
    images = {}
    try:
        for tile in numbers:
            source = native_filter_input(layer, tile) if kind == 'filter' else None
            fields = channels(graph.evaluate(tree, size, size, overrides=overrides, source=source,
                                             maps=native_maps(stack, inputs, tile),
                                             outputs=selected))
            extra = (fields.keys() & material_channels.BUILTIN.keys()) if kind in {'fill', 'material'} else set()
            if input_bytes + size*size*len(numbers)*(84 + 16*len(extra)) > 1024**3 and not mask:
                raise ValueError("Generated fields exceed the 1 GiB material budget")
            if kind == 'material' and fields.keys() - set(v2.ROLES) - extra:
                raise ValueError("Select an individual standard channel for this graph")
            _write(layout, images, tile, fields, kind, channel)
        roles = ('mask',) if mask else ('color', 'roughness', 'metallic', 'height', 'signal')
        if set(images) - extra != set(roles):
            raise ValueError("Use color, roughness, metallic or height on this layer")
        for image in images.values():
            image.update()
            image.pack()
        for role, image in images.items():
            image['_gu_generated_field'] = 'tangent_normal' if role == 'normal' else role
        owner = images[roles[-1]]
        owner['graph_source'] = tree
        owner['graph_kind'] = kind
        owner['graph_channel'] = channel
        for p in controls.parameters(tree):
            owner[p.uid] = float(controls.checked(p, overrides.get(p.uid, p.value)))
            owner.id_properties_ui(p.uid).update(min=p.minimum, max=p.maximum, default=p.default,
                                                 description=p.description)
        if active != context.object.active_material:
            raise ValueError("Restore the selected native material")
        ids = ([0]*4 if mask else []) + [images[k].session_uid for k in roles]
        result = bpy.ops.paint.native_layer('EXEC_DEFAULT', False, action='GRAPH_MASK' if mask else 'GRAPH',
                                            name=tree.name, uid=layer.uid if layer else '',
                                            source_uid=effect, graph_images=ids,
                                            graph_outputs=[images[k].session_uid if k in images else 0
                                                           for k in material_channels.BUILTIN])
        if result != {'FINISHED'}:
            raise ValueError("Select an editable native paint material")
        return layer or native_layer(stack)
    except Exception:
        for image in images.values():
            if not image.users:
                bpy.data.images.remove(image)
        raise


def regenerate_native(context, stack, effect=""):
    layer = native_layer(stack)
    owner = native_instance(stack, layer, effect)
    tree = owner.get('graph_source') if owner else None
    if not tree or getattr(tree, 'bl_idname', None) != 'MaterialDesignerTree' or (
            (owner.get('graph_kind') == 'mask') != bool(effect)):
        raise ValueError("Restore the original Designer graph")
    # Match by stable identity. A same-named replacement cannot own the
    # removed control's saved value. Keep the last generated revision intact.
    stored = {key: owner[key] for key in owner.keys()
              if len(key) == 32 and all(c in '0123456789abcdef' for c in key)}
    overrides, removed = controls.migrate(tree, stored)
    if removed:
        raise ValueError("Restore the missing graph controls before regenerating")
    return install_native(context, tree, stack, owner.get('graph_kind'), overrides,
                          owner.get('graph_channel', ''), layer, effect)


def apply(context, tree, *, kind='material', insert=True, resolution=1024, overrides=None, channel=""):
    from . import material_recipe as recipe
    if kind not in {i[0] for i in KINDS}:
        raise ValueError("Unknown material graph use")
    mat = context.object.active_material if context.object else None
    if insert and mat and mat.native_paint.version and kind != 'brush':
        return install_native(context, tree, mat.native_paint, kind, overrides or {}, channel)
    if kind == 'brush':
        brush = context.tool_settings.image_paint.brush
        if getattr(context.object, 'mode', '') != 'TEXTURE_PAINT' or not brush or brush.image_brush_type != 'DRAW':
            raise ValueError("Activate a Draw brush in Texture Paint")
        mat = context.object.active_material
        maps = maps_for(context, mat.paint_stack if mat else None, graph.required_maps(tree))
        fields = channels(graph.evaluate(tree, resolution, resolution, overrides=overrides, maps=maps))
        return _brush(context, tree.name, _mask(fields, channel))
    with recipe.destination(context, tree.name, insert, resolution, tiled=True) as mat:
        layer = _install(context, mat.paint_stack, tree, kind, overrides or {}, channel)
    return layer


def refresh(context, layer, effect=None):
    owner = effect or layer
    tree = owner.get('graph_source')
    if not tree:
        raise ValueError("Restore the graph source first")
    overrides = {p.uid: owner[p.uid] for p in controls.parameters(tree) if p.uid in owner}
    return _install(context, layer.id_data.paint_stack, tree, owner['graph_kind'], overrides,
                    owner['graph_channel'], layer, effect)


from .material_sources import _MAPS


class MATERIAL_OT_bind_native_map(bpy.types.Operator):
    """Use a packed float image for shading and Designer. Refresh existing graphs to use this bake"""
    bl_idname = "material.bind_native_map"
    bl_label = "Bind Mesh Map"
    bl_options = {'UNDO'}

    role: EnumProperty(name="Map", items=[(name, name.replace('_', ' ').title(), "") for name in _MAPS])
    image: StringProperty(name="Image")

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def draw(self, context):
        self.layout.prop(self, "role")
        self.layout.prop_search(self, "image", bpy.data, "images")
        self.layout.label(text="Use a packed float image with Channel Packed alpha.")
        self.layout.label(text="Refresh existing graphs to use this bake.")

    def execute(self, context):
        image = bpy.data.images.get(self.image)
        if not image:
            self.report({'WARNING'}, "Choose a mesh map image")
            return {'CANCELLED'}
        try:
            return bpy.ops.paint.native_layer('EXEC_DEFAULT', False, action='BIND_MAP',
                                              channel=self.role, map_image_uid=image.session_uid)
        except RuntimeError as error:
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}


class MATERIAL_OT_use_graph(bpy.types.Operator):
    """Apply the graph to the selected mesh or active brush"""
    bl_idname = "material.use_graph"
    bl_label = "Use Graph"
    bl_options = {'UNDO'}
    kind: EnumProperty(items=KINDS)
    resolution: IntProperty(default=1024, min=32, max=8192)
    channel: StringProperty()

    def execute(self, context):
        from .material_designer import active
        tree = active(context)
        try:
            if not tree:
                raise ValueError("Select a material graph")
            if context.area and context.area.type == 'PROPERTIES':
                with context.temp_override(object=context.view_layer.objects.active):
                    apply(context, tree, kind=self.kind, resolution=self.resolution, channel=self.channel)
            else:
                apply(context, tree, kind=self.kind, resolution=self.resolution, channel=self.channel)
        except (RuntimeError, ValueError, MemoryError) as error:
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}


class MATERIAL_OT_refresh_graph(bpy.types.Operator):
    """Rebuild the generated channels, keeping coverage, strokes and layer effects"""
    bl_idname = "material.refresh_graph"
    bl_label = "Regenerate"
    bl_options = {'UNDO'}
    effect: StringProperty()

    def execute(self, context):
        try:
            from .material_recipe import target
            mat = context.object.active_material if context.object else None
            if mat and mat.native_paint.version:
                regenerate_native(context, mat.native_paint, self.effect)
                return {'FINISHED'}
            layer = target(context).active_material.paint_stack.active
            effect = next((e for e in layer.effects if e.uid == self.effect), None)
            if self.effect and not effect:
                raise ValueError("Reselect the graph mask")
            refresh(context, layer, effect)
        except (RuntimeError, ValueError, MemoryError) as error:
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}


def draw_instance(layout, owner, effect=""):
    tree = owner.get('graph_source')
    if not tree:
        return
    box = layout.box()
    box.operator("material.designer_workspace", text=tree.name, icon='NODETREE').graph = tree.name
    overrides = {p.uid: owner[p.uid] for p in controls.parameters(tree) if p.uid in owner}
    for p in controls.parameters(tree):
        if p.uid in overrides and controls.visible(tree, p, overrides):
            box.prop(owner, '["' + p.uid + '"]', text=p.name)
    box.operator("material.refresh_graph", icon='FILE_REFRESH').effect = effect


class NODE_PT_material_paint(bpy.types.Panel):
    bl_label = "Use in Paint"
    bl_space_type = 'NODE_EDITOR'
    bl_region_type = 'UI'
    bl_category = "Designer"
    bl_order = 15

    @classmethod
    def poll(cls, context):
        return context.space_data.tree_type == 'MaterialDesignerTree' and context.space_data.edit_tree

    def draw(self, context):
        layout = self.layout
        from .material_designer import active
        tree = active(context)
        try:
            fields = graph.outputs(tree)
        except ValueError as error:
            layout.label(text=str(error), icon='ERROR')
            return
        obj = context.view_layer.objects.active
        if not obj or obj.type != 'MESH' or not obj.data.uv_layers.active:
            layout.label(text="Select a mesh with UVs", icon='INFO')
            return
        layout.label(text=obj.name, icon='MESH_DATA')
        from .material_templates import _uses_source
        try:
            filtered = _uses_source(graph.Plan(tree))
        except ValueError as error:
            layout.label(text=str(error), icon='ERROR')
            return
        stack = obj.active_material.paint_stack if obj.active_material else None
        native = obj.active_material.native_paint if obj.active_material else None
        has_layer = native_layer(native) if native and native.version else stack and stack.active
        if filtered:
            if 'color' not in fields:
                layout.label(text="Connect a Color output", icon='ERROR')
            elif has_layer:
                layout.operator("material.use_graph", text="Apply Filter", icon='IMAGE_DATA').kind = 'filter'
            else:
                layout.label(text="Add a base color layer first", icon='INFO')
            return
        fills = [key for key in fields if key in {'color', 'roughness', 'metallic', 'height',
                                                  'ao', 'normal', 'opacity', 'emission'}]
        if len(fills) > 1 or 'MATERIAL' in fields.values():
            layout.operator("material.use_graph", text="Apply Material", icon='MATERIAL').kind = 'material'
        for key in fills:
            op = layout.operator('material.use_graph', text='Fill ' + key.title(), icon='ADD')
            op.kind, op.channel = 'fill', key
        if 'mask' in fields or (not fields.keys() - {'height', 'opacity'}):
            if has_layer:
                layout.operator('material.use_graph', text="Add Mask", icon='MOD_MASK').kind = 'mask'
            else:
                layout.label(text="Select a layer to mask", icon='INFO')
            if obj.mode == 'TEXTURE_PAINT':
                layout.operator('material.use_graph', text="Use Brush Alpha", icon='BRUSH_DATA').kind = 'brush'
            else:
                layout.label(text="Use alphas in Texture Paint", icon='INFO')
        elif not fills and 'MATERIAL' not in fields.values():
            layout.label(text="Name a paint channel", icon='INFO')


classes = (MATERIAL_OT_bind_native_map, MATERIAL_OT_use_graph, MATERIAL_OT_refresh_graph, NODE_PT_material_paint)
