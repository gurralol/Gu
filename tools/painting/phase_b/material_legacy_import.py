# SPDX-License-Identifier: GPL-2.0-or-later
"""Isolated V1/V2 reader. Conversion creates a separate material, never assigns it or saves a file."""
from ctypes import c_float
from math import hypot, isfinite
from uuid import NAMESPACE_URL, uuid5

import bpy
from bl_operators import material_effects, material_layers, material_stack_v2, paint_library, paint_stack, surface_patterns


def group_id(group):
    return group.uid or key(group.name, 'legacy-folder')


def group_issues(stack):
    from bl_operators.material_generators import SMART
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
    if set(groups) != used:
        yield "Empty groups require separate migration"
    for group in stack.groups:
        if not group.recipe:
            continue
        if group.recipe in SMART and not group.get('smart_base') and not group.isolate:
            continue
        if group.recipe != 'STEEL' or group.isolate or group.get('smart_base'):
            yield f"{group.name} needs a supported independent recipe"
            continue
        for layer in stack.layers:
            if layer.group_uid != group.uid:
                continue
            if layer.recipe_role == 'coat' and 'graph_source' in layer:
                yield f"{layer.name} has conflicting enamel and Designer controls"
            for effect in layer.effects:
                if effect.control and (effect.control not in {'wear', 'dirt'} or effect.mask_group or
                                       map_input(effect) != 'LEVEL_MAP'):
                    yield f"{effect.name} requires its original weathering control"



def audit_surface(group, layer, settings):
    """Match the generated operations, constants and wiring before dropping the graph."""
    if not group or group.animation_data or group.get('pattern_uid') != layer.uid:
        raise ValueError(f"{layer.name} has an edited or animated surface group")

    def signature(tree):
        indices = {node: i for i, node in enumerate(tree.nodes)}

        def socket_value(socket):
            value = getattr(socket, 'default_value', None)
            return tuple(value) if hasattr(value, '__len__') and not isinstance(value, str) else value

        for node in tree.nodes:
            properties = tuple(getattr(node, key, None) for key in (
                'mute', 'operation', 'use_clamp', 'uv_map', 'from_instancer', 'attribute_name',
                'attribute_type', 'vector_type', 'convert_from', 'convert_to', 'rotation_type',
                'invert', 'noise_dimensions', 'noise_type', 'normalize', 'voronoi_dimensions',
                'feature', 'distance', 'is_active_output', 'image', 'interpolation', 'projection', 'extension'))
            inputs = tuple((socket.identifier, socket_value(socket) if not socket.is_linked else
                            tuple((indices[link.from_node], link.from_socket.identifier,
                                   link.is_muted, link.is_valid) for link in socket.links))
                           for socket in node.inputs)
            yield node.bl_idname, properties, inputs, tuple(socket_value(s) for s in node.outputs)

    reference = surface_patterns.pattern_group(layer, settings)
    try:
        if list(signature(group)) != list(signature(reference)):
            raise ValueError(f"{layer.name} has an edited surface signal")
    finally:
        bpy.data.node_groups.remove(reference)


def surface_binding(stack, layer, role, uv_name, local=None):
    """Capture only geometric inputs using the original rasterizer, including its margins."""
    import numpy as np

    def binding(tree):
        if role == 'SURFACE_COORDS':
            if uv_name:
                node = tree.nodes.new('ShaderNodeUVMap')
                node.uv_map = uv_name
                return node.outputs[0]
            return tree.nodes.new('ShaderNodeTexCoord').outputs['Object']
        if role == 'SURFACE_NORMALS':
            node = tree.nodes.new('ShaderNodeVectorTransform')
            node.vector_type = 'NORMAL'
            node.convert_from, node.convert_to = 'WORLD', 'OBJECT'
            tree.links.new(tree.nodes.new('ShaderNodeNewGeometry').outputs['Normal'], node.inputs[0])
            return node.outputs[0]

        def attribute(name):
            node = tree.nodes.new('ShaderNodeAttribute')
            node.attribute_name = 'gu_' + name + '_' + layer.uid
            return node

        if role == 'SURFACE_FLOW':
            return attribute('flow').outputs['Vector']
        combine = tree.nodes.new("ShaderNodeCombineXYZ")
        for i, name in enumerate(('scale', 'density')):
            tree.links.new(attribute(name).outputs['Fac'], combine.inputs[i])
        return combine.outputs[0]

    image = paint_stack.new_canvas(stack, role, floating=True)
    try:
        if role == 'SURFACE_ORIGINAL':
            group = next(node.node_tree for node in stack.id_data.node_tree.nodes
                         if node.get("paint_uid") == layer.uid and node.get("paint_role") == uv_name)
            surface_patterns.bake_signals(bpy.context, stack.source_object, layer, group, image)
        else:
            image.alpha_mode = 'CHANNEL_PACKED'
            surface_patterns.bake_signals(bpy.context, stack.source_object, layer, None, image, binding=binding)
        values = np.empty((stack.resolution ** 2, 4), dtype=np.float32)
        for number in paint_stack.tile_numbers(stack):
            buffer = paint_stack.tile_buffer(image, number)
            buffer.pixels.foreach_get(values.ravel())
            if not np.isfinite(values).all():
                raise ValueError(f"Invalid surface binding on tile {number}")
            if role == 'SURFACE_ORIGINAL':
                if local:
                    mask = np.ones_like(values)
                    mask[:, 3] = np.clip(values[:, 1], 0, 1)
                    paint_stack.tile_buffer(local, number).pixels.foreach_set(mask.ravel())
                values[:, 3] = np.clip(values[:, 0], 0, 1)
                values[:, :3] = 1
                buffer.pixels.foreach_set(values.ravel())
        image.update()
        image.pack()
        return image
    except Exception:
        bpy.data.images.remove(image)
        raise


def bind_surface(native, stack, layer, owner, settings, maps):
    whole = owner == 'layer'
    kind = settings.kind if whole else settings.pattern
    effect = native.add('EFFECT', name=kind, parent_uid=layer.uid,
                        role='SURFACE.' + kind, uid=key(layer.uid, 'pattern/' + owner))
    mapping = ('UV', 'OBJECT', 'TRIPLANAR').index(settings.mapping) + 1
    effect.value = (settings.size, settings.seed, settings.angle, mapping)
    uv = settings.uv_map or stack.uv_map if mapping == 1 else ''
    local = None
    if whole:
        local = paint_stack.new_canvas(stack, layer.name + ' Local Mask', floating=True)
        maps['LOCAL_MASK', effect.uid] = local
    original = surface_binding(stack, layer, 'SURFACE_ORIGINAL',
                               'pattern' if whole else 'uv_' + owner + '_surface', local)
    maps['SURFACE_ORIGINAL', effect.uid] = original
    preserved = native.add('TARGET', name='Original Signal', role='SURFACE_ORIGINAL', image=original,
                           parent_uid=effect.uid, uid=key(effect.uid, 'original'))
    preserved.value = effect.value
    preserved.locked = True
    if kind == 'IMAGE':
        # Reuse an editable copy between consumers and keep an independent
        # comparison image for the original Cycles margin calculation.
        for role in ('PATTERN_IMAGE', 'PATTERN_REFERENCE'):
            slot = role, settings.image.session_uid
            if slot not in maps:
                maps[slot] = settings.image.copy()
            native.add('TARGET', name=settings.image.name, role=role, parent_uid=effect.uid,
                       uid=key(effect.uid, role), image=maps[slot]).locked = True
    inputs = [('SURFACE_COORDS', uv)]
    if mapping == 3:
        inputs.append(('SURFACE_NORMALS', ''))
    attributes = stack.source_object.data.attributes
    if kind in surface_patterns.FUR | surface_patterns.SCALES | {'PORES'}:
        if 'gu_flow_' + layer.uid in attributes:
            inputs.append(('SURFACE_FLOW', layer.uid))
        if any('gu_' + name + '_' + layer.uid in attributes for name in ('scale', 'density')):
            inputs.append(('SURFACE_CONTROLS', layer.uid))
    for role, name in inputs:
        if (role, name) not in maps:
            maps[role, name] = surface_binding(stack, layer, role, name)
        target = native.add('TARGET', name=name, role=role, image=maps[role, name],
                            parent_uid=effect.uid, uid=key(effect.uid, role))
        target.locked = True
    if local:
        local.update()
        local.pack()
    return effect, local


def audit_generated_image(stack, layer, node, channel=None):
    """Refuse edited or stale shader caches before dropping their nodes."""
    import numpy as np
    from bl_operators import material_eval as ev
    image = node.image
    numbers = tuple(paint_stack.tile_numbers(stack))
    if (not image or not image.is_float or image.get('material_draft') or
            tuple(paint_stack.image_tiles(image)) != numbers):
        raise ValueError(f"{layer.name} needs a full resolution {node.get('paint_role')} refresh")
    size = stack.resolution
    rgba = np.empty((size, size, 4), dtype=np.float32)
    for tile in numbers:
        buffer = paint_stack.tile_buffer(image, tile)
        if tuple(buffer.size) != (size, size):
            raise ValueError(f"{layer.name} has a resized effect image")
        buffer.pixels.foreach_get(rgba.ravel())
        if channel:
            inputs = ev._Inputs(stack, stack.source_object, tile)
            _, fields = ev._extract(inputs, channel, 1, [layer])
            expected = fields[layer.uid, "pigment"]
            actual = rgba[..., :3]
        else:
            single = numbers == (1001,)
            expected = ev.effective_mask(stack, layer, obj=stack.source_object, tile=tile,
                                         pad_creases=single, live_shader=single)
            actual = rgba[..., 3]
        if not np.allclose(expected, actual, atol=1e-5, rtol=0):
            raise ValueError(f"{layer.name} has stale or edited {node.get('paint_role')} pixels on {tile}")


