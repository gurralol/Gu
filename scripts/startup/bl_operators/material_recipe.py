# SPDX-License-Identifier: GPL-2.0-or-later
"""Reusable paint groups. Bind mesh inputs at the destination, never in the asset."""
from contextlib import contextmanager
from uuid import uuid4

import bpy
from . import material_stack_v2 as v2

MAPS = ('CURVATURE', 'CAVITY', 'AO')
DEFAULT_COLOR = (.035, .23, .24)


def target(context):
    obj = context.object
    if not obj or obj.type != 'MESH' or not obj.is_editable:
        raise ValueError("Select an editable mesh")
    if not obj.data.uv_layers.active:
        raise ValueError("Unwrap the mesh before applying the material")
    return obj


@contextmanager
def destination(context, name, insert, resolution, *, tiled=False):
    """Build on a separate material so failed bakes never replace the previous stack."""
    from .paint_stack import select_canvas, principled
    obj = target(context)
    old = obj.active_material
    count = len(obj.material_slots)
    old_link = obj.material_slots[obj.active_material_index].link if count else None
    if insert and old and old.native_paint.version:
        raise ValueError("This legacy recipe cannot be inserted into a native paint stack")
    existing = insert and old and old.paint_stack.version
    if existing and not tiled and v2.tile_ids(old.paint_stack) != (1001,):
        raise ValueError("Mesh-aware materials currently require a single UV tile")
    if not 32 <= resolution <= 8192:
        raise ValueError("Choose a resolution from 32 to 8192")
    if old and old.node_tree and any(n.get("material_preview") for n in old.node_tree.nodes):
        raise ValueError("Return to Live Material before applying a recipe")
    mat = None
    originals = {item.session_uid for collection in (bpy.data.node_groups, bpy.data.images)
                 for item in collection}
    try:
        if existing:
            mat = v2.local_copy(context, old)
        else:
            mat = bpy.data.materials.new(name)
            v2.assign_material(obj, mat)
            context.view_layer.update()
            stack = mat.paint_stack
            stack.original = old
            stack.resolution = resolution
            v2.bind(stack, obj)
            stack.uid = uuid4().hex
            stack.version = 2
            stack.export_preset = 'ORM'
        if not principled(mat):
            raise ValueError("Return to the original Principled material before inserting")
        yield mat
        context.view_layer.update()
        select_canvas(mat)
    except Exception:
        if count:
            slot = obj.material_slots[obj.active_material_index]
            slot.link = old_link
            if slot.material != old:
                slot.material = old
        elif len(obj.material_slots) == 1:
            obj.data.materials.clear()
        if mat and not mat.users:
            bpy.data.materials.remove(mat)
        for collection in (bpy.data.node_groups, bpy.data.images):
            for item in list(collection):
                if item.session_uid not in originals and not item.users:
                    collection.remove(item)
        raise


def insert_layer(mat, name, *, group='', role='', fill=True, paint_rgb=False):
    from .paint_stack import append_layer, principled, reorder_layers
    stack = mat.paint_stack
    index = stack.active_index + 1 if stack.layers else 0
    append_layer(mat, principled(mat), paint_rgb=paint_rgb)
    if stack.active_index != index and not reorder_layers(mat, stack.active_index, index):
        raise ValueError("Restore the managed paint links before inserting a layer")
    layer = stack.active
    layer.name = name
    layer.coverage.name = name + (" Base Color" if paint_rgb else " Coverage")
    layer.recipe_role = role
    layer.fill = fill
    layer.group = group
    return layer


def new_group(stack, name, *, color=DEFAULT_COLOR, wear=.39, dirt=.35, scale=48., seed=7):
    title = name
    number = 1
    while title in stack.groups:
        number += 1
        title = f"{name} {number}"
    group = stack.groups.add()
    group.name = title
    group.uid = uuid4().hex
    group.color, group.wear, group.dirt = color, wear, dirt
    group.scale, group.seed = scale, seed
    return group


