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
def destination(context, name, insert, resolution):
    """Build on a separate material so failed bakes never replace the previous stack."""
    from .paint_stack import select_canvas, principled
    obj = target(context)
    old = obj.active_material
    count = len(obj.material_slots)
    old_link = obj.material_slots[obj.active_material_index].link if count else None
    existing = insert and old and old.paint_stack.version
    if existing and old.paint_stack.tile_count != 1:
        raise ValueError("Mesh-aware materials currently require a single UV tile")
    if not 32 <= resolution <= 8192:
        raise ValueError("Choose a resolution from 32 to 8192")
    if old and old.node_tree and any(n.get("material_preview") for n in old.node_tree.nodes):
        raise ValueError("Return to Live Material before applying a recipe")
    mat = None
    try:
        if existing:
            mat = v2.local_copy(context, old)
        else:
            mat = bpy.data.materials.new(name)
            v2.assign_material(obj, mat)
            context.view_layer.update()
            stack = mat.paint_stack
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
        elif obj.material_slots:
            obj.data.materials.pop(index=0)
        if mat and not mat.users:
            bpy.data.materials.remove(mat)
        raise


def insert_layer(mat, name, *, group='', role='', fill=True):
    from .paint_stack import append_layer, principled, reorder_layers
    stack = mat.paint_stack
    index = stack.active_index + 1 if stack.layers else 0
    append_layer(mat, principled(mat))
    if stack.active_index != index and not reorder_layers(mat, stack.active_index, index):
        raise ValueError("Restore the managed paint links before inserting a layer")
    layer = stack.active
    layer.name = name
    layer.recipe_role = role
    layer.fill = fill
    layer.group = group
    return layer


def new_group(stack, name, *, color=DEFAULT_COLOR, wear=.6, dirt=.35, scale=8., seed=7):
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
    from .paint_maps import fingerprint, packed_map, rasterize
    obj = target(context)
    problem = v2.binding_error(stack, obj)
    if problem:
        raise ValueError(problem)
    if stack.tile_count != 1:
        raise ValueError("Use a single tile for geometry masks")
    slots = {i for i, slot in enumerate(obj.material_slots) if slot.material == stack.id_data}
    context.view_layer.update()
    evaluated = obj.evaluated_get(context.evaluated_depsgraph_get())
    mesh = evaluated.to_mesh()
    staged = {}
    try:
        key = fingerprint(mesh, slots, stack.resolution)
        for role in roles:
            entry = stack.maps.get(role)
            if not force and entry and entry.image and entry.signature == key and not entry.stale:
                continue
            rgba = rasterize(mesh, slots, stack.resolution, role)
            staged[role] = packed_map(stack.id_data.name + " " + role.title(), rgba)
    except Exception:
        for image in staged.values():
            bpy.data.images.remove(image)
        raise
    finally:
        evaluated.to_mesh_clear()
    for role, image in staged.items():
        entry = stack.maps.get(role) or stack.maps.add()
        old = entry.image
        entry.name, entry.image, entry.signature, entry.stale = role, image, key, False
        if old and not old.users and old.get("recipe_bake"):
            bpy.data.images.remove(old)
        image["recipe_bake"] = True


def sync_effects(layer):
    """Materialize only derived mask data. The live shader still reads the original paint."""
    from .paint_stack import layer_node
    from .material_eval import effective_mask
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
    if not layer.effects:
        if weight and texture:
            tree.links.new(weight.inputs[0].links[0].from_socket, clip.inputs[0])
            tree.nodes.remove(weight)
            tree.nodes.remove(texture)
        return
    if stack.tile_count != 1:
        raise ValueError("Live effect masks currently require a single tile")
    alpha = effective_mask(stack, layer, obj=stack.source_object)
    size = stack.resolution
    if not weight:
        x, y = clip.location
        texture = layer_node(tree, layer, "ShaderNodeTexImage", "effect_texture", (x-680, y+370))
        weight = layer_node(tree, layer, "ShaderNodeMath", "effect_weight", (x-330, y+190))
        weight.operation = 'MULTIPLY'
        tree.links.new(clip.inputs[0].links[0].from_socket, weight.inputs[0])
        tree.links.new(texture.outputs["Alpha"], weight.inputs[1])
        tree.links.new(weight.outputs[0], clip.inputs[0])
    image = texture.image
    if not image or image.users > 1:
        image = bpy.data.images.new(layer.name + " · Effects", size, size, alpha=True, float_buffer=True)
        image.colorspace_settings.name = 'Non-Color'
        image.alpha_mode = 'CHANNEL_PACKED'
        texture.image = image
    rgba = np.zeros((size, size, 4), dtype=np.float32)
    rgba[:, :, 3] = alpha
    image.pixels.foreach_set(rgba.ravel())
    image.update()
    image.pack()


def refresh(stack):
    from .paint_stack import select_canvas
    for layer in stack.layers:
        if layer.effects:
            sync_effects(layer)
    select_canvas(stack.id_data)


def update_group(group, context):
    """Update exposed controls, leaving artist-painted coverage and additional effects alone."""
    if not group.recipe:
        return
    for layer in group.id_data.paint_stack.layers:
        if layer.group_uid != group.uid:
            continue
        if layer.recipe_role == 'coat':
            layer.color = group.color
        for effect in layer.effects:
            if effect.control == 'wear':
                effect['threshold'] = .61 - .125*group.wear
                effect['strength'] = min(1., group.wear*2.)
            elif effect.control == 'dirt':
                effect['strength'] = group.dirt
            else:
                continue
            effect['scale'] = group.scale
            effect['seed'] = group.seed
            if not any(m.stale or not m.image for m in group.id_data.paint_stack.maps):
                sync_effects(layer)


def apply_base(context, *, color=(.36, .42, .48), roughness=.26, metallic=.95, height=0.,
               resolution=1024, insert=False):
    with destination(context, "Steel", insert, resolution) as mat:
        layer = insert_layer(mat, "Steel")
        layer.color, layer.roughness, layer.metallic, layer.height = color, roughness, metallic, height
    return mat


def apply_wear_mask(context, *, wear=.6, scale=8., seed=7, noise=.16):
    mat = target(context).active_material
    if not mat or not mat.paint_stack.active:
        raise ValueError("Select a paint layer before adding wear")
    with destination(context, mat.name, True, mat.paint_stack.resolution) as mat:
        stack = mat.paint_stack
        bind_maps(context, stack, ('CURVATURE',))
        v2.add_effect(stack.active, "Convex Wear", map_role='CURVATURE', threshold=.61-.125*wear,
                      width=.055, strength=min(1., wear*2.), scale=scale, seed=seed, noise=noise)
        sync_effects(stack.active)
    return mat


class MATERIAL_OT_recipe_rebake(bpy.types.Operator):
    """Rebuild the mesh inputs and update generated masks without touching painted overrides"""
    bl_idname = "material.recipe_rebake"
    bl_label = "Rebake Material Maps"
    bl_options = {'UNDO'}

    def execute(self, context):
        try:
            stack = target(context).active_material.paint_stack
            bind_maps(context, stack, force=True)
            refresh(stack)
        except (ValueError, RuntimeError) as error:
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}