def audit_layer_inputs(stack, managed):
    """Check links whose meaning would otherwise silently change on conversion."""
    by_uid = {}
    for node in managed:
        if node.mute:
            raise ValueError(f"{node.name} is muted")
        uid = node.get('paint_uid')
        if uid:
            roles = by_uid.setdefault(uid, {})
            role = node.get('paint_role')
            if role in roles:
                raise ValueError(f"Duplicate managed operation {role}")
            roles[role] = node

    previous = None
    for layer in stack.layers:
        live = layer.pattern.kind != 'NONE'
        whole = live or bool(layer.baked_mask)
        nodes = by_uid.get(layer.uid, {})

        def require(role, kind, operation=None):
            node = nodes.get(role)
            if (not node or node.type != kind or
                    (operation and (node.operation != operation or node.use_clamp))):
                raise ValueError(f"{layer.name} has an edited or missing {role} operation")
            return node

        def check(socket, signal=None, constant=None, *, stored=False):
            if signal is None:
                if stored or not socket.is_linked:
                    if constant is None:
                        return
                    actual = socket.default_value
                    values = tuple(actual) if socket.type in {'RGBA', 'VECTOR'} else (actual,)
                    expected = constant if isinstance(constant, tuple) else (constant,)
                    if len(values) == len(expected) and all(
                            x == c_float(y).value for x, y in zip(values, expected)):
                        return
            elif len(socket.links) == 1:
                link = socket.links[0]
                if not link.is_muted and link.is_valid and link.from_socket == signal:
                    return
            raise ValueError(f"{layer.name} has an edited {socket.node.get('paint_role')} input")

        audited = set()

        def pattern_signal(owner, settings):
            prefix = 'uv_' + owner + '_'
            if settings.baked:
                texture = require(prefix + 'baked', 'TEX_IMAGE')
                if texture.image != settings.baked:
                    raise ValueError(f"{layer.name} has an edited baked signal")
                return texture.outputs['Alpha']
            if settings.pattern in paint_stack.SURFACE_KINDS:
                node = require(prefix + 'surface', 'GROUP')
                if owner not in audited:
                    audit_surface(node.node_tree, layer, settings)
                    audited.add(owner)
                return node.outputs['Alpha']
            coords = require(prefix + 'coords', 'TEX_COORD')
            split = require(prefix + 'split', 'SEPXYZ')
            check(split.inputs[0], coords.outputs['UV'])
            index = 2

            def operation(kind, *args):
                nonlocal index
                node = require(prefix + str(index), 'MATH', kind)
                index += 1
                for socket, argument in zip(node.inputs, args):
                    if isinstance(argument, bpy.types.NodeSocket):
                        check(socket, argument)
                    else:
                        check(socket, constant=argument)
                return node.outputs[0]

            return paint_stack.channel_pattern(settings.pattern, *split.outputs[:2], settings.scale, operation)

        canvas = require('pattern', 'GROUP') if live else require('canvas', 'TEX_IMAGE')
        if ((not live and canvas.image != layer.coverage) or
                (layer.mask and require('mask', 'TEX_IMAGE').image != layer.mask)):
            raise ValueError(f"{layer.name} has a preview or substituted paint image")
        fill = require('fill', 'MATH', 'MAXIMUM')
        clip = require('clip', 'MATH', 'MULTIPLY')
        opacity = require('coverage', 'MATH', 'MULTIPLY')
        if live:
            audit_surface(canvas.node_tree, layer, layer.pattern)
            control = require('surface_mask', 'ATTRIBUTE')
            if control.attribute_type != 'GEOMETRY' or control.attribute_name != 'gu_mask_' + layer.uid:
                raise ValueError(f"{layer.name} has an edited local control")
            keep = require('surface_keep', 'MATH', 'SUBTRACT')
            check(keep.inputs[0], constant=1)
            check(keep.inputs[1], control.outputs['Fac'])
            check(fill.inputs[0], keep.outputs[0])
        else:
            local = require('baked_mask', 'TEX_IMAGE') if whole else canvas
            if whole and local.image != layer.baked_mask:
                raise ValueError(f"{layer.name} has a substituted local mask")
            check(fill.inputs[0], local.outputs['Alpha'])
        check(fill.inputs[1], constant=float(layer.fill))
        weight = fill.outputs[0]
        effects = None
        if 'effect_weight' in nodes:
            effect = require('effect_weight', 'MATH', 'MULTIPLY')
            check(effect.inputs[0], weight)
            texture = require('effect_texture', 'TEX_IMAGE')
            audit_generated_image(stack, layer, texture)
            signal = texture.outputs['Alpha']
            live = material_effects.live_paint(layer)
            for i, record in enumerate(e for e in layer.effects if e.kind == 'PAINT'):
                texture = require(f'stroke_image_{i}', 'TEX_IMAGE')
                if texture.image != record.frozen:
                    raise ValueError(f"{layer.name} has a different paint effect image")
                operation = 'MULTIPLY' if record.uid in live else 'MULTIPLY_ADD'
                slot = require(f'stroke_slot_{i}', 'MATH', operation)
                check(slot.inputs[0], texture.outputs['Alpha'])
                if slot.operation == 'MULTIPLY_ADD':
                    check(slot.inputs[1], constant=0)
                    check(slot.inputs[2], signal)
                else:
                    check(slot.inputs[1], signal)
                signal = slot.outputs[0]
            check(effect.inputs[1], signal)
            effects = signal
            weight = effect.outputs[0]
        check(clip.inputs[0], weight)
        below = previous if layer.clip else None
        check(clip.inputs[1], below, 1)
        weight = clip.outputs[0]
        mask = None
        if layer.mask:
            invert = require('invert', 'MATH', 'MULTIPLY_ADD')
            check(invert.inputs[0], require('mask', 'TEX_IMAGE').outputs['Alpha'])
            check(invert.inputs[1], constant=(-1 if layer.invert_mask else 1) if layer.use_mask else 0)
            check(invert.inputs[2], constant=int(layer.invert_mask or not layer.use_mask))
            mask = invert.outputs[0]
            product = require('masked', 'MATH', 'MULTIPLY')
            check(product.inputs[0], weight)
            check(product.inputs[1], mask)
            weight = product.outputs[0]
        check(opacity.inputs[0], weight)
        check(opacity.inputs[1], constant=paint_stack.effective_opacity(layer))
        previous = opacity.outputs[0]
        if layer.raster:
            signal = require('raster_signal', 'TEX_IMAGE')
            visible = require('pattern_alpha', 'MATH', 'MULTIPLY')
            check(visible.inputs[0], previous)
            check(visible.inputs[1], signal.outputs['Alpha'])
            previous = visible.outputs[0]
        if whole:
            visible = require('pattern_alpha', 'MATH', 'MULTIPLY')
            check(visible.inputs[0], canvas.outputs['Alpha'])
            check(visible.inputs[1], previous)
            previous = visible.outputs[0]
            for role in paint_stack.CHANNELS:
                response = require('response_' + role, 'MATH', 'MULTIPLY_ADD')
                amount = getattr(layer, 'amount_' + role)
                inverse = getattr(layer, 'invert_' + role)
                check(response.inputs[0], canvas.outputs['Alpha'])
                check(response.inputs[1], constant=-amount if inverse else amount)
                check(response.inputs[2], constant=amount if inverse else 0)
                driver = require('weight_' + role, 'MATH', 'MULTIPLY')
                check(driver.inputs[0], response.outputs[0])
                check(driver.inputs[1], opacity.outputs[0])
        if layer.canvases:
            gate = require('gate_opacity', 'MATH', 'MULTIPLY')
            check(gate.inputs[0], constant=paint_stack.effective_opacity(layer))
            check(gate.inputs[1], below, 1)
            for name, signal in (('gate_mask', mask), ('gate_effects', effects)):
                stage = require(name, 'MATH', 'MULTIPLY')
                check(stage.inputs[0], gate.outputs[0])
                check(stage.inputs[1], signal, 1)
                gate = stage
            for target in layer.canvases:
                texture = require('channel_' + target.name, 'TEX_IMAGE')
                if texture.image != target.image:
                    raise ValueError(f"{layer.name} has a replaced {target.name} canvas")
                response = require('weight_' + target.name, 'MATH', 'MULTIPLY')
                check(response.inputs[0], texture.outputs['Alpha'])
                check(response.inputs[1], gate.outputs[0])

        for output in layer.material_outputs:
            if not output.live:
                continue
            from bl_operators import material_channels
            role = output.name
            rgb = material_channels.definition(output).components == 3
            mix = require('output_' + role, 'MIX')
            if (mix.data_type != ('RGBA' if rgb else 'FLOAT') or
                    (rgb and (mix.blend_type != 'MIX' or mix.clamp_result))):
                raise ValueError(f"{layer.name} has an edited {role} output mix")
            amount = require('amount_' + role, 'MATH', 'MULTIPLY')
            painted = role in layer.canvases
            factor = require('weight_' + role, 'MATH') if painted else nodes['coverage']
            check(amount.inputs[0], factor.outputs[0])
            check(amount.inputs[1], constant=output.amount if output.enabled else 0)
            check(mix.inputs[0], amount.outputs[0])
            signal = None
            if painted or output.source == 'IMAGE':
                source = require(('channel_' if painted else 'source_') + role, 'TEX_IMAGE')
                if not painted and source.image != output.image:
                    raise ValueError(f"{layer.name} has a substituted {role} texture")
                signal = source.outputs[0]
                if not rgb:
                    red = require(('red_' if painted else 'component_') + role, 'SEPARATE_COLOR')
                    if red.mode != 'RGB':
                        raise ValueError(f"{layer.name} uses a different {role} color model")
                    check(red.inputs[0], signal)
                    signal = red.outputs[0]
            if role in {'normal', 'coat_normal'}:
                direction = require('direction_' + role, 'NORMAL_MAP')
                if direction.space != 'TANGENT' or direction.uv_map:
                    raise ValueError(f"{layer.name} has an edited normal map space")
                check(direction.inputs['Strength'], constant=1)
                check(direction.inputs['Color'], signal, (*((v+1)*.5 for v in output.vector), 1))
                signal = direction.outputs[0]
            elif role == 'emission':
                scale = require('energy_' + role, 'VECT_MATH')
                if scale.operation != 'SCALE':
                    raise ValueError(f"{layer.name} has an edited emission scale")
                check(scale.inputs[0], signal, tuple(output.color))
                check(scale.inputs['Scale'], constant=output.energy)
                signal = scale.outputs[0]
            elif painted and not rgb and output.range_max != 1:
                scale = require('scale_' + role, 'MATH', 'MULTIPLY')
                check(scale.inputs[0], signal)
                check(scale.inputs[1], constant=output.range_max)
                signal = scale.outputs[0]
            check(mix.inputs[7 if rgb else 3], signal, (*output.color, 1) if rgb else output.scalar)

        for role in paint_stack.CHANNELS:
            mix = require(role, 'MIX')
            driver = nodes.get('uv_' + role + '_weight') or nodes.get('weight_' + role) or opacity
            factor = None if getattr(layer, 'lock_' + role) else driver.outputs[0]
            check(mix.inputs[0], factor, 0)
            settings = getattr(layer, role + '_settings')
            rgba = role == 'color' or settings.blend != 'MIX'
            if (mix.data_type != ('RGBA' if rgba else 'FLOAT') or
                    (rgba and (mix.blend_type != settings.blend or mix.clamp_result))):
                raise ValueError(f"{layer.name} has an edited {role} blend")
            value = mix.inputs[7 if rgba else 3]
            if layer.raster:
                texture = require('raster_' + role, 'TEX_IMAGE')
                gate = require('weight_' + role, 'MATH', 'MULTIPLY')
                check(gate.inputs[0], opacity.outputs[0])
                check(gate.inputs[1], texture.outputs['Alpha'])
                check(value, texture.outputs['Color'])
                continue
            if 'filter_gate_' + role in nodes:
                filtered = require('filtered_' + role, 'TEX_IMAGE')
                audit_generated_image(stack, layer, filtered, role)
                gate = require('filter_gate_' + role, 'MIX')
                if gate.data_type != 'RGBA' or gate.blend_type != 'MIX':
                    raise ValueError(f"{layer.name} has an edited {role} filter gate")
                check(value, gate.outputs[2])
                check(gate.inputs[0], constant=1)
                check(gate.inputs[7], filtered.outputs['Color'])
                if gate.inputs[6].is_linked:
                    value = gate.inputs[6]
                else:
                    # Constant pigment stays on the mix socket under the generated link.
                    value = mix.inputs[7 if rgba else 3]
            owner = paint_stack.pattern_owner(layer, role)
            source_settings = getattr(layer, owner + '_settings')
            prefix = 'uv_' + role + '_'
            if source_settings.pattern != 'NONE':
                signal = pattern_signal(owner, source_settings)
                strength = require(prefix + 'strength', 'MATH', 'MULTIPLY_ADD')
                check(strength.inputs[0], signal)
                scale, offset = paint_stack.pattern_response(settings)
                check(strength.inputs[1], constant=scale)
                check(strength.inputs[2], constant=offset)
                if settings.use_pattern_as_mask:
                    weight = require(prefix + 'weight', 'MATH', 'MULTIPLY')
                    check(weight.inputs[0], (nodes.get('weight_' + role) or opacity).outputs[0])
                    check(weight.inputs[1], strength.outputs[0])
                else:
                    ramp = require(prefix + 'range', 'MIX')
                    if (ramp.data_type != ('RGBA' if role == 'color' else 'FLOAT') or
                            ramp.blend_type != 'MIX' or ramp.clamp_result or prefix + 'weight' in nodes):
                        raise ValueError(f"{layer.name} has an edited {role} range")
                    check(ramp.inputs[0], strength.outputs[0])
                    low = paint_stack.adjusted_value(layer, role, low=True)
                    check(ramp.inputs[6 if role == 'color' else 2],
                          constant=(*low, 1) if role == 'color' else low)
                    check(value, ramp.outputs[2 if role == 'color' else 0])
                    value = ramp.inputs[7 if role == 'color' else 3]
            elif prefix + 'weight' in nodes or prefix + 'range' in nodes:
                raise ValueError(f"{layer.name} has an unexpected {role} pattern")
            high = paint_stack.adjusted_value(layer, role)
            if role == 'color' and layer.pigment:
                pigment = require('pigment', 'TEX_IMAGE')
                if pigment.image != layer.pigment:
                    raise ValueError(f"{layer.name} has an edited pigment or an active draft")
                check(value, pigment.outputs['Color'])
            elif role == 'color' and layer.paint_rgb:
                check(value, canvas.outputs['Color'])
            elif role in layer.canvases:
                red = require('red_' + role, 'SEPARATE_COLOR')
                check(red.inputs[0], require('channel_' + role, 'TEX_IMAGE').outputs['Color'])
                source = red.outputs[0]
                if role == 'height':
                    signed = require('signed_paint', 'MATH', 'MULTIPLY_ADD')
                    check(signed.inputs[0], source)
                    check(signed.inputs[1], constant=2)
                    check(signed.inputs[2], constant=-1)
                    source = signed.outputs[0]
                check(value, source)
            elif role == 'height' and 'signed_height' in nodes:
                signed = require('signed_height', 'VALUE').outputs[0]
                check(value, signed)
                if signed.default_value != c_float(high).value:
                    raise ValueError(f"{layer.name} has an edited signed height")
            else:
                if value.type == 'RGBA':
                    high = (*high, 1) if role == 'color' else (high, high, high, 1)
                check(value, constant=high, stored=('filter_gate_' + role in nodes and value.node == mix))