def bind_maps(context, stack, roles=MAPS, *, force=False):
    """Evaluate target once. Install maps together only after the last requested bake succeeds."""
    from .paint_maps import CREASE_SIGNATURES, fingerprint, packed_map, rasterize
    obj = target(context)
    problem = v2.binding_error(stack, obj)
    if problem:
        raise ValueError(problem)
    if stack.tile_count != 1:
        raise ValueError("Use a single tile for geometry masks")
    slots = {i for i, slot in enumerate(obj.material_slots) if slot.material == stack.id_data}
    context.view_layer.update()
    if not force and any(entry.name in roles and entry.signature.startswith(('MB3/', 'GEN3/'))
                         for entry in stack.maps):
        from .paint_maps import validate_maps
        validate_maps(context)
    evaluated = obj.evaluated_get(context.evaluated_depsgraph_get())
    mesh = evaluated.to_mesh()
    staged = {}
    try:
        key = fingerprint(mesh, slots, stack.resolution)
        for role in roles:
            entry = stack.maps.get(role)
            # A matching mesh fingerprint alone can still identify a legacy vertex bake.
            signature = CREASE_SIGNATURES.get(role, '') + key
            if not force and entry and entry.image and not entry.stale and (
                    entry.signature == signature or entry.signature.startswith(('MB3/', 'GEN3/'))):
                continue
            rgba = rasterize(mesh, slots, stack.resolution, role)
            staged[role] = packed_map(stack.id_data.name + " " + role.title(), rgba), signature
    except Exception:
        for image, _ in staged.values():
            bpy.data.images.remove(image)
        raise
    finally:
        evaluated.to_mesh_clear()
    for role, (image, signature) in staged.items():
        entry = stack.maps.get(role) or stack.maps.add()
        old = entry.image
        entry.name, entry.image, entry.signature, entry.stale = role, image, signature, False
        if old and not old.users and old.get("recipe_bake"):
            bpy.data.images.remove(old)
        image["recipe_bake"] = True
    return bool(staged)


def _restore_texture(texture):
    if texture and "material_full_image" in texture:
        draft = texture.image
        texture.image = texture["material_full_image"]
        del texture["material_full_image"]
        if draft and draft.get("material_draft") and not draft.users:
            bpy.data.images.remove(draft)


def restore_effects(layer):
    tree = layer.id_data.node_tree
    if tree:
        for node in tree.nodes:
            if node.get("paint_uid") == layer.uid and node.get("paint_role") == "effect_texture":
                _restore_texture(node)


def sync_effects(layer, *, alpha=None, preview=False):
    """Materialize only derived mask data. The live shader still reads the original paint."""
    from .paint_stack import layer_node
    from .material_eval import effective_mask
    from .material_channel_paint import sync_weights
    import numpy as np
    mat = layer.id_data
    stack = mat.paint_stack
    tree = mat.node_tree
    nodes = {n.get("paint_role"): n for n in tree.nodes if n.get("paint_uid") == layer.uid}
    weight = nodes.get("effect_weight")
    texture = nodes.get("effect_texture")
    clip = nodes.get("clip")
    if not clip:
        raise ValueError(f"{layer.name}: restore layer nodes before refreshing masks")
    from .material_effects import sync_channels, sync_paint
    if not preview:
        sync_channels(layer, nodes)
    if not layer.effects:
        sync_paint(layer, nodes)
        if weight and texture:
            _restore_texture(texture)
            tree.links.new(weight.inputs[0].links[0].from_socket, clip.inputs[0])
            tree.nodes.remove(weight)
            tree.nodes.remove(texture)
        sync_weights(layer)
        return
    from .paint_stack import new_canvas, tile_numbers, tile_buffer
    numbers = tuple(tile_numbers(stack))
    tiled = numbers != (1001,)
    if tiled:
        preview = False
        alpha = effective_mask(stack, layer, obj=stack.source_object, tile=numbers[0])
    elif alpha is None:
        alpha = effective_mask(stack, layer, obj=stack.source_object, pad_creases=True, live_shader=True)
    size = len(alpha)
    if not preview and size != stack.resolution:
        raise ValueError("A draft mask cannot replace a full-resolution mask")
    if not weight:
        x, y = clip.location
        texture = layer_node(tree, layer, "ShaderNodeTexImage", "effect_texture", (x-680, y+370))
        weight = layer_node(tree, layer, "ShaderNodeMath", "effect_weight", (x-330, y+190))
        weight.operation = 'MULTIPLY'
        tree.links.new(clip.inputs[0].links[0].from_socket, weight.inputs[0])
        tree.links.new(texture.outputs["Alpha"], weight.inputs[1])
        tree.links.new(weight.outputs[0], clip.inputs[0])
    nodes.update(effect_weight=weight, effect_texture=texture)
    sync_paint(layer, nodes)
    sync_weights(layer)
    if not preview:
        _restore_texture(texture)
    image = texture.image
    if preview and not image:
        raise ValueError("Create the full-resolution mask before refining")
    if not image or image.users > 1 or tuple(image.size) != (size, size):
        if preview and "material_full_image" not in texture:
            texture["material_full_image"] = image
        suffix = " · Preview" if preview else " · Effects"
        image = (new_canvas(stack, layer.name + suffix, floating=True) if tiled else
                 bpy.data.images.new(layer.name + suffix, size, size, alpha=True, float_buffer=True))
        if preview:
            image["material_draft"] = True
        image.colorspace_settings.name = 'Non-Color'
        image.alpha_mode = 'CHANNEL_PACKED'
        texture.image = image
    rgba = np.zeros((size, size, 4), dtype=np.float32)
    for i, tile in enumerate(numbers):
        rgba[:, :, 3] = effective_mask(stack, layer, obj=stack.source_object, tile=tile) if i else alpha
        tile_buffer(image, tile).pixels.foreach_set(rgba.ravel())
    image.update()
    if not preview:
        image.pack()


