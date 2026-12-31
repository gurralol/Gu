# SPDX-License-Identifier: GPL-2.0-or-later
"""Isolated V1/V2 reader. Conversion creates a separate material, never assigns it or saves a file."""
from uuid import NAMESPACE_URL, uuid5

import bpy
from bl_operators import material_stack_v2, paint_library, paint_stack


def issues(material):
    """Report unsupported features before allocating IDs or changing any source."""
    if material.native_paint.version:
        yield "Already converted"
        return
    stack = material.paint_stack
    if stack.version not in (1, 2):
        yield "Unknown paint version"
        return
    if not stack.active or not material.node_tree:
        yield "No active layer or legacy shader"
        return
    if stack.version == 2:
        yield from material_stack_v2.issues(stack)
    else:
        yield from paint_library.audit(material)
        yield from paint_stack.image_issues(stack)
    nodes = set()
    for node in material.node_tree.nodes:
        key = node.get('paint_uid'), node.get('paint_role')
        if not all(key):
            continue
        if key in nodes:
            yield f"{node.name} has an ambiguous managed role"
        nodes.add(key)
        if node.type == 'TEX_IMAGE':
            if node.interpolation != 'Linear' or node.projection != 'FLAT' or node.inputs[0].is_linked:
                yield f"{node.name} has edited image mapping"
            if not any(output.is_linked for output in node.outputs):
                yield f"{node.name} is disconnected"
    ids = set()
    for layer in stack.layers:
        if not layer.uid or layer.uid in ids:
            yield f"{layer.name} has a missing or duplicate identity"
        ids.add(layer.uid)
        if (layer.group or layer.effects or layer.pattern.kind != 'NONE' or layer.baked_mask or
                layer.pigment or layer.raster or layer.is_filter or layer.material_outputs or
                layer.exposure or layer.saturation != 1 or layer.roughness_offset):
            yield f"{layer.name} needs procedural or grouped layer support"
        for role in paint_stack.CHANNELS:
            settings = getattr(layer, role + '_settings')
            if settings.pattern != 'NONE' or settings.image or settings.baked:
                yield f"{layer.name} has a {role} pattern"
        for image in paint_stack.layer_images(layer):
            if image and (image.is_dirty or not image.packed_files or image.is_missing):
                yield f"{image.name} needs a saved, packed source"
    if material.animation_data or material.node_tree.animation_data:
        yield "Animated material requires path migration"


def key(uid, role):
    return uuid5(NAMESPACE_URL, f"gu-paint/{uid}/{role}").hex


def convert_copy(material):
    errors = tuple(issues(material))
    if errors:
        raise ValueError('\n'.join(errors))
    result = material.copy()
    duplicates = {}

    def duplicate(image):
        if image not in duplicates:
            duplicates[image] = image.copy()
        return duplicates[image]

    try:
        legacy = material.paint_stack
        native = result.native_paint
        native.initialize(resolution=legacy.resolution)
        for layer in legacy.layers:
            item = native.add('LAYER', name=layer.name, uid=layer.uid)
            item.opacity = layer.opacity
            item.hidden = not layer.visible
            item.locked = layer.locked
            item.fill = layer.fill
            item.clip = layer.clip
            item.paint_rgb = layer.paint_rgb
            for role in paint_stack.CHANNELS:
                settings = getattr(layer, role + '_settings')
                channel = native.add('CHANNEL', role=role, parent_uid=item.uid,
                                     uid=settings.uid or key(layer.uid, role))
                channel.locked = getattr(layer, 'lock_' + role)
                channel.blend = settings.blend
                value = getattr(layer, role)
                channel.value = (*value, 1) if role == 'color' else (value, value, value, 1)
                canvas = layer.canvases.get(role)
                image = layer.coverage if role == 'color' else canvas.image if canvas else None
                if image:
                    target = native.add('TARGET', image=duplicate(image), parent_uid=channel.uid,
                                        uid=key(layer.uid, 'target/' + role))
                    if layer == legacy.active and image == paint_stack.layer_canvas(layer):
                        native.select(target.uid)
            if layer.mask:
                mask = native.add('MASK', image=duplicate(layer.mask), parent_uid=item.uid,
                                  uid=key(layer.uid, 'mask'))
                mask.hidden = not layer.use_mask
                mask.invert = layer.invert_mask
                if layer == legacy.active and layer.edit_mask:
                    native.select(mask.uid)
        if not native.is_valid or not native.active_uid:
            raise ValueError("No matching paint target")
        # Retain the artist's wiring on the copy until the adapter can replace managed paths.
        for node in result.node_tree.nodes:
            if node.get('paint_uid') and node.type == 'TEX_IMAGE' and node.image in duplicates:
                node.image = duplicates[node.image]
        result.property_unset("paint_stack")
        result.use_fake_user = True
        return result
    except Exception:
        bpy.data.materials.remove(result)
        for image in duplicates.values():
            if not image.users:
                bpy.data.images.remove(image)
        raise