def original_inputs(material):
    """Trace legacy outputs back to the artist sockets. Never guess through edited wiring."""
    tree = material.node_tree
    shader = paint_stack.principled(material)
    if not shader:
        raise ValueError("Restore the original Principled connection before migration")
    stack = material.paint_stack
    managed = {n for n in tree.nodes if n.get("paint_uid")}
    owned = {layer.uid for layer in stack.layers}
    if any(n.get("paint_uid") not in owned or not n.get("paint_role") for n in managed):
        raise ValueError("Unknown paint nodes require manual review")

    def source(socket):
        if len(socket.links) != 1 or socket.links[0].is_muted or not socket.links[0].is_valid:
            raise ValueError(f"Missing or muted paint link to {socket.node.name}")
        return socket.links[0].from_socket

    normal = shader.inputs["Normal"]
    bump = source(normal).node
    if bump.type != 'BUMP' or bump.get("paint_role") != "bump" or bump.mute:
        raise ValueError("The managed height connection was edited")
    managed.add(bump)
    restore = [(normal, bump.inputs["Normal"])]
    for role, name in paint_stack.CHANNELS.items():
        target = bump.inputs["Height"] if role == "height" else shader.inputs[name]
        base = target
        for layer in reversed(stack.layers):
            output = source(base)
            mix = output.node
            if (mix.type != 'MIX' or mix.mute or mix.get("paint_uid") != layer.uid or
                    mix.get("paint_role") != role or mix.data_type not in {'RGBA', 'FLOAT'}):
                raise ValueError(f"Edited {role} chain at {layer.name}")
            rgba = mix.data_type == 'RGBA'
            if output != mix.outputs[2 if rgba else 0] or (role == 'color' and not rgba):
                raise ValueError(f"Unexpected {role} mix socket at {layer.name}")
            base = mix.inputs[6 if rgba else 2]
        if role == "height":
            if base.is_linked:
                raise ValueError("An external height input needs a separate adapter")
        else:
            restore.append((target, base))
    from bl_operators import material_channels
    for role, name in material_channels.SOCKETS.items():
        live = [layer for layer in stack.layers if role in layer.material_outputs and layer.material_outputs[role].live]
        if not live:
            continue
        target = shader.inputs.get(name)
        if not target or target.type not in {'VALUE', 'RGBA', 'VECTOR', 'BOOLEAN'}:
            raise ValueError(f"{name} requires a dedicated shader adapter")
        if role == 'normal':
            # The prior normal feeds the bump, which in turn feeds the shader.
            restore.pop(0)
            base = bump.inputs['Normal']
        else:
            base = target
        for layer in reversed(live):
            output = source(base)
            mix = output.node
            rgb = target.type in {'RGBA', 'VECTOR'}
            if (mix.type != 'MIX' or mix.get('paint_uid') != layer.uid or
                    mix.get('paint_role') != 'output_' + role or output != mix.outputs[2 if rgb else 0]):
                raise ValueError(f"Edited {role} chain at {layer.name}")
            base = mix.inputs[6 if rgb else 2]
        if role in {'normal', 'coat_normal'}:
            original = source(base)
            if original.node in managed:
                if (original.node.type != 'NEW_GEOMETRY' or original.name != 'Normal' or
                        original.node.get('paint_role') != 'geometry_' + role):
                    raise ValueError(f"Edited original {role} input")
                # Removing managed geometry automatically restores the implicit normal.
                base = None
        if base and not base.is_linked and target.type == 'BOOLEAN' and base.default_value not in (0, 1):
            raise ValueError(f"{name} cannot preserve a fractional default")
        restore.append((target, base))
    allowed = {target for target, _ in restore}
    artist = {base for _, base in restore}
    for link in tree.links:
        if link.from_node in managed and link.to_node not in managed and link.to_socket not in allowed:
            raise ValueError("A managed output feeds additional artist nodes")
        if link.from_node not in managed and link.to_node in managed and link.to_socket not in artist:
            raise ValueError("An artist link enters a managed operation")
        if link.to_socket in artist and (link.from_node in managed or link.is_muted):
            raise ValueError("Ambiguous original shader connection")
        if (link.from_node in managed or link.to_node in managed) and (link.is_muted or not link.is_valid):
            raise ValueError("A managed paint link is muted or invalid")
    audit_layer_inputs(stack, managed)
    return managed, restore


def detach_outputs(material):
    managed, restore = original_inputs(material)
    tree = material.node_tree
    for target, base in restore:
        if base is None:
            continue
        if base.is_linked:
            tree.links.new(base.links[0].from_socket, target)
        elif target.type == 'BOOLEAN':
            target.default_value = bool(base.default_value)
        elif target.type == 'VECTOR' and base.type == 'RGBA':
            target.default_value = base.default_value[:3]
        elif target.type == 'VALUE' and base.type == 'RGBA':
            target.default_value = base.default_value[0]
        else:
            target.default_value = base.default_value
    for node in managed:
        tree.nodes.remove(node)


def curve_points(effect):
    from bl_operators.material_effects import curve_node
    node = curve_node(effect)
    if node.bl_idname != 'ShaderNodeFloatCurve' or effect.curve_tree.animation_data:
        raise ValueError(f"{effect.name} requires a static float curve")
    curve = node.mapping
    if (curve.clip_min_x, curve.clip_max_x, curve.clip_min_y, curve.clip_max_y) != (0, 1, 0, 1):
        raise ValueError(f"{effect.name} has custom curve bounds")
    handles = {'AUTO': 0, 'VECTOR': 1, 'AUTO_CLAMPED': 2}
    points = [(*point.location, handles[point.handle_type], 0) for point in curve.curves[0].points]
    if (not 2 <= len(points) <= 1024 or len({p[0] for p in points}) != len(points) or
            not all(isfinite(x) and abs(x) <= 10000 for p in points for x in p[:2])):
        raise ValueError(f"{effect.name} has invalid curve points")
    return points


def filter_parameters(effect):
    if effect.kind == 'CURVE':
        return float(effect.curve_tree.nodes['Response'].mapping.extend == 'EXTRAPOLATED'), 0, 0
    if effect.kind == 'FILL':
        if effect.mapping != 'NONE':
            return None
        return tuple(effect.tint) if effect.target == 'LAYER' and effect.channel == 'color' else (effect.value,) * 3
    if effect.kind == 'LEVELS':
        return effect.black, effect.white, effect.gamma
    if effect.kind == 'COLOR':
        return effect.exposure, effect.contrast, effect.saturation
    if effect.kind in {'BLUR', 'SHARPEN'}:
        return effect.radius, effect.amount, float(effect.wrap)
    return None


def checked_history(stack, image):
    """Check integrity and bounds before decoding strokes or allocating any image copies."""
    from bl_operators import material_history as history

    numbers = tuple(paint_stack.tile_numbers(stack))
    if stack.resolution ** 2 * len(numbers) * 52 > 1024**3:
        raise ValueError(f"{image.name}: recorded canvas exceeds the replay budget")
    try:
        data = history.verify(image)
        original = data['base']
        if (original == image or original.is_dirty or not original.packed_files or
                original.is_missing or getattr(original, 'animation_data', None) or history.KEY in original):
            raise ValueError(f"{image.name}: restore a packed independent original")
        count = data['count']
        if not isinstance(count, int) or not 0 <= count <= 2048:
            raise ValueError(f"{image.name}: invalid stroke count")
        if history.last_checkpoint(data) >= 0:
            raise ValueError(f"{image.name}: keep raster checkpoints in the original project")
        if getattr(image, 'animation_data', None) or image.get("gu_stroke_end", count) != count:
            raise ValueError(f"{image.name}: animated history requires path migration")
        if "_gu_native_dabs" in image:
            raise ValueError(f"{image.name}: ambiguous recorded history")
        return data
    except (AttributeError, KeyError, TypeError) as error:
        raise ValueError(f"{image.name}: damaged recorded history ({error})") from error