def refresh(stack):
    from .paint_stack import select_canvas
    for layer in stack.layers:
        if layer.effects:
            sync_effects(layer)
    select_canvas(stack.id_data)


def update_group(group, context, changed=None):
    """Update only the edited control so unrelated artist overrides survive."""
    from .material_anchors import queue
    if not group.recipe:
        return
    stack = group.id_data.paint_stack
    for layer in stack.layers:
        if layer.group_uid != group.uid:
            continue
        if layer.recipe_role == 'coat' and changed in {None, 'color'}:
            layer.color = group.color
        for effect in layer.effects:
            if effect.control not in {'wear', 'dirt'} or changed not in {None, effect.control, 'scale', 'seed'}:
                continue
            if changed in {None, 'wear'} and effect.control == 'wear':
                effect['threshold'] = .61 - .125*group.wear
                effect['strength'] = min(1., group.wear*2.)
            elif changed in {None, 'dirt'} and effect.control == 'dirt':
                effect['strength'] = group.dirt
            if changed in {None, 'scale'}:
                effect['scale'] = group.scale
            if changed in {None, 'seed'}:
                effect['seed'] = group.seed
            if changed and not bpy.app.background:
                queue(group.id_data, effect_uid=effect.uid)
            elif not any(m.stale or not m.image for m in stack.maps):
                sync_effects(layer)


def control(key):
    def update(group, context):
        update_group(group, context, key)
    return update


def apply_base(context, *, color=(.36, .42, .48), roughness=.26, metallic=.95, height=0.,
               resolution=1024, insert=False):
    mat = target(context).active_material
    if insert and mat and mat.native_paint.version:
        from .material_graph_paint import native_layer
        layer = native_layer(mat.native_paint)
        if not layer:
            raise ValueError("Select a native paint layer before inserting")
        if bpy.ops.paint.native_layer('EXEC_DEFAULT', False, action='FILL', name="Steel",
                                      uid=layer.parent_uid, source_uid=layer.uid, material_fill=True,
                                      color=(*color, 1), roughness=roughness, metallic=metallic,
                                      height=height) != {'FINISHED'}:
            raise ValueError("Cannot insert the base material")
        return mat
    with destination(context, "Steel", insert, resolution) as mat:
        layer = insert_layer(mat, "Steel")
        layer.color, layer.roughness, layer.metallic, layer.height = color, roughness, metallic, height
    return mat


