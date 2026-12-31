# SPDX-License-Identifier: GPL-2.0-or-later
"""Isolated V1/V2 reader. Conversion creates a separate material, never assigns it or saves a file."""
from uuid import NAMESPACE_URL, uuid5

import bpy
from bl_operators import material_layers, material_stack_v2, paint_library, paint_stack, surface_patterns


def group_id(group):
    return group.uid or key(group.name, 'legacy-folder')


def group_issues(stack):
    if stack.solo:
        yield "Clear solo mode before migration"
    groups = {group_id(group): group for group in stack.groups}
    if len(groups) != len(stack.groups) or len({g.name for g in stack.groups}) != len(stack.groups):
        yield "Duplicate group identity or name"
        return
    used = set()
    previous = set()
    for layer in stack.layers:
        if layer.group and layer.group not in stack.groups:
            yield f"{layer.name} has no matching group"
            continue
        chain = list(material_layers.ancestors(layer))
        if not chain:
            previous = set()
            continue
        if chain[-1].parent_uid or len(chain) > 32:
            yield f"{layer.name} has a missing, cyclic or excessively deep parent"
        if len(chain) > 1 and any(g.isolate for g in chain):
            yield f"{layer.name} uses nested isolation"
        current = {group_id(g) for g in chain}
        if (current - previous) & used:
            yield f"{layer.name} would change group order"
        used.update(current)
        previous = current
    if set(groups) != used or any(g.recipe for g in stack.groups):
        yield "Empty or recipe-controlled groups require separate migration"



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
    yield from group_issues(stack)
    ids = {group_id(group) for group in stack.groups}
    for layer in stack.layers:
        if not layer.uid or layer.uid in ids:
            yield f"{layer.name} has a missing or duplicate identity"
        ids.add(layer.uid)
        for effect in layer.effects:
            source = next((e for e in stack.layers if e.uid == effect.anchor_uid), None)
            if (not source or source.group or source.clip or source.effects or effect.kind != 'SOURCE' or
                    effect.frozen or effect.anchor_channel != 'coverage' or effect.target != 'MASK' or
                    effect.noise or effect.mix != 1 or effect.operation != 'MULTIPLY' or
                    len(layer.effects) != 1 or effect.version != 1):
                yield f"{layer.name} needs advanced effect support"
        if (layer.pattern.kind != 'NONE' or layer.baked_mask or
                layer.pigment or layer.raster or layer.is_filter or layer.material_outputs):
            yield f"{layer.name} needs procedural layer support"
        for role in paint_stack.CHANNELS:
            settings = getattr(layer, role + '_settings')
            if settings.pattern not in surface_patterns.UV_KEYS | {'NONE'} or settings.image or settings.baked:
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
            # Native locks are stored on items. A legacy image flag would survive unlocking.
            if "_gu_paint_lock" in duplicates[image]:
                del duplicates[image]["_gu_paint_lock"]
        return duplicates[image]

    try:
        legacy = material.paint_stack
        result.property_unset("paint_stack")
        native = result.native_paint
        native.initialize(resolution=legacy.resolution)
        folders = set()
        for layer in legacy.layers:
            parent = ""
            for group in reversed(list(material_layers.ancestors(layer))):
                uid = group_id(group)
                if uid not in folders:
                    folder = native.add('GROUP', name=group.name, uid=uid, parent_uid=parent,
                                        role='isolated' if group.isolate else '')
                    folder.hidden = not group.visible
                    folder.opacity = group.opacity
                    folders.add(uid)
                parent = uid
            item = native.add('LAYER', name=layer.name, uid=layer.uid, parent_uid=parent)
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
            for effect in layer.effects:
                anchor = native.add('REFERENCE', name=effect.name, parent_uid=item.uid,
                                    role="coverage", uid=effect.uid, source_uid=effect.anchor_uid)
                anchor.opacity = effect.strength
                anchor.value = (effect.threshold, effect.width, effect.edge_width, 0)
                anchor.invert = effect.invert
                anchor.hidden = not effect.enabled
            if layer.exposure or layer.saturation != 1 or layer.roughness_offset:
                adjustment = native.add('EFFECT', parent_uid=item.uid, role="ADJUST",
                                        uid=key(layer.uid, 'adjust'))
                adjustment.value = (layer.exposure, layer.saturation, layer.roughness_offset, 0)
            for role in paint_stack.CHANNELS:
                settings = getattr(layer, role + '_settings')
                if settings.pattern in surface_patterns.UV_KEYS:
                    effect = native.add('EFFECT', name=role, parent_uid=item.uid, role=settings.pattern,
                                        uid=key(layer.uid, 'pattern/' + role))
                    effect.value = (settings.scale, 0, 0, 0)
            for role in paint_stack.CHANNELS:
                owner = paint_stack.pattern_owner(layer, role)
                if getattr(layer, owner + '_settings').pattern == 'NONE':
                    continue
                settings = getattr(layer, role + '_settings')
                reference = native.add('REFERENCE', parent_uid=item.uid,
                                       role=role + ('.mask' if settings.use_pattern_as_mask else ''),
                                       uid=key(layer.uid, 'reference/' + role),
                                       source_uid=key(layer.uid, 'pattern/' + owner))
                reference.opacity = settings.strength
                reference.invert = settings.invert_pattern
                low = getattr(layer, 'low_' + role)
                reference.value = (*low, 1) if role == 'color' else (low, low, low, 1)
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
        result.use_fake_user = True
        return result
    except Exception:
        bpy.data.materials.remove(result)
        for image in duplicates.values():
            if not image.users:
                bpy.data.images.remove(image)
        raise