def convert_history(stack, image, copy, originals):
    """Resolve legacy brush dynamics once. Native replay must match before publishing."""
    import numpy as np
    from bl_operators import material_history as history, material_strokes as strokes

    source = checked_history(stack, image)
    original = source['base']
    if original not in originals:
        originals[original] = original.copy()
    result = dict(version=1, base=originals[original], count=source['count'])
    remaining = 256 * 1024**2
    for index in range(source['count']):
        record = source[history.entry(index)]
        tx = strokes.decode(record)
        role = tx['target']['role']
        if (tx['tool'] != 'DRAW' or tx['space'] not in {'UV', 'SURFACE'} or
                tx['blend'] not in {'MIX', 'ERASE_ALPHA'} or tx['target']['resolution'] != stack.resolution or
                role not in {'Coverage', 'Pigment', 'Mask', 'Effect'}):
            raise ValueError(f"{image.name}: unsupported recorded stroke {index + 1}")
        color = tx['color'] if role == 'Pigment' else (1, 1, 1)
        header = np.array([*color, 1, tx['erase'], record['enabled'], 0], np.float32)
        # Rendering over transparent float pixels yields the unquantized coverage,
        # including pressure, scatter, surface occlusion and island padding.
        tx['erase'] = False
        segments = [header]
        count = 0
        for number in paint_stack.tile_numbers(stack):
            buffer = np.zeros((stack.resolution, stack.resolution, 4), np.float32)
            strokes.apply(tx, buffer, number, floating=True)
            alpha = buffer[..., 3]
            count += np.count_nonzero(alpha)
            if count > 1048576 or header.nbytes + count * 16 > remaining:
                raise ValueError(f"{image.name}: recorded stroke exceeds native replay limits")
            y, x = np.nonzero(alpha)
            texels = np.empty((len(x), 4), np.float32)
            texels[:, 0], texels[:, 1], texels[:, 2], texels[:, 3] = x, y, number, alpha[y, x]
            segments.append(texels.ravel())
        if not count:
            raise ValueError(f"{image.name}: recorded stroke has no coverage")
        result[str(index)] = np.concatenate(segments)
        remaining -= result[str(index)].nbytes
    copy["_gu_native_dabs"] = result
    del copy[history.KEY]
    if "gu_stroke_end" in copy:
        del copy["gu_stroke_end"]


UV_GENERATORS = {'NOISE', 'SCRATCH', 'SKIN', 'PORES', 'VEINS', 'RIDGES', 'WEAVE', 'WOOD'}


def uv_settings(effect, reference_size):
    if reference_size is None or not isfinite(reference_size) or reference_size <= 0:
        raise ValueError(f"{effect.name} requires a positive reference size for UV spacing")
    frequency = min(4096, reference_size / effect.size * effect.scale / 8.)
    if not isfinite(effect.angle) or frequency <= 0:
        raise ValueError(f"{effect.name} has invalid UV settings")
    # Preserve the low bits used to sample the legacy noise lattice.
    high = c_float(frequency).value
    return high, effect.seed, effect.angle, frequency - high


ACCUMULATION = {'DUST', 'SNOW', 'MUD', 'MOSS', 'RUNOFF'}
POSITION_MASKS = {'ELEVATION', 'MUD', 'MOSS'}
DIRECTION_MASKS = {'SLOPE', 'DIRECTIONAL', 'HIGHLIGHT', 'ELEVATION', 'STREAKS'} | ACCUMULATION
MAPPED_DETAILS = {'CHIPS', 'EXPOSE', 'OXIDE', 'SEAM', 'HIGHLIGHT', 'STREAKS'} | ACCUMULATION


def extra_maps(stack, mapped):
    if mapped in ACCUMULATION:
        if mapped == 'RUNOFF' or mapped in POSITION_MASKS:
            yield 'POSITION'
        if any(m.name == 'AO' or m.name.startswith('AO.') for m in stack.maps):
            yield 'AO'


BAKED_GENERATORS = {
    **dict.fromkeys(ACCUMULATION, 'NORMAL'), 'ELEVATION': 'POSITION', 'STREAKS': 'POSITION',
    'CHIPS': 'CURVATURE', 'EXPOSE': 'CURVATURE', 'OXIDE': 'CAVITY', 'SEAM': 'CURVATURE',
    'EDGE_BREAK': 'CURVATURE', 'HIGHLIGHT': 'NORMAL',
    'SLOPE': 'NORMAL', 'DIRECTIONAL': 'NORMAL',
    'EDGE': 'CURVATURE', 'WEAR': 'CURVATURE', 'RECESS': 'CAVITY', 'DIRT': 'CAVITY',
    'THICKNESS': 'THICKNESS', 'MATERIAL_ID': 'MATERIAL_ID',
}


def map_input(effect):
    if (effect.version != 1 or effect.target != 'MASK' or
            effect.anchor_uid or effect.frozen):
        return None
    if effect.kind == 'GENERATOR' and effect.generator in (BAKED_GENERATORS.keys() | UV_GENERATORS):
        return effect.generator
    if effect.kind == 'MAP' and effect.map_role:
        return 'MAP'
    if effect.kind == 'SOURCE' and effect.map_role in {'AO', 'CAVITY', 'CURVATURE'}:
        return 'LEVEL_MAP'
    return None


def check_generator(stack, effect, role, world_matrix):
    from bl_operators import material_generators, paint_maps
    from bl_operators.material_bake import map_key
    if effect.generator in DIRECTION_MASKS:
        if effect.world:
            if world_matrix is None:
                raise ValueError(f"{effect.name} requires an explicit world-space transform")
            matrix = world_matrix.to_3x3()
            if not all(isfinite(x) for row in matrix for x in row) or not matrix.determinant():
                raise ValueError(f"{effect.name} requires an invertible world-space transform")
        length = hypot(*effect.direction)
        if not isfinite(length) or length <= 1e-8:
            raise ValueError(f"{effect.name} requires a finite nonzero direction")
    if role == 'MATERIAL_ID' and not 0 <= effect.selection <= 16777215:
        raise ValueError(f"{effect.name} requires an exactly representable ID")
    if effect.generator not in material_generators.CREASE_GENERATORS:
        return
    for number in paint_stack.tile_numbers(stack):
        entry = stack.maps.get(map_key(role, number))
        if (material_generators.baked_source(entry, effect) or
                (entry.signature.startswith(paint_maps.CREASE_SIGNATURES[role]) and
                 effect.crease_radius == paint_maps.CREASE_RADIUS)):
            continue
        raise ValueError(f"{effect.name} requires a current {role} bake at its own radius")


def style_maps(style):
    if style.edge or style.cavity:
        yield 'CURVATURE'
    if style.lighting:
        yield 'LIGHT'


def map_tiles(stack, role):
    from bl_operators.material_bake import map_key
    for number in paint_stack.tile_numbers(stack):
        entry = stack.maps.get(map_key(role, number))
        image = entry.image if entry and not entry.stale else None
        if (not image or not image.packed_files or image.is_missing or image.is_dirty or
                image.size[:] != (stack.resolution, stack.resolution) or image.channels != 4):
            raise ValueError(f"Rebake and pack {role} on tile {number}")
        yield number, image


def projection_mode(stack, effect):
    obj = stack.source_object
    uv = effect.uv_map or (obj.data.uv_layers.active.name if obj and obj.data.uv_layers.active else '')
    if effect.mapping == 'UV' and uv and uv == stack.uv_map:
        return 0
    if not obj or not obj.data.uv_layers.active or obj.data.uv_layers.active.name != stack.uv_map:
        raise ValueError(f"{effect.name} requires the original active UV map")
    if not any(slot.material == stack.id_data for slot in obj.material_slots):
        raise ValueError(f"{effect.name} requires the original material assignment")
    if effect.mapping == 'UV':
        if not uv or uv not in obj.data.uv_layers:
            raise ValueError(f"{effect.name} requires the alternate UV map")
        return 1
    if min(axis.xyz.length for axis in obj.matrix_world.col[:3]) < 1e-8:
        raise ValueError(f"{effect.name} requires nonzero object scale")
    return 2 if effect.mapping == 'OBJECT' else 3


def projection_map(stack, uv_name, normals):
    """Bind the legacy mesh at import. Keep transformations and texture sampling editable."""
    import numpy as np
    from bl_operators import paint_maps
    obj = stack.source_object
    mesh = obj.data
    slots = {i for i, slot in enumerate(obj.material_slots) if slot.material == stack.id_data}
    axes = np.linalg.norm(np.asarray(obj.matrix_world, np.float32)[:3, :3], axis=0)
    size = stack.resolution
    image = paint_stack.new_canvas(stack, 'Projection Normals' if normals else 'Projection Coordinates',
                                   floating=True)
    try:
        image.alpha_mode = 'CHANNEL_PACKED'
        for tile in paint_stack.tile_numbers(stack):
            values = np.zeros((size, size, 4), np.float32)
            for y, x, tri, weights in paint_maps.fragments(mesh, slots, size, tile):
                if uv_name:
                    uv = mesh.uv_layers[uv_name].uv
                    data = weights @ np.array([uv[i].vector[:] for i in tri.loops])
                elif normals:
                    data = (weights @ np.array([mesh.corner_normals[i].vector[:] for i in tri.loops])) / axes
                else:
                    data = (weights @ np.array([mesh.vertices[i].co[:] for i in tri.vertices])) * axes
                values[y, x, :data.shape[1]] = data
                values[y, x, 3] = 1
            if not np.isfinite(values).all():
                raise ValueError("Invalid projection data")
            paint_stack.tile_buffer(image, tile).pixels.foreach_set(values.ravel())
        image.update()
        image.pack()
        return image
    except Exception:
        bpy.data.images.remove(image)
        raise


def copy_map(stack, role):
    """Combine legacy per-tile IDs without color conversion or alpha association."""
    import numpy as np
    image = paint_stack.new_canvas(stack, role, floating=True)
    try:
        image.alpha_mode = 'CHANNEL_PACKED'
        data = np.empty(stack.resolution ** 2 * 4, np.float32)
        for number, source in map_tiles(stack, role):
            source.pixels.foreach_get(data)
            if not np.isfinite(data).all():
                raise ValueError(f"Invalid {role} values on tile {number}")
            paint_stack.tile_buffer(image, number).pixels.foreach_set(data)
        image.update()
        image.pack()
        return image
    except Exception:
        bpy.data.images.remove(image)
        raise


def action_bindings(adt):
    """Include muted strips so restoring a track cannot reactivate legacy paths."""
    def clips(strips):
        for strip in strips:
            if strip.type == 'META':
                yield from clips(strip.strips)
            elif strip.type == 'CLIP':
                yield strip
    if adt.action:
        yield adt
    for track in adt.nla_tracks:
        yield from clips(track.strips)


def bound_curves(action, slot):
    for layer in action.layers:
        for strip in layer.strips:
            bag = strip.channelbag(slot)
            if bag:
                yield from bag.fcurves