def native_recipe(context, mat, action, *, required=None, **settings):
    """Stage destination bakes before installing the group or wear mask."""
    from .material_graph_paint import native_layer
    from .paint_maps import packed_map, rasterize
    obj = target(context)
    stack = mat.native_paint
    layer = native_layer(stack)
    if not layer:
        raise ValueError("Select a native paint layer")
    numbers = {tile.number for item in stack.entries if item.image and item.image.source == 'TILED'
               for tile in item.image.tiles}
    groups = {item.uid for item in stack.entries if item.kind == 'GROUP' and item.role == 'GRAPH_MAPS'}
    bound = {item.role: item for item in stack.entries if item.parent_uid in groups}
    slots = {i for i, slot in enumerate(obj.material_slots) if slot.material == mat}
    context.view_layer.update()
    evaluated = obj.evaluated_get(context.evaluated_depsgraph_get())
    mesh = None
    created = []
    roles = MAPS if required is None else (*MAPS, 'NORMAL', 'POSITION')
    ids = [0]*len(roles)
    if required is None:
        required = MAPS if action == 'STEEL' else MAPS[:1]
        settings['recipe_maps'] = ids
    else:
        settings.update(shelf_maps=ids, reference_size=max(obj.dimensions),
                        extent=tuple(abs(x-y) for x, y in zip(obj.bound_box[6], obj.bound_box[0])))
    try:
        for index, role in enumerate(roles):
            if role not in required:
                continue
            if role in bound:
                entry = bound[role]
                if not entry.image or entry.hidden:
                    raise ValueError(f"Bind a current {role} map")
                image = entry.image
            else:
                if numbers and numbers != {1001}:
                    raise ValueError(f"Bind a packed {role} map for all tiles")
                if mesh is None:
                    mesh = evaluated.to_mesh()
                rgba = rasterize(mesh, slots, stack.resolution, role)
                image = packed_map(role, rgba, channel_packed=True)
                created.append(image)
            ids[index] = image.session_uid
        if bpy.ops.paint.native_layer('EXEC_DEFAULT', False, action=action,
                                      uid=layer.uid, **settings) != {'FINISHED'}:
            raise ValueError("Cannot install the native recipe")
        return mat
    finally:
        if mesh is not None:
            evaluated.to_mesh_clear()
        for image in created:
            if not image.users:
                bpy.data.images.remove(image)


def apply_wear_mask(context, *, wear=.6, scale=8., seed=7, noise=.16):
    mat = target(context).active_material
    if mat and mat.native_paint.version:
        return native_recipe(context, mat, 'WEAR', wear=wear, scale=scale, seed=seed, noise=noise)
    if not mat or not mat.paint_stack.active:
        raise ValueError("Select a paint layer before adding wear")
    with destination(context, mat.name, True, mat.paint_stack.resolution) as mat:
        stack = mat.paint_stack
        if bind_maps(context, stack, ('CURVATURE',)):
            refresh(stack)
        v2.add_effect(stack.active, "Convex Wear", map_role='CURVATURE', threshold=.61-.125*wear,
                      width=.055, strength=min(1., wear*2.), scale=scale, seed=seed, noise=noise)
        sync_effects(stack.active)
    return mat


class MATERIAL_OT_recipe_rebake(bpy.types.Operator):
    """Rebuild the mesh inputs and update generated masks without touching painted overrides"""
    bl_idname = "material.recipe_rebake"
    bl_label = "Rebake Material Maps"
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        from .paint_stack import MATERIAL_OT_paint_layer_edit
        mat = getattr(context.object, 'active_material', None)
        return bool(MATERIAL_OT_paint_layer_edit.poll(context) and mat.paint_stack.version == 2 and
                    mat.paint_stack.tile_count == 1)

    def execute(self, context):
        try:
            stack = target(context).active_material.paint_stack
            from .material_bake_queue import rebake
            if not rebake(context, stack):
                bind_maps(context, stack, force=True)
            else:
                automatic = [e.name for e in stack.maps if e.name in MAPS and not e.signature.startswith('MB3/')]
                if automatic:
                    bind_maps(context, stack, automatic, force=True)
            refresh(stack)
        except (ValueError, RuntimeError) as error:
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}


STEEL = "Weathered Painted Steel"


def read_steel(stack):
    if not stack.active:
        return None
    group = stack.groups.get(stack.active.group)
    if not group or group.recipe != 'STEEL':
        group = next((g for g in reversed(list(stack.groups)) if g.recipe == 'STEEL'), None)
    if group:
        return dict(color=tuple(group.color), wear=group.wear, dirt=group.dirt, seed=group.seed, scale=group.scale)
    return None