def animation_paths(material):
    """Only remap properties with identical units, bounds and meaning."""
    adt = material.animation_data
    if not adt:
        return {}
    if adt.use_tweak_mode:
        raise ValueError("Finish NLA editing before migration")
    stack = material.paint_stack
    destinations = {}

    def add(owner, prop, uid, field='opacity', size=1, start=0):
        for i in range(size):
            destinations[owner.path_from_id(prop), i] = uid, field, start + i

    for group in stack.groups:
        add(group, 'opacity', group_id(group))
    for layer in stack.layers:
        add(layer, 'opacity', layer.uid)
        from bl_operators.material_channels import definition
        for output in layer.material_outputs:
            role = 'tangent_normal' if output.name == 'normal' else output.name
            uid = key(layer.uid, 'output/' + role)
            add(output, 'amount', uid)
            size = definition(output).components
            if output.name in layer.canvases:
                if size == 1:
                    add(output, 'range_max', uid, 'value', start=3)
                elif role == 'emission':
                    add(output, 'energy', uid, 'value', start=3)
            elif output.source == 'IMAGE':
                if role == 'emission':
                    add(output, 'energy', key(key(uid, 'binding'), 'image'), 'value')
            elif size == 1:
                add(output, 'scalar', uid, 'value')
            elif role in {'tangent_normal', 'coat_normal'}:
                add(output, 'vector', uid, 'value', size)
            else:
                add(output, 'color', uid, 'value', size)
                if role == 'emission':
                    add(output, 'energy', uid, 'value', start=3)
        for role in paint_stack.CHANNELS:
            settings = getattr(layer, role + '_settings')
            size = 3 if role == 'color' else 1
            add(layer, role, settings.uid or key(layer.uid, role), 'value', size)
            if settings.pattern in surface_patterns.UV_KEYS:
                add(settings, 'scale', key(layer.uid, 'pattern/' + role), 'value')
            owner = paint_stack.pattern_owner(layer, role)
            if getattr(layer, owner + '_settings').pattern != 'NONE':
                reference = key(layer.uid, 'reference/' + role)
                add(settings, 'strength', reference)
                add(layer, 'low_' + role, reference, 'value', size)
        for index, field in enumerate(('exposure', 'saturation', 'roughness_offset')):
            add(layer, field, key(layer.uid, 'adjust'), 'value', start=index)
        for effect in layer.effects:
            if effect.kind in {'GENERATOR', 'SOURCE'}:
                add(effect, 'strength', effect.uid)
            else:
                add(effect, 'mix', effect.uid)
    paths = {}
    for curve in adt.drivers:
        path = curve.data_path, curve.array_index
        driver = curve.driver
        if path not in destinations or driver.use_self or not driver.is_valid or (
                driver.type == 'SCRIPTED' and not driver.is_simple_expression):
            raise ValueError(f"Unsupported material driver {curve.data_path}")
        paths[path] = destinations[path]
        for variable in driver.variables:
            for target in variable.targets:
                if variable.type == 'CONTEXT_PROP':
                    continue
                if not target.id or target.id.is_missing or target.id == material.node_tree:
                    raise ValueError(f"Unresolved material driver target {variable.name}")
                if variable.type != 'SINGLE_PROP':
                    continue
                try:
                    target.id.path_resolve(target.data_path)
                except ValueError as error:
                    raise ValueError(f"Unresolved material driver path {target.data_path}") from error
                # Reading another paint RNA property from this same material
                # creates a dependency cycle through PARAMETERS_EVAL. Custom
                # properties have independent dependency graph relations.
                if target.id == material and not target.data_path.startswith('["'):
                    raise ValueError(f"Unsupported material driver input {target.data_path}")
    for binding in action_bindings(adt):
        if not binding.action or not binding.action_slot:
            raise ValueError("Missing animated material action slot")
        for curve in bound_curves(binding.action, binding.action_slot):
            path = (curve.data_path, curve.array_index)
            if path not in destinations:
                raise ValueError(f"Unsupported material animation path {curve.data_path}")
            paths[path] = destinations[path]
    return paths


def copy_animation(material, result):
    if not material.animation_data:
        return
    paths = animation_paths(material)
    for original, curve in zip(material.animation_data.drivers, result.animation_data.drivers, strict=True):
        uid, field, index = paths[original.data_path, original.array_index]
        curve.data_path = result.native_paint.entries[uid].path_from_id(field)
        curve.array_index = index
        for source, var in zip(original.driver.variables, curve.driver.variables, strict=True):
            for old, target in zip(source.targets, var.targets, strict=True):
                if old.id != material:
                    continue
                target.id = result
    copies = {}
    slots = {}
    try:
        # One copied action per original, even if several strips use different slots.
        for original, binding in zip(action_bindings(material.animation_data),
                                     action_bindings(result.animation_data), strict=True):
            source = original.action
            if source not in copies:
                copies[source] = source.copy()
            action = copies[source]
            key = source, original.action_slot.identifier
            if key not in slots:
                slot = next(slot for slot in action.slots if slot.identifier == key[1])
                for curve in bound_curves(action, slot):
                    uid, field, index = paths[curve.data_path, curve.array_index]
                    target = result.native_paint.entries[uid]
                    curve.data_path = target.path_from_id(field)
                    curve.array_index = index
                slots[key] = slot
            binding.action = action
            binding.action_slot = slots[key]
    except Exception:
        for action in copies.values():
            bpy.data.actions.remove(action)
        raise


def supported_pattern(settings):
    if settings.kind != 'IMAGE':
        return settings.kind in paint_stack.SURFACE_KINDS and not settings.image
    image = settings.image
    return (image and not image.library and not image.is_dirty and not image.is_missing and
            image.packed_file and image.source in {'FILE', 'GENERATED'} and
            not image.is_multiview and
            image.colorspace_settings.name in {'sRGB', 'Non-Color', 'Linear Rec.709'} and
            '_gu_history' not in image and '_gu_native_dabs' not in image)


def designer_roles(plan):
    """Trace sparse bundle membership without running source nodes or baking maps."""
    from functools import lru_cache

    @lru_cache(None)
    def members(graph, port):
        node = port.node
        if node in graph.groups:
            child = graph.groups[node]
            return members(child, child.sinks[port.name])
        op = getattr(node, 'op', '')
        if op not in {'BUNDLE', 'HEIGHT_BLEND', 'OVERRIDE', 'WEATHER'}:
            raise ValueError(f"{node.name} needs a supported material output")
        roles = set()
        for socket, source in graph.steps[node].items():
            if source and source.kind == 'MATERIAL':
                roles.update(members(graph, source))
            elif source and op in {'BUNDLE', 'OVERRIDE'}:
                roles.add(socket.name.lower())
            elif not source and socket.kind == 'MATERIAL':
                raise ValueError(f"{node.name} needs its original {socket.name} input")
        if not roles:
            raise ValueError(f"{node.name} needs a connected channel")
        return roles

    result = set()
    for key, port in plan.sinks.items():
        roles = members(plan, port) if port.kind == 'MATERIAL' else {key}
        if result & roles:
            raise ValueError("Duplicate Designer channel " + min(result & roles))
        result.update(roles)
    return result


def designer_inputs(layer, *, mask=False):
    from bl_operators import material_channels, material_graph, material_parameters as controls
    tree = layer.get('graph_source')
    if (not tree or getattr(tree, 'bl_idname', None) != 'MaterialDesignerTree' or
            (mask and layer.get('graph_kind') != 'mask') or
            (not mask and (not layer.raster or layer.get('graph_kind') not in {'material', 'fill', 'filter'}))):
        raise ValueError(f"{layer.name} needs its original material or fill graph")
    plan = material_graph.Plan(tree)
    channels = designer_roles(plan)
    if layer['graph_kind'] == 'filter' and (layer.group or 'color' not in channels):
        raise ValueError(f"{layer.name} needs a top-level color filter")
    extra = channels & material_channels.BUILTIN.keys()
    if not mask:
        if layer['graph_kind'] == 'fill':
            extra &= {layer.get('graph_channel')}
        elif layer['graph_kind'] == 'filter':
            extra.clear()
        if (extra != {item.name for item in layer.material_outputs} or
                any(item.source != 'IMAGE' or not item.image or not item.image.is_float or
                    item.image.alpha_mode != 'CHANNEL_PACKED' for item in layer.material_outputs)):
            raise ValueError(f"{layer.name} needs its original Designer outputs")
    for role in sorted(plan.roles):
        tuple(map_tiles(layer.id_data.paint_stack, role))
    if layer['graph_kind'] == 'material' and channels - set(paint_stack.CHANNELS) - extra:
        raise ValueError(f"{layer.name} needs additional graph outputs or mesh maps")
    if layer.get('graph_channel') and layer['graph_channel'] not in channels:
        raise ValueError(f"{layer.name} needs its original fill channel")
    seen = set()

    def audit(source):
        if source in seen:
            return
        seen.add(source)
        if source.animation_data or source.library:
            raise ValueError("Convert only local static Designer definitions")
        for node in source.nodes:
            if node.bl_idname == 'MaterialDesignerGroup' and node.child:
                audit(node.child)
            image = getattr(node, 'image', None)
            if image and (image.library or not image.packed_files or image.is_missing or image.is_dirty):
                raise ValueError(f"{image.name} needs a packed Designer source")
    audit(tree)
    values = {key: layer[key] for key in layer.keys()
              if len(key) == 32 and all(c in '0123456789abcdef' for c in key)}
    valid, removed = controls.migrate(tree, values)
    if removed:
        raise ValueError(f"{layer.name} has unresolved graph controls")
    return tree, valid


def stamp_recipe(layer):
    from array import array
    from bl_operators import material_surface_tools as tools
    try:
        saved = tools.source.description(layer)
        settings, points = saved['options'], saved['handles']
        if (not layer.raster or saved['tool'] != 'STAMP' or not 1 <= len(points) <= 256 or
                len(settings['tint']) != 3 or '_gu_native_stamp' in layer.coverage):
            raise ValueError
        index = [item[0] for item in tools.source.stamps.STAMPS].index(settings['mark'])
        recipe = array('d', [1, 5, 0, 0, 0, 0, 0, settings['width'], 1, 0, 0, 0,
                            index, settings['rotation'], settings['relief'], settings['pressure_height'],
                            *settings['tint'], len(points)])
        for point in points:
            if len(point['vertices']) != 3 or len(point['weights']) != 3:
                raise ValueError
            recipe.extend([0, point['face'], *point['vertices'], *point['weights'], point.get('pressure', 1)])
        tools.decode_stamp(recipe, layer.opacity)
        return recipe
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError) as error:
        raise ValueError(f"{layer.name} needs a valid stamp placement") from error


def optional_output(stack, layer, output):
    """Validate before allocating the copy. A live shader needs its own socket audit."""
    from bl_operators import material_channels
    descriptor = material_channels.definition(output)
    if output.live and output.name not in material_channels.SOCKETS:
        raise ValueError(f"{layer.name} needs a dedicated {output.name} shader adapter")
    if output.live and output.name == 'normal' and output.source == 'IMAGE' and output.convention == 'DIRECTX':
        raise ValueError(f"{layer.name} has inconsistent shader and export normal conventions")
    if output.name in layer.canvases:
        image = layer.canvases[output.name].image
        if (output.source == 'IMAGE' or not image or image.library or image.is_float or
                getattr(image, 'animation_data', None) or image.colorspace_settings.is_data != (descriptor.encoding != 'SCENE_LINEAR') or
                paint_stack.image_tiles(image) != tuple(paint_stack.tile_numbers(stack)) or
                len(image.packed_files) != len(paint_stack.image_tiles(image)) or
                any(paint_stack.tile_buffer(image, tile).size[:] != (stack.resolution, stack.resolution)
                    for tile in paint_stack.image_tiles(image))):
            raise ValueError(f"{layer.name} requires a packed byte canvas for {output.label}")
    if output.name == 'ao' and any(m.name.split('.')[0] == 'AO' for m in stack.maps):
        tuple(map_tiles(stack, 'AO'))
    if output.source == 'IMAGE':
        image = output.image
        if (not image or not image.packed_files or image.library or image.is_missing or image.is_dirty or
                image.source not in {'FILE', 'GENERATED', 'TILED'} or '_gu_history' in image or
                getattr(image, 'animation_data', None) or (image.source == 'TILED' and len(image.tiles) != len(image.packed_files))):
            raise ValueError(f"{layer.name} requires packed independent {output.label} images")
        if image.source == 'TILED' and paint_stack.image_tiles(image) != tuple(paint_stack.tile_numbers(stack)):
            raise ValueError(f"{layer.name} needs matching tiles for {output.label}")
        for tile in paint_stack.tile_numbers(stack):
            material_channels._source(output, stack, tile)
    elif output.name == 'normal':
        material_channels._source(output, stack, 1001)
    return descriptor


def add_output(native, stack, layer, output, duplicate):
    from bl_operators import material_channels
    desc = material_channels.definition(output)
    role = 'tangent_normal' if output.name == 'normal' else output.name
    channel = native.add('CHANNEL', role=role, name=output.label, parent_uid=layer.uid,
                         uid=key(layer.uid, 'output/' + role))
    channel.locked = not output.enabled
    channel.opacity = output.amount
    binding = native.add('EFFECT', role='OUTPUT.' + role, parent_uid=layer.uid,
                         uid=key(channel.uid, 'binding'))
    default = desc.default * 3 if desc.components == 1 else desc.default
    binding.value = (*default, 1)
    binding.shader_output = output.live
    canvas = layer.canvases.get(output.name)
    if canvas:
        scale = output.range_max if desc.components == 1 else output.energy if output.name == 'emission' else 1
        channel.value = (0, 0, 0, scale)
        target = native.add('TARGET', image=duplicate(canvas.image), parent_uid=channel.uid,
                            uid=key(layer.uid, 'target/' + role))
        if layer == stack.active and canvas.image == paint_stack.layer_canvas(layer):
            native.select(target.uid)
    elif output.source == 'IMAGE':
        target = native.add('TARGET', role='OUTPUT_IMAGE', image=duplicate(output.image),
                            parent_uid=binding.uid, uid=key(binding.uid, 'image'))
        target.locked = True
        target.invert = output.name == 'normal' and output.convention == 'DIRECTX'
        target.value = (output.energy, 0, 0, 0)
    elif role == 'emission':
        channel.value = (*output.color, output.energy)
    elif role in {'tangent_normal', 'coat_normal'}:
        channel.signed_normal = True
        channel.value = (*output.vector, 1)
    else:
        value = material_channels._source(output, stack, 1001)
        if desc.components == 1:
            value = (value,) * 3
        channel.value = (*value, 1)


def issues(material, *, reference_size=None, bounds=None, world_matrix=None):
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
    for override in stack.delivery.overrides:
        image = override.image
        if (not image or not image.packed_files or image.is_dirty or image.is_missing or
                image.source not in {'GENERATED', 'FILE', 'TILED'} or '_gu_history' in image or
                (image.source == 'TILED' and len(image.tiles) != len(image.packed_files))):
            yield "Pack all texture set overrides before converting"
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
            if (node.interpolation != 'Linear' or node.projection != 'FLAT' or
                    node.extension != 'REPEAT' or node.inputs[0].is_linked):
                yield f"{node.name} has edited image mapping"
            if not any(output.is_linked for output in node.outputs):
                yield f"{node.name} is disconnected"
    try:
        original_inputs(material)
    except ValueError as error:
        yield str(error)
    yield from _data_issues(material, reference_size, bounds, world_matrix)


def _data_issues(material, reference_size, bounds, world_matrix):
    stack = material.paint_stack
    seen_sculpt = set()
    for entry in stack.sculpt_maps:
        image = entry.image
        if (entry.name not in {'Sculpt Relief', 'Sculpt Wear', 'Sculpt Cavity', 'Sculpt Tangent'} or
                entry.name in seen_sculpt or not image or not image.is_float or
                image.is_missing or image.is_dirty or image.library or
                paint_stack.image_tiles(image) != tuple(paint_stack.tile_numbers(stack)) or
                len(image.packed_files) != len(paint_stack.image_tiles(image))):
            yield f"{entry.name} needs independent packed sculpt tiles"
        seen_sculpt.add(entry.name)
    yield from group_issues(stack)
    ids = {group_id(group) for group in stack.groups}
    for layer in stack.layers:
        if not layer.uid or layer.uid in ids:
            yield f"{layer.name} has a missing or duplicate identity"
        ids.add(layer.uid)
        folders = set()
        for effect in layer.effects:
            if effect.kind == 'FOLDER':
                if (effect.version != 1 or effect.target != 'MASK' or
                        not effect.mask_group or effect.mask_group in folders):
                    yield f"{layer.name} has an invalid or duplicate mask folder"
                folders.add(effect.mask_group)
        for effect in layer.effects:
            if effect.kind == 'FOLDER':
                continue
            if effect.mask_group and (effect.target != 'MASK' or effect.mask_group not in folders):
                yield f"{effect.name} requires a valid mask folder"
            mapped = map_input(effect)
            if mapped:
                try:
                    if mapped in UV_GENERATORS:
                        uv_settings(effect, reference_size)
                        continue
                    if mapped in POSITION_MASKS and (
                            bounds is None or len(bounds) != 3 or
                            not all(isfinite(x) and 0 <= x <= 3.4e38 for x in bounds)):
                        raise ValueError(f"{effect.name} requires three local bounds extents")
                    for extra in extra_maps(stack, mapped):
                        tuple(map_tiles(stack, extra))
                    if mapped in MAPPED_DETAILS:
                        uv_settings(effect, reference_size)
                    if mapped == 'EDGE_BREAK' and effect.noise and uv_settings(effect, reference_size)[0] < .01:
                        raise ValueError(f"{effect.name} requires a breakup scale of at least 0.01")
                    role = BAKED_GENERATORS.get(mapped, effect.map_role)
                    tuple(map_tiles(stack, role))
                    if mapped in BAKED_GENERATORS:
                        check_generator(stack, effect, role, world_matrix)
                except ValueError as error:
                    yield str(error)
                continue
            if effect.version == 1 and effect.kind == 'FILL' and effect.mapping in {'UV', 'OBJECT', 'TRIPLANAR'}:
                try:
                    projection_mode(stack, effect)
                except ValueError as error:
                    yield str(error)
                image = effect.texture
                if (not image or not image.packed_files or image.is_missing or image.is_dirty or
                        image.source not in {'FILE', 'GENERATED'} or image.channels != 4 or
                        not all(image.size) or '_gu_history' in image):
                    yield f"{effect.name} requires a packed single UV texture"
                if not all(isfinite(x) and abs(x) <= 10000 for x in (*effect.tiling, *effect.offset)):
                    yield f"{effect.name} has an invalid UV transform"
                continue
            if effect.version == 1 and effect.kind == 'CURVE':
                try:
                    curve_points(effect)
                except ValueError as error:
                    yield str(error)
                continue
            if effect.version == 1 and filter_parameters(effect) is not None:
                continue
            if (effect.version == 1 and effect.target == 'MASK' and
                    effect.frozen and effect.kind in {'PAINT', 'SOURCE', 'GRAPH'}):
                image = effect.frozen
                if effect.kind == 'GRAPH':
                    try:
                        designer_inputs(effect, mask=True)
                    except ValueError as error:
                        yield str(error)
                if (image.is_dirty or not image.packed_files or image.is_missing or
                        (effect.kind != 'PAINT' and '_gu_history' in image)):
                    yield f"{effect.name} requires an independent packed mask"
                continue
            source = next((e for e in stack.layers if e.uid == effect.anchor_uid), None)
            if (not source or effect.kind != 'SOURCE' or effect.frozen or
                    effect.anchor_channel not in ('coverage', *paint_stack.CHANNELS) or
                    effect.target != 'MASK' or effect.version != 1):
                yield f"{layer.name} needs advanced effect support"
        if layer.pattern.kind != 'NONE':
            source = layer.pattern
            obj = stack.source_object
            if (not supported_pattern(source) or
                    not obj or not obj.data.uv_layers.active or obj.data.uv_layers.active.name != stack.uv_map or
                    (source.mapping == 'UV' and source.uv_map and source.uv_map not in obj.data.uv_layers)):
                yield f"{layer.name} needs a supported pattern and its original surface"
        if (layer.pattern.kind != 'NONE' or layer.baked_mask) and (layer.canvases or layer.fill or layer.paint_rgb):
            yield f"{layer.name} has conflicting coverage sources"
        if layer.pigment and (not layer.pigment.is_float or layer.paint_rgb or layer.fill):
            yield f"{layer.name} requires separate float pigment and coverage"
        if layer.is_filter:
            style = layer.style
            if (not layer.pigment or layer.group or style.seed > 16777215 or
                    layer.color_settings.pattern != 'NONE'):
                yield f"{layer.name} needs advanced stylization bindings"
            for role in style_maps(style):
                try:
                    tuple(map_tiles(stack, role))
                except ValueError as error:
                    yield str(error)
        if layer.raster:
            from bl_operators.material_flatten import stored
            images = stored(layer)
            if (set(images) != {*paint_stack.CHANNELS, 'signal'} or
                    layer.canvases or layer.paint_rgb or layer.pigment or layer.baked_mask or
                    layer.pattern.kind != 'NONE' or layer.is_filter or
                    any(getattr(layer, role + '_settings').pattern != 'NONE' for role in paint_stack.CHANNELS) or
                    any(e.target != 'MASK' for e in layer.effects)):
                yield f"{layer.name} needs independent raster fields"
            for role, image in images.items():
                if (not image or not image.is_float or image.alpha_mode != 'CHANNEL_PACKED' or
                        '_gu_history' in image or image.library):
                    yield f"{layer.name} requires packed straight float raster {role}"
        if 'graph_source' in layer or 'graph_kind' in layer:
            try:
                designer_inputs(layer)
            except ValueError as error:
                yield str(error)
        if layer.get('gu_surface_tool') == 'STAMP':
            try:
                stamp_recipe(layer)
            except ValueError as error:
                yield str(error)
        names = [target.name for target in layer.canvases]
        if len(set(names)) != len(names) or any(
                name not in (*paint_stack.CHANNELS, *layer.material_outputs.keys()) for name in names):
            yield f"{layer.name} has duplicate or unknown canvases"
        seen_outputs = set()
        for output in layer.material_outputs:
            if output.name in seen_outputs:
                yield f"{layer.name} has duplicate material outputs"
            seen_outputs.add(output.name)
            try:
                optional_output(stack, layer, output)
            except ValueError as error:
                yield str(error)
        for role in paint_stack.CHANNELS:
            settings = getattr(layer, role + '_settings')
            if settings.baked and settings.pattern in paint_stack.SURFACE_KINDS - {'IMAGE'} and not settings.image:
                image = settings.baked
                if (not image.is_float or '_gu_history' in image or
                        len(settings.uv_map.encode()) >= 128 or
                        len(image.packed_files) != len(paint_stack.image_tiles(image))):
                    yield f"{layer.name} needs all packed float tiles and valid baked settings"
                else:
                    import numpy as np
                    for number in paint_stack.image_tiles(image):
                        tile = paint_stack.tile_buffer(image, number)
                        samples = np.empty(tile.size[0] * tile.size[1] * 4, dtype=np.float32)
                        tile.pixels.foreach_get(samples)
                        alpha = samples[3::4]
                        if not np.all((alpha >= 0) & (alpha <= 1)):
                            yield f"{layer.name} has invalid signal coverage on tile {number}"
            elif not settings.baked and supported_pattern(settings):
                obj = stack.source_object
                if (not obj or not obj.data.uv_layers.active or obj.data.uv_layers.active.name != stack.uv_map or
                        (settings.mapping == 'UV' and settings.uv_map and settings.uv_map not in obj.data.uv_layers)):
                    yield f"{layer.name} needs its original surface and UV maps"
            elif settings.pattern not in surface_patterns.UV_KEYS | {'NONE'} or settings.image or settings.baked:
                yield f"{layer.name} has a {role} pattern"
        for image in paint_stack.layer_images(layer):
            if image and "_gu_history" in image:
                try:
                    checked_history(stack, image)
                except ValueError as error:
                    yield str(error)
            if image and (image.is_dirty or not image.packed_files or image.is_missing):
                yield f"{image.name} needs a saved, packed source"
    if material.node_tree.animation_data:
        yield "Animated shader requires path migration"
    try:
        animation_paths(material)
    except ValueError as error:
        yield str(error)