def apply_steel(context, *, color=DEFAULT_COLOR, wear=.39, dirt=.35, scale=48., seed=7,
                resolution=1024, insert=False):
    mat = target(context).active_material
    if insert and mat and mat.native_paint.version:
        return native_recipe(context, mat, 'STEEL', color=(*color, 1), wear=wear, dirt=dirt,
                            scale=scale, seed=seed)
    with destination(context, STEEL, insert, resolution) as mat:
        stack = mat.paint_stack
        if bind_maps(context, stack) and stack.layers:
            refresh(stack)
        group = new_group(stack, STEEL, color=color, wear=wear, dirt=dirt, scale=scale, seed=seed)

        def finish(role, name, rgb, roughness, metallic, height, *, fill=True):
            layer = insert_layer(mat, name, group=group.name, role=role, fill=fill)
            layer.color = rgb
            layer.roughness, layer.metallic, layer.height = roughness, metallic, height
            return layer

        metal = (.36, .42, .48)
        finish('base', "Brushed steel", metal, .36, 1, 0)
        finish('coat', "Enamel", color, .31, 0, .04)
        edges = finish('wear', "Worn edges", metal, .48, 1, -.02)
        v2.add_effect(edges, "Convex Wear", map_role='CURVATURE', control='wear', noise=.19, width=.042)
        dirt_layer = finish('dirt', "Cavity dirt", (.06, .026, .009), .87, .04, .06)
        v2.add_effect(dirt_layer, "Cavities", map_role='CAVITY', control='dirt', noise=.28,
                      threshold=.036, width=.13)
        scratch = finish('scratch', "Scratches", (.47, .51, .55), .25, 1, -.13, fill=False)
        index, uid = stack.active_index, scratch.uid
        edge = finish('rim', "Scratch edges", metal, .76, 1, 0)
        edge.lock_color = edge.lock_height = edge.lock_metallic = True
        v2.add_effect(edge, "Scratch border", anchor_uid=uid, edge_width=2, threshold=.22, width=.4)
        group.recipe = 'STEEL'
        update_group(group, context)
        sync_effects(edge)
        stack.active_index = index
        mat.diffuse_color = (*color, 1.)
    return mat


class MATERIAL_OT_apply_steel(bpy.types.Operator):
    """Create editable steel on this slot or insert it on a copy above the selected paint layer.
    Bake curvature, cavities and ambient occlusion from the active UV map"""
    bl_idname = "material.apply_steel"
    bl_label = STEEL
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        obj = context.object
        if not obj or obj.type != 'MESH' or not obj.is_editable:
            cls.poll_message_set("Select an editable mesh")
            return False
        if not obj.data.uv_layers.active:
            cls.poll_message_set("Unwrap the mesh first")
            return False
        mat = obj.active_material
        if mat:
            stack = mat.paint_stack
            try:
                numbers = v2.tile_ids(stack)
            except ValueError as error:
                cls.poll_message_set(str(error))
                return False
            if numbers != (1001,):
                cls.poll_message_set("Steel requires a single UV tile (1001)")
                return False
            if stack.version and (stack.version not in {1, 2} or stack.inspection != 'MATERIAL' or
                                  not mat.node_tree or any(n.get("material_preview") for n in mat.node_tree.nodes)):
                cls.poll_message_set("Return to the live paint material first")
                return False
        return True

    def execute(self, context):
        previous = context.object.active_material
        size = previous.paint_stack.resolution if previous else 1024
        try:
            apply_steel(context, resolution=size, insert=True)
        except (RuntimeError, ValueError, MemoryError) as error:
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}


class MATERIAL_OT_native_steel_controls(bpy.types.Operator):
    """Update only the changed weathering controls and keep independent edits"""
    bl_idname = "material.native_steel_controls"
    bl_label = "Weathered Painted Steel"
    bl_options = {'UNDO'}

    uid: bpy.props.StringProperty(options={'HIDDEN'})
    wear: bpy.props.FloatProperty(name="Edge Wear", min=0, max=1)
    dirt: bpy.props.FloatProperty(name="Dirt", min=0, max=1)
    scale: bpy.props.FloatProperty(name="Scale", min=.01, soft_max=100)
    seed: bpy.props.IntProperty(name="Seed", min=0, max=16777215)

    def invoke(self, context, event):
        folder = context.object.active_material.native_paint.entries.get(self.uid)
        if not folder or folder.role != 'STEEL':
            return {'CANCELLED'}
        self.wear, self.dirt, self.scale, seed = folder.value
        self.seed = int(seed)
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        try:
            settings = {name: getattr(self, name) for name in ('wear', 'dirt', 'scale', 'seed')
                        if self.properties.is_property_set(name)}
            return bpy.ops.paint.native_layer('EXEC_DEFAULT', False, action='UPDATE_STEEL',
                                              uid=self.uid, **settings)
        except RuntimeError as error:
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}