def key(uid, role):
    return uuid5(NAMESPACE_URL, f"gu-paint/{uid}/{role}").hex


def convert_copy(material, *, detach=True, reference_size=None, bounds=None, world_matrix=None):
    """Detach verified legacy outputs on the copy. Use detach=False only for graph comparisons."""
    # Bind UV spacing only on explicit request, using the longest object dimension.
    errors = tuple(issues(material, reference_size=reference_size, bounds=bounds, world_matrix=world_matrix))
    if errors:
        raise ValueError('\n'.join(errors))
    return _convert_validated(material, detach, reference_size, bounds, world_matrix)


def _convert_validated(material, detach, reference_size, bounds, world_matrix, *, recipe=False):
    result = material.copy()
    duplicates = {}
    definitions = {}
    originals = {}
    maps = {}

    def duplicate(image):
        if image not in duplicates:
            duplicates[image] = image.copy()
            if "_gu_history" in image:
                convert_history(legacy, image, duplicates[image], originals)
            # Native locks are stored on items. A legacy image flag would survive unlocking.
            if "_gu_paint_lock" in duplicates[image]:
                del duplicates[image]["_gu_paint_lock"]
        return duplicates[image]

    def copy_tree(tree):
        if tree not in definitions:
            local = definitions[tree] = tree.copy()
            local.use_fake_user = False
            for node in local.nodes:
                if node.bl_idname == 'MaterialDesignerGroup' and node.child:
                    node.child = copy_tree(node.child)
                if getattr(node, 'image', None):
                    node.image = duplicate(node.image)
        return definitions[tree]

    graph_maps = set()

    def bind_designer(layer, copied, *, mask=False):
        from bl_operators.material_graph import required_maps
        from bl_operators import material_parameters as controls
        tree, values = designer_inputs(layer, mask=mask)
        graph_maps.update(required_maps(tree))
        copied['graph_source'] = copy_tree(tree)
        copied['graph_channel'] = layer.get('graph_channel', '')
        copied['graph_kind'] = layer['graph_kind']
        for p in controls.parameters(tree):
            copied[p.uid] = float(values.get(p.uid, p.value))
            copied.id_properties_ui(p.uid).update(min=p.minimum, max=p.maximum,
                                                  default=p.default, description=p.description)

    try:
        legacy = material.paint_stack
        if detach:
            detach_outputs(result)
        result.property_unset("paint_stack")
        # Export settings are independent of the legacy layer graph. Copy the
        # collection by value so editing a preset cannot change the original.
        from bl_operators import material_delivery
        settings = result.paint_stack
        material_delivery.copy(legacy.template, settings.template)
        settings.normal_strength = legacy.normal_strength
        settings.delivery.enabled = legacy.delivery.enabled
        for override in legacy.delivery.overrides:
            entry = settings.delivery.overrides.add()
            entry.role = override.role
            entry.enabled = override.enabled
            entry.image = duplicate(override.image)
        native = result.native_paint
        native.initialize(resolution=legacy.resolution)
        folders = set()
        animated = {uid for uid, _, _ in animation_paths(material).values()}
        for layer in legacy.layers:
            parent = ""
            for group in reversed(list(material_layers.ancestors(layer))):
                uid = group_id(group)
                if uid not in folders:
                    folder = native.add('GROUP', name=group.name, uid=uid, parent_uid=parent,
                                        role='isolated' if group.isolate else group.recipe)
                    if group.recipe == 'STEEL':
                        folder.value = (group.wear, group.dirt, group.scale, group.seed)
                    folder.hidden = not group.visible
                    folder.opacity = group.opacity
                    folders.add(uid)
                parent = uid
            designer = 'graph_source' in layer
            steel = parent and native.entries[parent].role == 'STEEL'
            recipe_role = layer.recipe_role if steel else ''
            item = native.add('LAYER', name=layer.name, uid=layer.uid, parent_uid=parent,
                              role='DESIGNER' if designer else recipe_role)
            item.opacity = layer.opacity
            item.hidden = not layer.visible
            item.locked = layer.locked or legacy.delivery.locked
            item.fill = layer.fill or layer.pattern.kind != 'NONE'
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
            if layer.get('gu_surface_tool') == 'STAMP':
                duplicate(layer.coverage)['_gu_native_stamp'] = stamp_recipe(layer)
            for output in layer.material_outputs:
                if output.name == 'ao' and any(m.name.split('.')[0] == 'AO' for m in legacy.maps):
                    graph_maps.add('AO')
                add_output(native, legacy, layer, output, duplicate)
                if designer:
                    role = 'tangent_normal' if output.name == 'normal' else output.name
                    duplicate(output.image)['_gu_generated_field'] = role
            if layer.raster:
                from bl_operators.material_flatten import stored
                raster = native.add('EFFECT', name='Raster', role='RASTER', parent_uid=item.uid,
                                    uid=key(item.uid, 'raster'))
                for role, image in sorted(stored(layer).items()):
                    copied = duplicate(image)
                    if designer:
                        copied['_gu_generated_field'] = role
                        if role == 'signal':
                            bind_designer(layer, copied)
                    native.add('TARGET', role=role, image=copied, parent_uid=raster.uid,
                               uid=key(raster.uid, role)).locked = True
            if layer.pigment:
                pigment = native.add('EFFECT', name='Saved Color', role='PIGMENT', parent_uid=item.uid,
                                     uid=key(item.uid, 'pigment'))
                target = native.add('TARGET', name='Pigment', role='PIGMENT', image=duplicate(layer.pigment),
                                    parent_uid=pigment.uid, uid=key(pigment.uid, 'color'))
                target.locked = layer.is_filter
                if layer == legacy.active and layer.pigment == paint_stack.layer_canvas(layer):
                    native.select(target.uid)
            if layer.is_filter:
                style = layer.style

                def control(role, values, opacity=1):
                    entry = native.add('EFFECT', name=role, role=role, parent_uid=item.uid,
                                       uid=key(item.uid, role))
                    entry.value = values
                    entry.opacity = opacity

                control('STYLE', (style.contrast, style.simplify, style.levels, style.protect))
                control('STYLE_BRUSH', (style.size, style.seed, style.direction, style.finish), style.strokes)
                control('STYLE_PALETTE', (style.weave, 0, 0, 0), style.palette)
                control('STYLE_SHADOW', (*style.shadow, 1))
                control('STYLE_MIDDLE', (*style.middle, 1))
                control('STYLE_LIGHT', (*style.light, 1))
                control('STYLE_RELIEF', (style.cavity, 0, 0, 0), style.edge)
                control('STYLE_SHADE', (*style.shade_tint, 1), style.lighting)
                graph_maps.update(style_maps(style))
            if layer.pattern.kind != 'NONE' or layer.baked_mask:
                if layer.baked_mask:
                    source = native.add('EFFECT', name='Baked Pattern', parent_uid=item.uid,
                                        role='BAKED_PATTERN', uid=key(layer.uid, 'pattern/layer'))
                    native.add('TARGET', role='SIGNAL', parent_uid=source.uid, image=duplicate(layer.coverage),
                               uid=key(source.uid, 'signal'))
                    local = duplicate(layer.baked_mask)
                else:
                    source, local = bind_surface(native, legacy, layer, 'layer', layer.pattern, maps)
                    if layer == legacy.active:
                        native.select(layer.uid)
                native.add('TARGET', role='LOCAL_MASK', parent_uid=source.uid, image=local,
                           uid=key(source.uid, 'local')).locked = True
                for role in paint_stack.CHANNELS:
                    ref = native.add('REFERENCE', role='local.' + role, parent_uid=item.uid,
                                     source_uid=source.uid, uid=key(source.uid, role))
                    ref.opacity = getattr(layer, 'amount_' + role)
                    ref.invert = getattr(layer, 'invert_' + role)
            # Folder placement and member order are independent in legacy stacks.
            ordered = []
            for root in layer.effects:
                if root.kind == 'FOLDER':
                    ordered.append((root, item.uid))
                    ordered.extend((child, root.uid) for child in layer.effects
                                   if child.kind != 'FOLDER' and child.mask_group == root.mask_group)
                elif not root.mask_group:
                    ordered.append((root, item.uid))
            for effect, owner in ordered:
                if effect.kind == 'FOLDER':
                    folder = native.add('EFFECT', name=effect.name, parent_uid=owner,
                                        role='MASK.FOLDER', uid=effect.uid)
                    folder.hidden = not effect.enabled
                    folder.opacity = effect.mix
                    folder.mask_operation = effect.operation
                    continue
                if effect.kind == 'FILL' and effect.mapping in {'UV', 'OBJECT', 'TRIPLANAR'}:
                    prefix = 'MASK' if effect.target == 'MASK' else effect.channel
                    op = native.add('EFFECT', name=effect.name, parent_uid=owner,
                                    role=prefix + '.UV_FILL', uid=effect.uid)
                    op.value = (*effect.tiling, *effect.offset[:2])
                    op.opacity = effect.mix
                    op.mask_operation = effect.operation
                    op.hidden = not effect.enabled
                    target = native.add('TARGET', image=duplicate(effect.texture), parent_uid=op.uid,
                                        role='UV_TEXTURE', uid=key(op.uid, 'texture'))
                    mode = projection_mode(legacy, effect)
                    target.value = (effect.angle, ('REPEAT', 'MIRROR', 'CLAMP').index(effect.address), mode, 0)
                    target.locked = True
                    if mode:
                        uv = effect.uv_map if mode == 1 else ''
                        for normals in ((False, True) if mode == 3 else (False,)):
                            role = 'PROJECTION_NORMALS' if normals else 'PROJECTION_COORDS'
                            if (role, uv) not in maps:
                                maps[role, uv] = projection_map(legacy, uv, normals)
                            aux = native.add('TARGET', image=maps[role, uv], parent_uid=op.uid,
                                             role=role, uid=key(op.uid, role))
                            aux.value = (effect.size, effect.offset[2], effect.sharpness, 0)
                            aux.locked = True
                    continue
                params = filter_parameters(effect)
                if params is not None:
                    prefix = 'MASK' if effect.target == 'MASK' else effect.channel
                    op = native.add('EFFECT', name=effect.name, parent_uid=owner,
                                    role=prefix + '.' + effect.kind, uid=effect.uid)
                    op.value = (*params, 0)
                    op.opacity = effect.mix
                    op.mask_operation = effect.operation
                    op.hidden = not effect.enabled
                    if effect.kind == 'CURVE':
                        for i, values in enumerate(curve_points(effect)):
                            point = native.add('EFFECT', parent_uid=op.uid, role='CURVE_POINT',
                                               uid=key(op.uid, f'point/{i}'))
                            point.value = values
                    continue
                mapped = map_input(effect)
                if mapped in UV_GENERATORS:
                    anchor = native.add('EFFECT', name=effect.name, parent_uid=owner,
                                        role='MASK.' + mapped, uid=effect.uid)
                elif effect.frozen or mapped:
                    anchor = native.add('EFFECT', name=effect.name, parent_uid=owner,
                                        role='MASK.' + (mapped or effect.kind), uid=effect.uid)
                    map_role = BAKED_GENERATORS.get(mapped, effect.map_role) if mapped else ''
                    if mapped:
                        if map_role not in maps:
                            maps[map_role] = copy_map(legacy, map_role)
                        image = maps[map_role]
                    else:
                        image = duplicate(effect.frozen)
                    target = native.add('TARGET', image=image, parent_uid=anchor.uid,
                                        role=map_role, uid=key(effect.uid, 'image'))
                    if steel and mapped == 'LEVEL_MAP' and effect.control in {'wear', 'dirt'}:
                        target.value = (1 if effect.control == 'wear' else 2, 0, 0, 1)
                    if mapped == 'MATERIAL_ID':
                        target.value = (effect.selection, 0, 0, 0)
                    elif mapped in DIRECTION_MASKS:
                        target.value = (*effect.direction, 0)
                        if effect.world:
                            for axis, column in zip("XYZ", world_matrix.to_3x3().col):
                                transform = native.add('EFFECT', parent_uid=anchor.uid,
                                                       role='WORLD_' + axis, uid=key(effect.uid, 'world/' + axis))
                                transform.value = (*column, 0)
                    target.locked = effect.kind != 'PAINT'
                    for extra in extra_maps(legacy, mapped):
                        if extra not in maps:
                            maps[extra] = copy_map(legacy, extra)
                        aux = native.add('TARGET', image=maps[extra], parent_uid=anchor.uid,
                                         role=extra, uid=key(effect.uid, 'image/' + extra))
                        aux.locked = True
                    if mapped in POSITION_MASKS:
                        extent = native.add('EFFECT', name='Bounds', parent_uid=anchor.uid,
                                            role='BOUNDS', uid=key(effect.uid, 'bounds'))
                        extent.value = (*bounds, 0)
                    if mapped == 'MAP':
                        anchor.invert = effect.invert
                        anchor.opacity = effect.mix
                        anchor.mask_operation = effect.operation
                        anchor.hidden = not effect.enabled
                        continue
                    if effect.kind in {'PAINT', 'GRAPH'}:
                        if effect.kind == 'GRAPH':
                            image['_gu_generated_field'] = 'mask'
                            bind_designer(effect, image, mask=True)
                        elif layer == legacy.active and effect.frozen == paint_stack.layer_canvas(layer):
                            native.select(target.uid)
                        anchor.opacity = effect.mix
                        anchor.mask_operation = effect.operation
                        anchor.hidden = not effect.enabled
                        continue
                else:
                    anchor = native.add('REFERENCE', name=effect.name, parent_uid=owner,
                                        role="anchor." + effect.anchor_channel, uid=effect.uid,
                                        source_uid=effect.anchor_uid)
                if mapped in UV_GENERATORS or mapped in MAPPED_DETAILS:
                    settings = native.add('EFFECT', name='UV Settings', parent_uid=anchor.uid,
                                          role='UV_SETTINGS', uid=key(anchor.uid, 'uv'))
                    settings.value = uv_settings(effect, reference_size)
                anchor.opacity = effect.strength
                anchor.mask_operation = effect.operation
                anchor.value = (effect.threshold, effect.width, effect.edge_width, effect.mix)
                anchor.invert = effect.invert
                anchor.hidden = not effect.enabled
                if effect.noise:
                    noise = native.add('EFFECT', parent_uid=anchor.uid, role='BREAKUP',
                                       name='Breakup', uid=key(anchor.uid, 'breakup'))
                    if mapped == 'EDGE_BREAK':
                        scale, seed, _, low = uv_settings(effect, reference_size)
                        noise.value = (scale, seed, 0, low)
                    else:
                        noise.value = (effect.scale, effect.seed, 0, 0)
                    noise.opacity = effect.noise
            if (layer.exposure or layer.saturation != 1 or layer.roughness_offset or
                    key(layer.uid, 'adjust') in animated):
                adjustment = native.add('EFFECT', parent_uid=item.uid, role="ADJUST",
                                        uid=key(layer.uid, 'adjust'))
                adjustment.value = (layer.exposure, layer.saturation, layer.roughness_offset, 0)
            for role in paint_stack.CHANNELS:
                settings = getattr(layer, role + '_settings')
                if settings.pattern in surface_patterns.UV_KEYS:
                    effect = native.add('EFFECT', name=role, parent_uid=item.uid, role=settings.pattern,
                                        uid=key(layer.uid, 'pattern/' + role))
                    effect.value = (settings.scale, 0, 0, 0)
                elif settings.pattern in paint_stack.SURFACE_KINDS and not settings.baked:
                    bind_surface(native, legacy, layer, role, settings, maps)
                elif settings.baked:
                    effect = native.add('EFFECT', name=settings.pattern, parent_uid=item.uid,
                                        role='BAKED_PATTERN', uid=key(layer.uid, 'pattern/' + role))
                    mapping = ('OBJECT', 'TRIPLANAR', 'UV').index(settings.mapping)
                    effect.value = (settings.size, settings.seed, settings.angle, mapping)
                    target = native.add('TARGET', name=settings.uv_map, image=duplicate(settings.baked),
                                        parent_uid=effect.uid, role='SIGNAL', uid=key(effect.uid, 'signal'))
                    target.locked = True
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
                if layer == legacy.active and layer.mask == paint_stack.layer_canvas(layer):
                    native.select(mask.uid)
        if graph_maps:
            group = native.add('GROUP', name='Designer Maps', role='GRAPH_MAPS',
                               uid=key('maps', 'designer'))
            group.locked = True
            for role in sorted(graph_maps):
                if role not in maps:
                    maps[role] = copy_map(legacy, role)
                target = native.add('TARGET', name=role, role=role, image=maps[role],
                                    uid=key(group.uid, role), parent_uid=group.uid)
                target.locked = True
        if legacy.sculpt_maps:
            group = native.add('GROUP', name='Sculpt Maps', role='SCULPT_MAPS',
                               uid=key('maps', 'sculpt'))
            group.locked = True
            for entry in legacy.sculpt_maps:
                role = entry.name.lower().replace(" ", "_")
                image = duplicate(entry.image)
                image['_gu_sculpt_signature'] = entry.signature
                image['_gu_sculpt_padding'] = legacy.sculpt_padding
                image['_gu_sculpt_normal'] = legacy.normal_convention
                target = native.add('TARGET', name=entry.name, role=role, image=image,
                                    uid=key(group.uid, role), parent_uid=group.uid)
                target.hidden = entry.stale
                target.locked = True
        if recipe and not native.active_uid:
            native.select(legacy.active.uid)
        if not native.is_valid or not native.active_uid:
            raise ValueError("No matching paint target")
        for entry in native.entries:
            if entry.image and "_gu_native_dabs" in entry.image:
                if bpy.ops.paint.native_record(action='VERIFY', material=result.name,
                                               uid=entry.uid) != {'FINISHED'}:
                    raise ValueError("Native replay failed")
                if entry.uid == native.active_uid:
                    source = paint_stack.layer_canvas(legacy.active)
                    if source and source.get("_gu_history", {}).get("record"):
                        result["_gu_record_canvas"] = entry.uid
        # Graph comparisons must reference the copied canvases, never the originals.
        for node in result.node_tree.nodes:
            if node.get('paint_uid') and node.type == 'TEX_IMAGE' and node.image in duplicates:
                node.image = duplicates[node.image]
        result.use_fake_user = True
        copy_animation(material, result)
        return result
    except Exception:
        bpy.data.materials.remove(result)
        for tree in definitions.values():
            bpy.data.node_groups.remove(tree)
        for image in (*duplicates.values(), *originals.values(), *maps.values()):
            bpy.data.images.remove(image)
        raise


def compile_recipe(context, template, resolution):
    """Compile a disposable, validated material_smart.load result without shader reconstruction."""
    from bl_operators import material_smart, paint_maps
    obj = context.object
    dest = obj.active_material
    legacy = template.paint_stack
    if (template.get('recipe_format') != 1 or template.get('recipe_kind') not in {'mask', 'smart'}
            or template.users or legacy.version or legacy.maps or legacy.source_object
            or not legacy.layers or not 32 <= resolution <= 8192):
        raise ValueError("Expected a detached single-tile paint recipe")
    if any(entry.image and entry.image.source == 'TILED' for entry in dest.native_paint.entries):
        raise ValueError("Choose a single-tile destination for this recipe")
    template.node_tree.nodes.clear()
    legacy.resolution = resolution
    material_stack_v2.bind(legacy, obj)
    legacy.active_index = len(legacy.layers)-1
    for layer in legacy.layers:
        # A detached recipe has no shader caches. Frozen paint is resized only
        # on these disposable images, never on a library or destination ID.
        if not layer.coverage:
            layer.coverage = paint_stack.new_canvas(legacy, layer.name, color=layer.paint_rgb)
            layer.coverage.pack()
        for field in ('coverage', 'mask', 'pigment'):
            image = getattr(layer, field)
            if image and image.size[:] != (resolution, resolution):
                setattr(layer, field, material_smart.image_copy(image, resolution))
        for canvas in layer.canvases:
            if canvas.image.size[:] != (resolution, resolution):
                canvas.image = material_smart.image_copy(canvas.image, resolution)
        for role in paint_stack.CHANNELS:
            settings = getattr(layer, role + '_settings')
            if settings.baked and settings.baked.size[:] != (resolution, resolution):
                settings.baked = material_smart.image_copy(settings.baked, resolution)
            if not settings.baked and settings.pattern in paint_stack.SURFACE_KINDS:
                raise ValueError("Bake object-dependent patterns before saving this recipe")
        for index, effect in enumerate(layer.effects):
            effect.uid = key(layer.uid, f'custom/{index}')
            if effect.frozen and effect.frozen.size[:] != (resolution, resolution):
                effect.frozen = material_smart.image_copy(effect.frozen, resolution)
    context.view_layer.update()
    slots = {i for i, slot in enumerate(obj.material_slots) if slot.material == dest}
    required = set(filter(None, template['recipe_maps'].split(',')))
    groups = {entry.uid for entry in dest.native_paint.entries if entry.role == 'GRAPH_MAPS'}
    bound = {entry.role: entry for entry in dest.native_paint.entries if entry.parent_uid in groups}
    evaluated = obj.evaluated_get(context.evaluated_depsgraph_get())
    mesh = None
    try:
        for role in sorted(required):
            entry = legacy.maps.add()
            entry.name = role
            if role in bound:
                if bound[role].hidden or not bound[role].image:
                    raise ValueError(f"Bind a current {role} map")
                entry.image = bound[role].image
            elif role in {'CURVATURE', 'CAVITY', 'NORMAL', 'POSITION', 'AO', 'COVERAGE'}:
                if mesh is None:
                    mesh = evaluated.to_mesh()
                data = paint_maps.rasterize(mesh, slots, resolution, role)
                entry.image = paint_maps.packed_map(role, data, channel_packed=True)
            else:
                raise ValueError(f"Bind a packed {role} map before applying the recipe")
            entry.signature = paint_maps.CREASE_SIGNATURES.get(role, '') + 'recipe'
            entry.stale = False
    finally:
        if mesh is not None:
            evaluated.to_mesh_clear()
    reference_size = max(obj.dimensions)
    bounds = tuple(abs(x-y) for x, y in zip(obj.bound_box[6], obj.bound_box[0]))
    world = obj.matrix_world.copy()
    errors = tuple(_data_issues(template, reference_size, bounds, world))
    if errors:
        raise ValueError('\n'.join(errors))
    return _convert_validated(template, False, reference_size, bounds, world, recipe=True)
