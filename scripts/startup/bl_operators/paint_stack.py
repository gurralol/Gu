# SPDX-License-Identifier: GPL-2.0-or-later
"""Material paint data. Images belong to the blend file and remain directly paintable."""

from uuid import uuid4

import bpy
from bpy.props import (
    BoolProperty, CollectionProperty, EnumProperty, FloatProperty, FloatVectorProperty, IntProperty,
    PointerProperty, StringProperty,
)
from bpy.types import PropertyGroup
from . import material_stack_v2 as v2, material_channel_paint as targets
from . import material_recipe, material_anchors, material_layers, material_effects
from .material_output import MATERIAL_OT_paint_proof
from . import surface_patterns, material_sets, material_delivery
from .material_sources import channel_pattern
from .paint_style import MATERIAL_OT_paint_style, MATERIAL_OT_paint_refine, MATERIAL_OT_paint_style_preset
from .paint_export import MATERIAL_OT_paint_export
from .paint_library import MATERIAL_OT_paint_write_asset, MATERIAL_OT_paint_audit, MATERIAL_OT_paint_refresh


CHANNELS = {role: descriptor.label for role, descriptor in v2.CHANNELS.items()}


def tile_buffer(image, number):
    if image.source != 'TILED':
        if number != 1001:
            raise ValueError(f"{image.name}: missing tile {number}")
        return image
    for tile in image.tiles:
        if tile.number == number:
            return tile
    raise ValueError(f"{image.name}: missing tile {number}")


def tile_numbers(stack):
    if stack.tiles and stack.version != 1:
        return v2.tile_ids(stack)
    return range(1001, 1001 + stack.tile_count)


def tile_size(stack, tile):
    if tile not in tile_numbers(stack):
        raise ValueError(f"Unbound UDIM {tile}")
    return stack.resolution, stack.resolution


def image_tiles(image):
    return tuple(sorted(t.number for t in image.tiles)) if image.source == 'TILED' else (1001,)


def layer_images(layer):
    """Managed writable fields only. An external texture may have its own dimensions."""
    yield from (item.image for item in layer.canvases)
    yield from (layer.coverage, layer.mask, layer.pigment, layer.baked_mask)
    for role in CHANNELS:
        yield getattr(layer, role + "_settings").baked
    for effect in layer.effects:
        if effect.kind in {'GRAPH', 'PAINT'}:
            yield effect.frozen
    if layer.raster:
        from .material_flatten import stored
        yield from stored(layer).values()


def image_issues(stack):
    numbers = tuple(tile_numbers(stack))
    seen = set()
    for layer in stack.layers:
        for image in layer_images(layer):
            if not image or image in seen:
                continue
            seen.add(image)
            actual = image_tiles(image)
            if actual != numbers:
                missing = sorted(set(numbers) - set(actual))
                problem = f"missing tile {missing[0]}" if missing else "unexpected extra tiles"
                yield f"{layer.name} · {image.name}: {problem}"
                continue
            for number in numbers:
                data = tile_buffer(image, number)
                if data.size[:] != (stack.resolution, stack.resolution) or data.channels != 4:
                    yield f"{image.name} · {number}: restore a {stack.resolution} × {stack.resolution} RGBA tile"


def new_canvas(stack, name, white=False, floating=False, color=False):
    size = stack.resolution
    numbers = tuple(tile_numbers(stack))
    tiled = numbers != (1001,)
    image = bpy.data.images.new(name, size, size, alpha=True, float_buffer=floating, tiled=tiled)
    background = (float(white),)*4
    if not color:
        image.colorspace_settings.name = 'Non-Color'
    image.generated_color = background
    if tiled:
        image.filepath_raw = "//" + bpy.path.clean_name(image.name) + ".<UDIM>." + ("exr" if floating else "png")
        with bpy.context.temp_override(edit_image=image):
            for number in numbers[1:]:
                bpy.ops.image.tile_add('EXEC_DEFAULT', False, number=number, count=1, width=size, height=size,
                                       fill=True, alpha=True, float=floating, color=background)
        image.pixels[0] = float(white)
        # Blender's tile-add operator expects a temporary first tile numbered 1001.
        if numbers[0] != 1001:
            image.tiles[0].number = numbers[0]
        previous = next((l.coverage for l in stack.layers if l.coverage and l.coverage.source == 'TILED'), None)
        current = previous.tiles.active.number if previous else numbers[0]
        image.tiles.active_index = numbers.index(current) if current in numbers else 0
    else:
        image.pixels[0] = float(white)
    image.update()
    return image


def copy_pixels(stack, source, target):
    import numpy as np
    data = np.empty(stack.resolution**2 * 4, dtype=np.float32)
    for number in tile_numbers(stack):
        tile_buffer(source, number).pixels.foreach_get(data)
        tile_buffer(target, number).pixels.foreach_set(data)
    target.update()


def painted_rgb(pixels):
    """Byte paint canvases store straight sRGB. Coverage is applied once, during blending."""
    import numpy as np
    # Convert the 256 possible channel values once per read, even for large UDIM tiles.
    values = np.arange(256, dtype=np.float32) / 255
    linear = np.where(values <= .04045, values / 12.92, ((values + .055) / 1.055) ** 2.4)
    return linear[np.rint(pixels[..., :3] * 255).astype(np.uint8)]


def coverage_alpha(image, resolution, tile=1001, stride=1):
    if image:
        image = tile_buffer(image, tile)
    import numpy as np
    if not image or image.size[:] != (resolution, resolution) or image.channels != 4:
        raise ValueError("Missing or incompatible coverage image")
    values = np.empty(resolution * resolution * 4, dtype=np.float32)
    image.pixels.foreach_get(values)
    return values.reshape(resolution, resolution, 4)[::stride, ::stride, 3].copy()


def adjusted_value(layer, channel, *, low=False):
    value = getattr(layer, "low_" + channel if low else channel)
    if channel == "color":
        luminance = sum(c*w for c, w in zip(value, (.2126, .7152, .0722)))
        scale = 2 ** layer.exposure
        return tuple(max(0, luminance + layer.saturation*(c - luminance))*scale for c in value)
    if channel == "roughness":
        return min(1, max(0, value + layer.roughness_offset))
    return value


def effective_opacity(layer):
    if layer.id_data.paint_stack.version == 2:
        return material_layers.opacity(layer)
    group = layer.id_data.paint_stack.groups.get(layer.group) if layer.group else None
    if not layer.visible or (group and not group.visible):
        return 0
    return layer.opacity * (group.opacity if group else 1)


SURFACE_KINDS = {key for key, _, _ in surface_patterns.KINDS if key != 'NONE'}


# Persistent enum numbers must stay stable even when the menu excludes cyclic links.
PATTERN_SOURCES = (
    ('NONE', "Independent", "Use this channel's own pattern", 0),
    ('color', "Base Color", "Use the base color pattern", 1),
    ('roughness', "Roughness", "Use the roughness pattern", 2),
    ('metallic', "Metallic", "Use the metallic pattern", 3),
    ('height', "Height", "Use the height pattern", 4),
)


def pattern_chain(layer, role):
    chain = []
    while role in CHANNELS and role not in chain:
        chain.append(role)
        # Read the stored number without invoking the dynamic enum menu recursively.
        index = getattr(layer, role + "_settings").get("pattern_source", 0)
        role = PATTERN_SOURCES[index][0] if 0 < index < len(PATTERN_SOURCES) else 'NONE'
    return chain


def channel_owner(settings):
    for layer in settings.id_data.paint_stack.layers:
        for role in CHANNELS:
            if getattr(layer, role + "_settings") == settings:
                return layer, role
    return None, None


def pattern_source_items(settings, _context):
    layer, role = channel_owner(settings)
    if not layer:
        return PATTERN_SOURCES[:1]
    return [item for item in PATTERN_SOURCES if role not in pattern_chain(layer, item[0])]


def pattern_owner(layer, role):
    return pattern_chain(layer, role)[-1]


def pattern_response(settings):
    """Invert the raw signal locally, then fade toward the high endpoint at zero strength."""
    if settings.invert_pattern:
        return -settings.strength, 1
    return settings.strength, 1 - settings.strength


def pattern_pixels(settings, region, full, stride, tile):
    import numpy as np
    ops = {'SINE': np.sin, 'MULTIPLY': np.multiply, 'ADD': np.add, 'GREATER_THAN': np.greater}

    def axis(span, offset):
        end = min(full, span.stop * stride)
        return offset + (np.arange(span.start * stride, end, stride, dtype=np.float32) + .5) / full

    u = axis(region[1], (tile - 1001) % 10)[None, :]
    v = axis(region[0], (tile - 1001) // 10)[:, None]
    signal = channel_pattern(settings.pattern, u, v, settings.scale, lambda name, *args: ops[name](*args))
    return signal[..., None]


def blend_value(mode, values, alpha, value):
    """Blend against straight color only where a lower layer contributes."""
    import numpy as np
    base = np.divide(values, alpha, out=np.zeros_like(values), where=alpha > 0)
    if mode == 'MULTIPLY':
        result = base * value
    elif mode == 'SCREEN':
        result = 1 - (1 - base) * (1 - value)
    elif mode == 'OVERLAY':
        result = np.where(base < .5, 2 * base * value, 1 - 2 * (1 - base) * (1 - value))
    elif mode == 'ADD':
        result = base + value
    elif mode == 'SUBTRACT':
        result = base - value
    else:
        raise ValueError("Unsupported channel blend mode")
    return value * (1 - alpha) + result * alpha


class CompositeCache:
    """Caller-owned CPU cache for previews. Retain arrays only, never RNA or image references.

    Blender handles live GPU image updates. Python image reads are whole-image transfers.
    Compare alpha in tiles so one brush edit only recomposites the affected tiles.
    """

    def __init__(self, track_changes=True):
        self.track_changes = track_changes
        self.signature = None
        self.tiles = {}
        self.dirty = set()

    def clear(self):
        self.signature = None
        self.tiles.clear()
        self.dirty.clear()
        self.values = self.alpha = None

    def update(self, stack, channel, base=None, layers=None, stride=1, tile=1001):
        import numpy as np
        from hashlib import blake2b
        if channel not in CHANNELS:
            raise ValueError("Unknown paint channel")
        full = stack.resolution
        n = (full+stride-1)//stride
        layers = list(stack.layers if layers is None else layers)
        if any(layer.pattern.kind != 'NONE' for layer in layers):
            raise ValueError("Bake live pattern layers before image compositing")
        # Color plus alpha, or one scalar plus alpha. Reserve space for tile bookkeeping.
        estimate = n*n*(16 if channel == "color" else 8) + ((n+127)//128)**2*512
        retain = self.track_changes and estimate <= stack.cache_mib*1024*1024
        if not retain:
            self.clear()
        channels = {layer.uid: getattr(layer, channel + "_settings") for layer in layers}
        patterns = {layer.uid: getattr(layer, pattern_owner(layer, channel) + "_settings") for layer in layers}
        signature = (n, channel, tile, stride, full, tuple(
            (item.blend, patterns[uid].pattern, patterns[uid].scale, item.strength,
             item.invert_pattern, item.use_pattern_as_mask)
            for uid, item in channels.items()), tuple(
            (layer.uid, layer.fill, layer.clip, effective_opacity(layer), layer.invert_mask,
             bool(layer.mask and layer.use_mask), getattr(layer, "lock_" + channel),
             getattr(layer, "amount_" + channel), getattr(layer, "invert_" + channel),
             tuple(np.atleast_1d(adjusted_value(layer, channel, low=True))),
             tuple(np.atleast_1d(adjusted_value(layer, channel)))) for layer in layers))
        if signature != self.signature:
            self.tiles.clear()
            self.values = np.empty((n, n, 3 if channel == "color" else 1), dtype=np.float32)
            self.alpha = np.empty((n, n, 1), dtype=np.float32)
            self.signature = signature
        sources = {}
        for layer in layers:
            settings = patterns[layer.uid]
            if settings.pattern in SURFACE_KINDS and not getattr(layer, "lock_" + channel):
                if not settings.baked:
                    owner = pattern_owner(layer, channel)
                    raise ValueError(f"Bake the {CHANNELS[owner]} pattern on {layer.name} before compositing")
                sources[layer.uid, "surface"] = coverage_alpha(settings.baked, full, tile, stride)
            independent = targets.canvas(layer, channel)
            if independent:
                data = np.empty((full, full, 4), dtype=np.float32)
                tile_buffer(independent, tile).pixels.foreach_get(data.ravel())
                samples = data[::stride, ::stride]
                source = samples[..., :1].copy()
                sources[layer.uid, "pigment"] = 2*source-1 if channel == 'height' else source
                sources[layer.uid, "paint"] = samples[..., 3].copy()
            elif channel == "color" and layer.paint_rgb:
                data = np.empty((full, full, 4), dtype=np.float32)
                tile_buffer(layer.coverage, tile).pixels.foreach_get(data.ravel())
                samples = data[::stride, ::stride]
                sources[layer.uid, "pigment"] = painted_rgb(samples)
                sources[layer.uid, "paint"] = samples[..., 3].copy()
            else:
                if channel == "color" and layer.pigment:
                    data = np.empty((full, full, 4), dtype=np.float32)
                    tile_buffer(layer.pigment, tile).pixels.foreach_get(data.ravel())
                    sources[layer.uid, "pigment"] = data[::stride, ::stride, :3].copy()
                if not layer.fill:
                    sources[layer.uid, "paint"] = coverage_alpha(layer.coverage, full, tile, stride)
            if layer.baked_mask:
                sources[layer.uid, "local"] = coverage_alpha(layer.baked_mask, full, tile, stride)
            if layer.mask and layer.use_mask:
                sources[layer.uid, "mask"] = coverage_alpha(layer.mask, full, tile, stride)
        background = None if base is None else np.broadcast_to(np.asarray(base, np.float32), self.values.shape)
        self.dirty.clear()
        for y in range(0, n, 128):
            for x in range(0, n, 128):
                region = np.s_[y:y+128, x:x+128]
                key = None
                if retain:
                    digest = blake2b(digest_size=16)
                    for data in sources.values():
                        digest.update(data[region].tobytes())
                    if background is not None:
                        digest.update(background[region].tobytes())
                    key = digest.digest()
                    if self.tiles.get((x, y)) == key:
                        continue
                values = self.values[region]
                alpha = self.alpha[region]
                values[:] = 0 if background is None else background[region]
                alpha.fill(float(background is not None))
                previous = None
                for layer in layers:
                    weight = np.ones_like(alpha) if layer.fill else sources[layer.uid, "paint"][region][:, :, None].copy()
                    if layer.baked_mask:
                        local = sources[layer.uid, "local"][region][:, :, None]
                        signal = weight
                        weight = local.copy()
                    if layer.mask and layer.use_mask:
                        mask = sources[layer.uid, "mask"][region][:, :, None]
                        weight *= 1 - mask if layer.invert_mask else mask
                    weight *= effective_opacity(layer)
                    if layer.clip and previous is not None:
                        weight *= previous
                    np.clip(weight, 0, 1, out=weight)
                    previous = weight
                    if layer.baked_mask:
                        previous = weight * signal
                        response = 1 - signal if getattr(layer, "invert_" + channel) else signal
                        weight *= response * getattr(layer, "amount_" + channel)
                    if getattr(layer, "lock_" + channel):
                        continue
                    value = (sources[layer.uid, "pigment"][region] if (layer.uid, "pigment") in sources
                             else np.asarray(adjusted_value(layer, channel), dtype=np.float32))
                    settings = channels[layer.uid]
                    pattern = patterns[layer.uid]
                    if pattern.pattern != 'NONE':
                        if pattern.pattern in SURFACE_KINDS:
                            signal = sources[layer.uid, "surface"][region][:, :, None]
                        else:
                            signal = pattern_pixels(pattern, region, full, stride, tile)
                        scale, offset = pattern_response(settings)
                        factor = offset + scale * signal
                        if settings.use_pattern_as_mask:
                            weight = weight * factor
                        else:
                            low = np.asarray(adjusted_value(layer, channel, low=True), dtype=np.float32)
                            value = low + factor * (value - low)
                    if settings.blend != 'MIX':
                        value = blend_value(settings.blend, values, alpha, value)
                    values *= 1 - weight
                    values += value * weight
                    alpha += (1 - alpha) * weight
                self.dirty.add((x, y))
                self.tiles[x, y] = key
        result = self.values, self.alpha
        if not retain:
            self.clear()
        return result


def composite(stack, channel, base=None, layers=None, stride=1, tile=1001):
    """Premultiplied linear paint over an optional sampled base. Preserve signed scalars."""
    return CompositeCache(track_changes=False).update(stack, channel, base, layers, stride, tile)


def sync_layer(layer, _context):
    tree = layer.id_data.node_tree
    if not tree or not layer.uid:
        return
    material_anchors.queue(layer.id_data)
    owned = [node for node in tree.nodes if node.get("paint_uid") == layer.uid]
    coverage = next((node for node in owned if node.get("paint_role") == "coverage"), None)
    for node in owned:
        role = node.get("paint_role")
        if role == "coverage":
            node.inputs[1].default_value = effective_opacity(layer)
        elif role == "fill":
            node.inputs[1].default_value = float(layer.fill)
        elif role == "invert":
            node.inputs[1].default_value = (-1 if layer.invert_mask else 1) if layer.use_mask else 0
            node.inputs[2].default_value = 1 if layer.invert_mask or not layer.use_mask else 0
        elif role and role.startswith("response_"):
            channel = role.removeprefix("response_")
            amount = getattr(layer, "amount_" + channel)
            inverse = getattr(layer, "invert_" + channel)
            node.inputs[1].default_value = -amount if inverse else amount
            node.inputs[2].default_value = amount if inverse else 0
        elif role in CHANNELS:
            factor = node.inputs[0]
            driver = next((n for n in owned if n.get("paint_role") == "uv_" + role + "_weight"), None)
            if not driver:
                driver = next((n for n in owned if n.get("paint_role") == "weight_" + role), coverage)
            if getattr(layer, "lock_" + role):
                if factor.is_linked and factor.links[0].from_node == driver:
                    tree.links.remove(factor.links[0])
                factor.default_value = 0
            elif not factor.is_linked and driver:
                tree.links.new(driver.outputs[0], factor)
            value = adjusted_value(layer, role)
            ramp = next((n for n in owned if n.get("paint_role") == "uv_" + role + "_range"), None)
            if ramp:
                low = adjusted_value(layer, role, low=True)
                if role == "color":
                    ramp.inputs[6].default_value = (*low, 1)
                    ramp.inputs[7].default_value = (*value, 1)
                else:
                    ramp.inputs[2].default_value = low
                    ramp.inputs[3].default_value = value
            elif role == "color":
                node.inputs[7].default_value = (*value, 1)
            elif node.data_type == 'RGBA':
                if role == "height":
                    source = next((n for n in owned if n.get("paint_role") == "signed_height"), None)
                    if source:
                        source.outputs[0].default_value = value
                else:
                    node.inputs[7].default_value = (value, value, value, 1)
            else:
                node.inputs[3].default_value = value


    if layer.canvases:
        targets.sync_weights(layer)
        nodes = {n.get("paint_role"): n for n in owned}
        for item in layer.canvases:
            if item.name in CHANNELS and 'weight_' + item.name in nodes:
                targets.sync_core(tree, layer, nodes, item.name)


def sync_clips(stack):
    tree = stack.id_data.node_tree
    nodes = {(n.get("paint_uid"), n.get("paint_role")): n for n in tree.nodes if n.get("paint_uid")}
    previous = None
    for layer in stack.layers:
        node = nodes.get((layer.uid, "clip"))
        if node:
            socket = node.inputs[1]
            if socket.is_linked:
                tree.links.remove(socket.links[0])
            socket.default_value = 1
            if layer.clip and previous:
                tree.links.new(previous.outputs[0], socket)
        targets.sync_weights(layer)
        previous = nodes.get((layer.uid, "pattern_alpha")) or nodes.get((layer.uid, "coverage"))


def sync_group(group, context):
    if group.id_data.paint_stack.version == 2:
        return material_layers.resync(group, context)
    for layer in group.id_data.paint_stack.layers:
        if layer.group == group.name:
            sync_layer(layer, context)


def assign_group(layer, context):
    groups = layer.id_data.paint_stack.groups
    if layer.group and layer.group not in groups:
        groups.add().name = layer.group
    if layer.id_data.paint_stack.version == 2:
        v2.assign_group(layer)
    sync_layer(layer, context)


def rename_group(group, context):
    if group.uid and group.id_data.paint_stack.version == 2:
        for layer in group.id_data.paint_stack.layers:
            if layer.group_uid == group.uid and layer.group != group.name:
                layer.group = group.name


class MaterialPaintGroup(PropertyGroup):
    parent_uid: StringProperty(options={'HIDDEN'})
    collapsed: BoolProperty(name="Collapse Folder")
    recipe: StringProperty(options={'HIDDEN'})
    color: FloatVectorProperty(name="Paint Color", subtype='COLOR', size=3, min=0, max=1,
                               default=material_recipe.DEFAULT_COLOR, update=material_recipe.control('color'))
    wear: FloatProperty(name="Edge Wear", min=0, max=1, default=.39, update=material_recipe.control('wear'))
    dirt: FloatProperty(name="Dirt", min=0, max=1, default=.35, update=material_recipe.control('dirt'))
    scale: FloatProperty(name="Scale", min=.01, max=100, default=48, update=material_recipe.control('scale'))
    seed: IntProperty(name="Seed", min=0, max=16777215, default=7, update=material_recipe.control('seed'))
    name: StringProperty(name="Group", update=rename_group)
    uid: StringProperty(options={'HIDDEN'})
    isolate: BoolProperty(name="Isolate Group")
    visible: BoolProperty(name="Show Group", default=True, update=sync_group)
    opacity: FloatProperty(name="Group Opacity", min=0, max=1, default=1, update=sync_group)


def layer_node(tree, layer, kind, role, location):
    node = tree.nodes.new(kind)
    node["paint_uid"] = layer.uid
    node["paint_role"] = role
    node.label = layer.name + " · " + CHANNELS.get(role, role.title())
    node.location = location
    return node


def connect_channels(tree, shader, layer, canvas):
    x, y = shader.location
    coverage = layer_node(tree, layer, "ShaderNodeMath", "coverage", (x-680, y-400))
    coverage.operation = 'MULTIPLY'
    fill = layer_node(tree, layer, "ShaderNodeMath", "fill", (x-680, y-180))
    fill.operation = 'MAXIMUM'
    live = layer.pattern.kind != 'NONE'
    if live:
        # Apply the mask, clipping and opacity after each channel's inversion.
        mask = layer_node(tree, layer, "ShaderNodeAttribute", "surface_mask", (x-1400, y-700))
        mask.attribute_name = "gu_mask_" + layer.uid
        keep = layer_node(tree, layer, "ShaderNodeMath", "surface_keep", (x-1150, y-700))
        keep.operation = 'SUBTRACT'
        keep.inputs[0].default_value = 1
        tree.links.new(mask.outputs['Fac'], keep.inputs[1])
        tree.links.new(keep.outputs[0], fill.inputs[0])
        visible = layer_node(tree, layer, "ShaderNodeMath", "pattern_alpha", (x-200, y-650))
        visible.operation = 'MULTIPLY'
        tree.links.new(canvas.outputs["Alpha"], visible.inputs[0])
        tree.links.new(coverage.outputs[0], visible.inputs[1])
    else:
        tree.links.new(canvas.outputs["Alpha"], fill.inputs[0])
    clip = layer_node(tree, layer, "ShaderNodeMath", "clip", (x-680, y+20))
    clip.operation = 'MULTIPLY'
    clip.inputs[1].default_value = 1
    tree.links.new(fill.outputs[0], clip.inputs[0])
    tree.links.new(clip.outputs[0], coverage.inputs[0])
    for i, (role, channel) in enumerate(CHANNELS.items()):
        mix = layer_node(tree, layer, "ShaderNodeMix", role, (x-360, y-260*i))
        mix.data_type = 'RGBA' if role == "color" else 'FLOAT'
        if role == "color" and layer.paint_rgb:
            tree.links.new(canvas.outputs["Color"], mix.inputs[7])
        if role == "height":
            normal = shader.inputs["Normal"]
            bump = normal.links[0].from_node if normal.is_linked else None
            if not bump or bump.get("paint_role") != "bump":
                bump = layer_node(tree, layer, "ShaderNodeBump", "bump", (x-160, y-790))
                del bump["paint_uid"]
                bump.inputs["Distance"].default_value = .02
                if normal.is_linked:
                    tree.links.new(normal.links[0].from_socket, bump.inputs["Normal"])
                tree.links.new(bump.outputs["Normal"], normal)
                bump.inputs["Height"].default_value = 0
            target = bump.inputs["Height"]
        else:
            target = shader.inputs[channel]
        base = mix.inputs[6 if role == "color" else 2]
        if target.is_linked:
            tree.links.new(target.links[0].from_socket, base)
        else:
            base.default_value = target.default_value
        if live:
            pos = y - 290 * i
            response = layer_node(tree, layer, "ShaderNodeMath", "response_" + role, (x-1750, pos))
            response.operation = 'MULTIPLY_ADD'
            tree.links.new(canvas.outputs["Alpha"], response.inputs[0])
            weight = layer_node(tree, layer, "ShaderNodeMath", "weight_" + role, (x-1520, pos))
            weight.operation = 'MULTIPLY'
            tree.links.new(response.outputs[0], weight.inputs[0])
            tree.links.new(coverage.outputs[0], weight.inputs[1])
            tree.links.new(weight.outputs[0], mix.inputs[0])
        else:
            tree.links.new(coverage.outputs[0], mix.inputs[0])
        tree.links.new(mix.outputs[2 if role == "color" else 0], target)
    sync_layer(layer, None)


def select_layer_target(layer, _context):
    layer.edit_effect = ""
    if layer == layer.id_data.paint_stack.active:
        select_canvas(layer.id_data)


def add_mask(layer, source=None):
    import numpy as np
    mat = layer.id_data
    tree = mat.node_tree
    size = mat.paint_stack.resolution
    owned = {n.get("paint_role"): n for n in tree.nodes if n.get("paint_uid") == layer.uid}
    coverage = owned["coverage"]
    x, y = coverage.location
    title = layer.name if mat.paint_stack.version == 2 else mat.name
    image = new_canvas(mat.paint_stack, title + " Layer Mask", white=True)
    if source:
        copy_pixels(mat.paint_stack, source, image)
    image.pack()
    layer.mask = image
    if layer.locked or mat.paint_stack.delivery.locked:
        material_layers.lock(layer, None)
    node = layer_node(tree, layer, "ShaderNodeTexImage", "mask", (x-320, y-430))
    node.image = image
    invert = layer_node(tree, layer, "ShaderNodeMath", "invert", (x, y-460))
    invert.operation = 'MULTIPLY_ADD'
    tree.links.new(node.outputs["Alpha"], invert.inputs[0])
    product = layer_node(tree, layer, "ShaderNodeMath", "masked", (x, y-210))
    product.operation = 'MULTIPLY'
    tree.links.new(coverage.inputs[0].links[0].from_socket, product.inputs[0])
    tree.links.new(invert.outputs[0], product.inputs[1])
    tree.links.new(product.outputs[0], coverage.inputs[0])
    sync_layer(layer, None)


class MATERIAL_OT_paint_layer_mask(bpy.types.Operator):
    bl_idname = "material.paint_layer_mask"
    bl_label = "Add Layer Mask"
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        if not MATERIAL_OT_paint_layer_edit.poll(context):
            return False
        return not context.object.active_material.paint_stack.active.mask

    def execute(self, context):
        layer = context.object.active_material.paint_stack.active
        add_mask(layer)
        context.view_layer.update()
        layer.edit_mask = True
        return {'FINISHED'}


class MATERIAL_OT_paint_layer_mask_clear(bpy.types.Operator):
    """Detach the active layer mask without erasing its image or the painted layer"""
    bl_idname = "material.paint_layer_mask_clear"
    bl_label = "Clear Layer Mask"
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        mat = getattr(context.object, "active_material", None)
        return bool(mat and mat.is_editable and mat.node_tree and mat.paint_stack.active and
                    mat.paint_stack.active.mask and mat.paint_stack.inspection in {'MATERIAL', 'mask'})

    def execute(self, context):
        mat = context.object.active_material
        stack = mat.paint_stack
        layer = stack.active
        tree = mat.node_tree
        # Only undo the links installed by add_mask. Leave hand-edited graphs intact.
        nodes = {n.get("paint_role"): n for n in tree.nodes if n.get("paint_uid") == layer.uid}
        image, invert, product, coverage = (nodes.get(key) for key in ("mask", "invert", "masked", "coverage"))
        if not (image and invert and product and coverage and image.type == 'TEX_IMAGE' and
                image.image == layer.mask and invert.type == product.type == coverage.type == 'MATH' and
                invert.operation == 'MULTIPLY_ADD' and product.operation == 'MULTIPLY' and
                product.inputs[0].is_linked and
                product.inputs[0].links[0].from_node == nodes.get("clip")):
            self.report({'WARNING'}, "The layer mask nodes have been edited")
            return {'CANCELLED'}

        expected = {(image.outputs["Alpha"], invert.inputs[0]),
                    (invert.outputs[0], product.inputs[1]),
                    (product.outputs[0], coverage.inputs[0])}
        owned = {image, invert, product}
        actual = {(link.from_socket, link.to_socket) for link in tree.links
                  if link.from_node in owned and not link.to_node.get("paint_inspection")}
        if (actual != expected or image.inputs[0].is_linked or
                any(s.is_linked for s in invert.inputs[1:]) or product.inputs[2].is_linked):
            self.report({'WARNING'}, "The layer mask connections have been edited")
            return {'CANCELLED'}

        if stack.inspection == 'mask':
            stack.inspection = 'MATERIAL'
        layer.edit_mask = False
        tree.links.new(product.inputs[0].links[0].from_socket, coverage.inputs[0])
        for node in (product, invert, image):
            tree.nodes.remove(node)
        layer.mask = None
        layer.invert_mask = False
        layer.use_mask = True
        context.view_layer.update()
        select_canvas(mat)
        return {'FINISHED'}


class PaintStyle(PropertyGroup):
    use_gpu: BoolProperty(name="GPU Brushwork", description="Use a compute shader with a CPU fallback")
    finish: FloatProperty(name="Surface Grain", min=0, max=1)
    weave: FloatProperty(name="Canvas Weave", min=0, max=1)
    lighting: FloatProperty(name="Baked Light", min=0, max=1)
    shade_tint: FloatVectorProperty(name="Shadow Tint", size=3, subtype='COLOR', min=0, max=1, default=(.3, .37, .6))
    edge: FloatProperty(name="Edge Light", min=0, max=1)
    cavity: FloatProperty(name="Cavity Shadow", min=0, max=1)
    palette: FloatProperty(name="Palette Influence", min=0, max=1)
    shadow: FloatVectorProperty(name="Shadows", size=3, subtype='COLOR', min=0, max=1, default=(.02, .03, .08))
    middle: FloatVectorProperty(name="Midtones", size=3, subtype='COLOR', min=0, max=1, default=(.42, .18, .09))
    light: FloatVectorProperty(name="Highlights", size=3, subtype='COLOR', min=0, max=1, default=(1, .84, .5))
    protect: FloatProperty(name="Protect Detail", min=0, max=1, default=.7)
    strokes: FloatProperty(name="Brushwork", min=0, max=1, default=.65)
    size: IntProperty(name="Stroke Width", min=2, max=96, default=9)
    seed: IntProperty(name="Seed", min=0, default=17)
    direction: FloatProperty(name="Flat Area Direction", subtype='ANGLE', default=.45)
    simplify: FloatProperty(name="Simplify", min=0, max=1, default=.35)
    levels: IntProperty(name="Tone Bands", min=2, max=64, default=12)
    contrast: FloatProperty(name="Contrast", min=0, max=3, default=1.1)


def set_channel_blend(tree, mix, role, mode):
    # Blender exposes blend operations only on color mixes. Use grayscale for
    # scalar channels, retaining the original float sockets for plain Mix.
    rgba = role == "color" or mode != 'MIX'
    if rgba != (mix.data_type == 'RGBA'):
        old = mix.inputs[2 if rgba else 6]
        new = mix.inputs[6 if rgba else 2]
        targets = [link.to_socket for link in mix.outputs[0 if rgba else 2].links]
        if old.is_linked:
            source = old.links[0].from_socket
            tree.links.remove(old.links[0])
            tree.links.new(source, new)
        else:
            new.default_value = (old.default_value,) * 3 + (1,) if rgba else old.default_value[0]
        mix.data_type = 'RGBA' if rgba else 'FLOAT'
        for target in targets:
            tree.links.new(mix.outputs[2 if rgba else 0], target)
    if rgba:
        mix.blend_type = mode


def update_channel(settings, context):
    layer, role = channel_owner(settings)
    if not layer:
        return
    sync_channel(layer, role, settings, context)
    material_anchors.queue(layer.id_data)
    # A rebuilt source can invalidate links even if the pattern kind didn't change.
    for target in CHANNELS:
        if role in pattern_chain(layer, target)[1:]:
            sync_channel(layer, target, getattr(layer, target + "_settings"), context)


def pattern_mask_get(settings):
    # Saved patterns predating ranges only have a coverage multiplier in their shader.
    return settings.get("pattern_mask", settings.pattern != 'NONE')


def pattern_mask_set(settings, value):
    settings["pattern_mask"] = value


def choose_channel_pattern(settings, context):
    if "pattern_mask" not in settings:
        settings["pattern_mask"] = False
    update_channel_source(settings, context)


def update_channel_source(settings, context):
    if settings.baked:
        settings.baked = None
    else:
        update_channel(settings, context)


def sync_channel(layer, role, settings, context):
    tree = layer.id_data.node_tree
    if not tree or not layer.uid:
        return
    nodes = {n.get("paint_role"): n for n in tree.nodes if n.get("paint_uid") == layer.uid}
    mix = nodes.get(role)
    if not mix:
        return
    set_channel_blend(tree, mix, role, settings.blend)
    if layer.raster and "raster_" + role in nodes:
        texture = nodes["raster_" + role]
        tree.links.new(texture.outputs['Color'], mix.inputs[7 if mix.data_type == 'RGBA' else 3])
        sync_layer(layer, context)
        return
    owner = pattern_owner(layer, role)
    linked = owner != role
    pattern = getattr(layer, owner + "_settings")
    interpolate = pattern.pattern != 'NONE' and not settings.use_pattern_as_mask
    # Color socket defaults clamp negative heights. Linked floats remain signed.
    if role == "height":
        signed = nodes.get("signed_height")
        needs_signed = settings.blend != 'MIX' and not interpolate
        if needs_signed and not signed:
            active = tree.nodes.active
            x, y = mix.location
            signed = layer_node(tree, layer, "ShaderNodeValue", "signed_height", (x - 200, y - 150))
            tree.links.new(signed.outputs[0], mix.inputs[7])
            tree.nodes.active = active
        elif not needs_signed and signed:
            tree.nodes.remove(signed)
    prefix = "uv_" + role + "_"
    output = nodes.get(prefix + "weight") or nodes.get(prefix + "range")
    surface = pattern.pattern in SURFACE_KINDS
    source_key = pattern.pattern
    signal = None
    if linked and pattern.pattern != 'NONE':
        # Share the raw signal before strength, masking and blending.
        source_strength = nodes.get("uv_" + owner + "_strength")
        if source_strength and source_strength.inputs[0].is_linked:
            signal = source_strength.inputs[0].links[0].from_socket
            source_key = "linked:" + owner
        else:
            source_key = 'NONE'
    elif surface:
        source_key += ":baked" if settings.baked else ":" + settings.mapping
    if interpolate:
        source_key += ":range"
    if output and output.get("kind") != source_key:
        for key, node in nodes.items():
            if key and key.startswith(prefix):
                group = node.node_tree if node.type == 'GROUP' else None
                tree.nodes.remove(node)
                if group and not group.users and group.get("pattern_uid") == layer.uid:
                    bpy.data.node_groups.remove(group)
        output = None
    if pattern.pattern != 'NONE' and (not linked or signal is not None):
        if not output:
            active = tree.nodes.active
            x, y = mix.location
            created = {}

            def add(kind, key):
                pos = (x - 850 + 170 * (len(created) % 5), y - 1400 - 65 * (len(created) // 5))
                node = layer_node(tree, layer, kind, prefix + key, pos)
                node.hide = True
                node.select = False
                created[key] = node
                return node

            def op(name, *args):
                node = add("ShaderNodeMath", str(len(created)))
                node.operation = name
                for socket, arg in zip(node.inputs, args):
                    surface_patterns.connect(tree, socket, arg)
                return node.outputs[0]

            if not linked:
                if surface and settings.baked:
                    tex = add("ShaderNodeTexImage", "baked")
                    tex.image = settings.baked
                    signal = tex.outputs["Alpha"]
                elif surface:
                    group = add("ShaderNodeGroup", "surface")
                    group.node_tree = surface_patterns.pattern_group(layer, settings)
                    signal = group.outputs["Alpha"]
                else:
                    uv = add("ShaderNodeTexCoord", "coords")
                    split = add("ShaderNodeSeparateXYZ", "split")
                    tree.links.new(uv.outputs["UV"], split.inputs[0])
                    signal = channel_pattern(settings.pattern, split.outputs[0], split.outputs[1], settings.scale, op)
            strength = add("ShaderNodeMath", "strength")
            strength.operation = 'MULTIPLY_ADD'
            tree.links.new(signal, strength.inputs[0])
            if interpolate:
                output = add("ShaderNodeMix", "range")
                output.data_type = 'RGBA' if role == "color" else 'FLOAT'
                tree.links.new(strength.outputs[0], output.inputs[0])
            else:
                output = add("ShaderNodeMath", "weight")
                output.operation = 'MULTIPLY'
                driver = nodes.get("weight_" + role, nodes["coverage"])
                tree.links.new(driver.outputs[0], output.inputs[0])
                tree.links.new(strength.outputs[0], output.inputs[1])
                if mix.inputs[0].is_linked and mix.inputs[0].links[0].from_node == driver:
                    tree.links.remove(mix.inputs[0].links[0])
            output["kind"] = source_key
            tree.nodes.active = active
        else:
            from math import tau
            strength = nodes[prefix + "strength"]
            if linked:
                socket = strength.inputs[0]
                if not socket.is_linked or socket.links[0].from_socket != signal:
                    tree.links.new(signal, socket)
            elif surface and not settings.baked:
                group = nodes[prefix + "surface"]
                if group.node_tree.users > 1:
                    group.node_tree = group.node_tree.copy()
                inner = group.node_tree.nodes
                surface_patterns.sync_group_parameters(inner, settings)
                for node in inner:
                    if node.type == 'UVMAP':
                        node.uv_map = settings.uv_map
                    elif node.type == 'TEX_IMAGE':
                        node.image = settings.image
            elif not surface:
                for axis in nodes[prefix + "split"].outputs[:2]:
                    for link in axis.links:
                        link.to_node.inputs[1].default_value = settings.scale * tau
        scale, offset = pattern_response(settings)
        strength.inputs[1].default_value = scale
        strength.inputs[2].default_value = offset
        if interpolate:
            # Scalar blend changes can move the destination between float and color sockets.
            socket = mix.inputs[7 if mix.data_type == 'RGBA' else 3]
            source = output.outputs[2 if role == "color" else 0]
            for link in list(source.links):
                if link.to_node == mix and link.to_socket != socket:
                    tree.links.remove(link)
            if not socket.is_linked or socket.links[0].from_socket != source:
                tree.links.new(source, socket)
    if role == "color" and (layer.paint_rgb or nodes.get("pigment")):
        high = output.inputs[7] if interpolate else mix.inputs[7]
        if not high.is_linked:
            source = nodes["canvas" if layer.paint_rgb else "pigment"]
            tree.links.new(source.outputs["Color"], high)
    sync_layer(layer, context)


class MaterialPaintChannel(PropertyGroup):
    uid: StringProperty(options={'HIDDEN'})
    pattern_source: EnumProperty(
        name="Link Pattern From", description="Share a pattern while keeping this channel's values and strength",
        items=pattern_source_items, update=update_channel)
    blend: EnumProperty(name="Blend", items=[
        ('MIX', "Mix", "Replace the underlying value"),
        ('MULTIPLY', "Multiply", "Multiply by the underlying value"),
        ('SCREEN', "Screen", "Multiply the inverted values and invert the result"),
        ('OVERLAY', "Overlay", "Multiply shadows and screen highlights"),
        ('ADD', "Add", "Add to the underlying value"),
        ('SUBTRACT', "Subtract", "Subtract from the underlying value"),
    ], update=update_channel)
    pattern: EnumProperty(name="Pattern", description="Vary this channel across the surface", items=[
        ('NONE', "None", "Use the full painted coverage"),
    ] + surface_patterns.UV_KINDS + surface_patterns.KINDS[1:], update=choose_channel_pattern)
    invert_pattern: BoolProperty(
        name="Invert Pattern", description="Reverse the pattern for this channel only, before applying strength",
        update=update_channel)
    use_pattern_as_mask: BoolProperty(
        name="Use Pattern as Mask",
        description="Vary coverage instead of interpolating between the low and high values",
        get=pattern_mask_get, set=pattern_mask_set, update=update_channel)
    mapping: EnumProperty(name="Mapping", items=surface_patterns.MAPPINGS, update=update_channel_source)
    uv_map: StringProperty(name="UV Map", update=update_channel_source)
    size: FloatProperty(name="Size", min=.0001, soft_max=2, default=.12, precision=4, update=update_channel_source)
    seed: IntProperty(name="Seed", min=0, max=16777215, default=7, update=update_channel_source)
    angle: FloatProperty(name="Rotation", subtype='ANGLE', min=0, max=6.283185, update=update_channel_source)
    image: PointerProperty(type=bpy.types.Image, update=update_channel_source)
    baked: PointerProperty(type=bpy.types.Image, update=update_channel)
    scale: FloatProperty(name="Scale", description="Repeats per UV tile", min=.01, soft_max=100,
                         default=8, update=update_channel)
    strength: FloatProperty(name="Strength", subtype='FACTOR', min=0, max=1, default=1, update=update_channel)

    @property
    def kind(self):
        return self.pattern


def copy_channels(source, layer):
    if layer.id_data.paint_stack.version == 2:
        v2.copy_effects(source, layer)
        from . import material_channels
        material_channels.copy_outputs(source, layer)
        if source.raster:
            from . import material_flatten
            material_flatten.connect(layer, material_flatten.stored(source))
    for role in CHANNELS:
        src = getattr(source, role + "_settings")
        dst = getattr(layer, role + "_settings")
        setattr(layer, "low_" + role, getattr(source, "low_" + role))
        if src.pattern != 'NONE' or "pattern_mask" in src:
            dst.use_pattern_as_mask = src.use_pattern_as_mask
        for key in ("blend", "scale", "strength", "invert_pattern", "mapping", "uv_map", "size",
                    "seed", "angle", "image", "pattern", "baked"):
            if src.is_property_set(key):
                setattr(dst, key, getattr(src, key))

    # All local graphs must exist before reconnecting shared signals.
    for role in CHANNELS:
        src = getattr(source, role + "_settings")
        if src.pattern_source != 'NONE':
            getattr(layer, role + "_settings").pattern_source = src.pattern_source


class MATERIAL_OT_channel_pattern_bake(bpy.types.Operator):
    bl_idname = "material.channel_pattern_bake"
    bl_label = "Bake Channel Pattern"
    bl_description = "Freeze this pattern on the active UV map for compositing and export"
    bl_options = {'UNDO'}

    channel: EnumProperty(items=[(key, name, "") for key, name in CHANNELS.items()])
    restore: BoolProperty(options={'HIDDEN'})

    @classmethod
    def poll(cls, context):
        mat = getattr(context.object, "active_material", None)
        return bool(mat and mat.is_editable and mat.paint_stack.active and context.object.type == 'MESH')

    def execute(self, context):
        import numpy as np
        obj = context.object
        mat = obj.active_material
        stack = mat.paint_stack
        layer = stack.active
        owner = pattern_owner(layer, self.channel)
        settings = getattr(layer, owner + "_settings")
        if self.restore:
            settings.baked = None
            return {'FINISHED'}
        role = "uv_" + owner + "_surface"
        node = next((n for n in mat.node_tree.nodes if n.get("paint_uid") == layer.uid and
                     n.get("paint_role") == role), None)
        if not node or not node.node_tree or surface_patterns.SurfacePattern.missing(settings):
            self.report({'WARNING'}, "Check the channel pattern and its source image")
            return {'CANCELLED'}
        if not obj.data.uv_layers.active:
            self.report({'WARNING'}, "Unwrap the mesh before baking a channel")
            return {'CANCELLED'}
        image = new_canvas(stack, layer.name + " " + CHANNELS[owner] + " Pattern", floating=True)
        try:
            surface_patterns.bake_signals(context, obj, layer, node.node_tree, image)
            pixels = np.empty((stack.resolution ** 2, 4), dtype=np.float32)
            for number in tile_numbers(stack):
                buffer = tile_buffer(image, number)
                buffer.pixels.foreach_get(pixels.ravel())
                if not np.isfinite(pixels).all():
                    raise ValueError("Non-finite samples in channel pattern")
                pixels[:, 3] = np.clip(pixels[:, 0], 0, 1)
                pixels[:, :3] = 1
                buffer.pixels.foreach_set(pixels.ravel())
            image.update()
            image.pack()
        except (RuntimeError, ValueError) as error:
            bpy.data.images.remove(image)
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}
        settings.baked = image
        context.view_layer.update()
        select_canvas(mat)
        return {'FINISHED'}


class MaterialPaintLayer(PropertyGroup):
    raster: BoolProperty(default=False, options={'HIDDEN'})
    marked: BoolProperty(name="Select for Batch Editing")
    locked: BoolProperty(name="Lock Paint", description="Protect the layer's paint images from brush strokes",
                         update=material_layers.lock)
    recipe_role: StringProperty(options={'HIDDEN'})
    group_uid: StringProperty(options={'HIDDEN'})
    anchor_name: StringProperty(name="Anchor Name")
    edit_effect: StringProperty(options={'HIDDEN'})
    selected_effect: StringProperty(options={"HIDDEN"})
    effects: CollectionProperty(type=v2.MaterialPaintEffect)
    # Existing paint values remain the high endpoints and the unpatterned values.
    low_color: FloatVectorProperty(name="Low Color", subtype='COLOR', size=3, min=0, max=1, update=sync_layer)
    low_roughness: FloatProperty(name="Low Roughness", min=0, max=1, update=sync_layer)
    low_metallic: FloatProperty(name="Low Metallic", min=0, max=1, default=1, update=sync_layer)
    low_height: FloatProperty(name="Low Height", min=-1, max=1, default=-.05, update=sync_layer)
    color_settings: PointerProperty(type=MaterialPaintChannel)
    roughness_settings: PointerProperty(type=MaterialPaintChannel)
    metallic_settings: PointerProperty(type=MaterialPaintChannel)
    height_settings: PointerProperty(type=MaterialPaintChannel)
    baked_mask: PointerProperty(type=bpy.types.Image)
    pattern: PointerProperty(type=surface_patterns.SurfacePattern)
    amount_color: FloatProperty(name="Intensity", min=0, max=1, default=1, update=sync_layer)
    invert_color: BoolProperty(name="Invert", update=sync_layer)
    amount_height: FloatProperty(name="Intensity", min=0, max=1, default=1, update=sync_layer)
    invert_height: BoolProperty(name="Invert", update=sync_layer)
    amount_roughness: FloatProperty(name="Intensity", min=0, max=1, default=1, update=sync_layer)
    invert_roughness: BoolProperty(name="Invert", update=sync_layer)
    amount_metallic: FloatProperty(name="Intensity", min=0, max=1, default=1, update=sync_layer)
    invert_metallic: BoolProperty(name="Invert", update=sync_layer)
    sculpt_flow: FloatProperty(name="Sculpt Paint", min=0, max=1, subtype='FACTOR',
                               description="Add paint coverage where a mesh sculpt stroke moves the surface")
    style: PointerProperty(type=PaintStyle)
    preview: PointerProperty(type=bpy.types.Image)
    pigment: PointerProperty(type=bpy.types.Image)
    is_filter: BoolProperty()
    edit_color: BoolProperty(name="Paint Color Image", update=select_layer_target)
    group: StringProperty(name="Group", description="Enter a shared group name or clear to ungroup", update=assign_group)
    clip: BoolProperty(name="Clip to Layer Below", update=lambda layer, ctx: sync_clips(layer.id_data.paint_stack))
    exposure: FloatProperty(name="Exposure", min=-8, max=8, update=sync_layer)
    saturation: FloatProperty(name="Saturation", min=0, max=2, default=1, update=sync_layer)
    roughness_offset: FloatProperty(name="Roughness Offset", min=-1, max=1, update=sync_layer)
    fill: BoolProperty(name="Fill Layer", description="Cover the whole surface while retaining painted alpha", update=sync_layer)
    mask: PointerProperty(type=bpy.types.Image)
    use_mask: BoolProperty(name="Enable Mask", default=True, update=sync_layer)
    edit_mask: BoolProperty(name="Paint Mask", update=select_layer_target)
    invert_mask: BoolProperty(name="Invert Mask", update=sync_layer)
    uid: StringProperty(options={'HIDDEN'})
    canvases: CollectionProperty(type=targets.MaterialChannelCanvas)
    paint_target: StringProperty(default="color", options={'HIDDEN'})
    paint_rgb: BoolProperty(description="Use the coverage canvas RGB for Base Color", options={'HIDDEN'})
    coverage: PointerProperty(type=bpy.types.Image)
    color: FloatVectorProperty(name="Base Color", subtype='COLOR', size=3, min=0, max=1,
                               default=(.32, .12, .04), update=sync_layer)
    roughness: FloatProperty(name="Roughness", min=0, max=1, default=.6, update=sync_layer)
    metallic: FloatProperty(name="Metallic", min=0, max=1, update=sync_layer)
    lock_color: BoolProperty(name="Lock Base Color", update=sync_layer)
    lock_roughness: BoolProperty(name="Lock Roughness", update=sync_layer)
    lock_metallic: BoolProperty(name="Lock Metallic", update=sync_layer)
    lock_height: BoolProperty(name="Lock Height", update=sync_layer)
    height: FloatProperty(name="Height", min=-1, max=1, update=sync_layer)
    opacity: FloatProperty(name="Opacity", min=0, max=1, default=1, update=sync_layer)
    visible: BoolProperty(name="Visible", default=True, update=sync_layer)


def inspect_channel(stack, _context):
    tree = stack.id_data.node_tree
    if not tree or not stack.active:
        return
    # Keep the original material output and all of its connections intact.
    previous = next((node for node in tree.nodes if node.get("paint_original_output")), None)
    if previous:
        previous.is_active_output = True
        del previous["paint_original_output"]
    for node in list(tree.nodes):
        if node.get("paint_inspection"):
            tree.nodes.remove(node)
    if stack.inspection == 'MATERIAL':
        return

    shader = principled(stack.id_data)
    if not shader:
        return
    original = tree.get_output_node('ALL')
    if stack.inspection in {'coverage', 'mask'}:
        # Inspect the effective mask before layer opacity, clipping and painted coverage.
        role = 'invert' if stack.inspection == 'mask' else 'coverage'
        if role == 'coverage' and stack.active.pattern.kind != 'NONE':
            role = 'pattern_alpha'
        source = next((node.outputs[0] for node in tree.nodes if node.get("paint_uid") == stack.active.uid
                       and node.get("paint_role") == role), None)
        if not source and stack.inspection == 'mask':
            stack.inspection = 'MATERIAL'
            return
    else:
        socket = shader.inputs["Normal" if stack.inspection in {'normal', 'height'}
                               else CHANNELS[stack.inspection]]
        if stack.inspection == 'height' and socket.is_linked and socket.links[0].from_node.type == 'BUMP':
            socket = socket.links[0].from_node.inputs["Height"]
        source = socket.links[0].from_socket if socket.is_linked else None
    if not source:
        return

    def add(kind, dx):
        node = tree.nodes.new(kind)
        node["paint_inspection"] = True
        node.location = original.location.x + dx, original.location.y - 750
        return node

    original["paint_original_output"] = True
    if stack.inspection in {'normal', 'height'}:
        remap = add("ShaderNodeVectorMath", -220)
        remap.operation = 'MULTIPLY_ADD'
        tree.links.new(source, remap.inputs[0])
        remap.inputs[1].default_value = (.5, .5, .5)
        remap.inputs[2].default_value = (.5, .5, .5)
        source = remap.outputs[0]
    emission = add("ShaderNodeEmission", 0)
    output = add("ShaderNodeOutputMaterial", 220)
    tree.links.new(source, emission.inputs["Color"])
    tree.links.new(emission.outputs[0], output.inputs["Surface"])
    output.is_active_output = True
    select_canvas(stack.id_data)


def activate_layer(stack, context):
    if stack.active and stack.active.coverage:
        select_canvas(stack.id_data)
        if stack.inspection != 'MATERIAL':
            inspect_channel(stack, context)


class MATERIAL_OT_paint_stack_pack(bpy.types.Operator):
    bl_idname = "material.paint_stack_pack"
    bl_label = "Pack Paint Images"
    bl_description = "Refresh packed paint images and restore missing canvas nodes from the material"
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        return MATERIAL_OT_paint_layer_edit.poll(context)

    def execute(self, context):
        mat = context.object.active_material
        stack = mat.paint_stack
        tree = mat.node_tree
        nodes = {(n.get("paint_uid"), n.get("paint_role")): n for n in tree.nodes if n.get("paint_uid")}
        if stack.version == 2:
            issue = next(image_issues(stack), None)
            if issue:
                self.report({'WARNING'}, issue)
                return {'CANCELLED'}
        jobs = []
        for layer in stack.layers:
            if layer.pattern.kind != 'NONE' or layer.baked_mask:
                continue
            for role, target, image in (("canvas", "fill", layer.coverage), ("mask", "invert", layer.mask)):
                dest = nodes.get((layer.uid, target))
                if role == "mask" and not dest and not image:
                    continue
                node = nodes.get((layer.uid, role))
                if not image or not dest or not image.has_data and not image.packed_file:
                    self.report({'WARNING'}, "Missing paint source or processing node on " + layer.name)
                    return {'CANCELLED'}
                socket = dest.inputs[0]
                if (socket.is_linked and socket.links[0].from_node != node) or (node and node.image and node.image != image):
                    self.report({'WARNING'}, "Conflicting image connection on " + layer.name)
                    return {'CANCELLED'}
                jobs.append((layer, role, image, dest, node))
        for layer in stack.layers:
            for image in layer_images(layer):
                if image and image.is_editable and (image.is_dirty or not image.packed_file):
                    image.pack()
        for layer, role, image, dest, node in jobs:
            if image.is_dirty or not image.packed_file:
                image.pack()
            if not node:
                node = layer_node(tree, layer, "ShaderNodeTexImage", role,
                                  (dest.location.x - 320, dest.location.y))
            node.image = image
            if not dest.inputs[0].is_linked:
                tree.links.new(node.outputs["Alpha"], dest.inputs[0])
        context.view_layer.update()
        select_canvas(mat)
        self.report({'INFO'}, "Packed %d paint images" % len(jobs))
        return {'FINISHED'}


class MATERIAL_OT_paint_style_convert(bpy.types.Operator):
    bl_idname = "material.paint_style_convert"
    bl_label = "Convert Full Size to Paint"
    bl_description = "Use the last full-size result as editable color. Duplicate the layer to keep a filter copy"
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        return MATERIAL_OT_paint_refine.poll(context)

    def execute(self, context):
        mat = context.object.active_material
        layer = mat.paint_stack.active
        node = next((node for node in mat.node_tree.nodes if node.get("paint_uid") == layer.uid
                     and node.get("paint_role") == "pigment"), None)
        if not node or not layer.pigment:
            return {'CANCELLED'}
        node.image = layer.pigment
        layer.preview = None
        layer.is_filter = False
        layer.edit_mask = False
        context.view_layer.update()
        layer.edit_color = True
        return {'FINISHED'}


class MaterialPaintResult(PropertyGroup):
    color: PointerProperty(type=bpy.types.Image)
    metallic: PointerProperty(type=bpy.types.Image)
    roughness: PointerProperty(type=bpy.types.Image)
    height: PointerProperty(type=bpy.types.Image)


class MATERIAL_OT_paint_stack_merge(bpy.types.Operator):
    bl_idname = "material.paint_stack_merge"
    bl_label = "Merge Paint to New Images"
    bl_description = "Create four packed maps of the paint contribution, preserving the editable source layers"
    bl_options = {'UNDO'}

    pair: BoolProperty(name="Active Layer and Layer Below")

    @classmethod
    def poll(cls, context):
        return MATERIAL_OT_paint_layer_edit.poll(context) and context.object.active_material.paint_stack.version == 1

    def execute(self, context):
        import numpy as np
        mat = context.object.active_material
        stack = mat.paint_stack
        selected = list(stack.layers)
        if self.pair:
            i = stack.active_index
            if i == 0 or selected[i-1].clip:
                self.report({'WARNING'}, "Select a pair independent of lower clipping")
                return {'CANCELLED'}
            selected = selected[i-1:i+1]
        images = {}
        try:
            for channel, label in CHANNELS.items():
                size = stack.resolution
                name = mat.name + (" Merge " if self.pair else " Flat ") + label
                image = new_canvas(stack, name, floating=True, color=channel == "color")
                images[channel] = image
                image.alpha_mode = 'PREMUL'
                rgba = np.empty((size, size, 4), dtype=np.float32)
                for tile in tile_numbers(stack):
                    values, alpha = composite(stack, channel, layers=selected, tile=tile)
                    rgba[:, :, :3] = values
                    rgba[:, :, 3:] = alpha
                    tile_buffer(image, tile).pixels.foreach_set(rgba.ravel())
                image.update()
                image.pack()
                del values, alpha, rgba
        except (RuntimeError, ValueError, MemoryError) as error:
            for image in images.values():
                bpy.data.images.remove(image)
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        result = stack.results.add()
        result.name = images['color'].name
        for channel, image in images.items():
            setattr(result, channel, image)
        self.report({'INFO'}, "Created four packed images in the Image Editor")
        return {'FINISHED'}


MAPS = [('LIGHT', "Lighting", "Directional light and ambient occlusion"),
        ('POSITION', "Position", "Object coordinates normalized to the bounding box"),
        ('NORMAL', "Object Normal", "Object-space shading normal encoded as RGB"),
        ('AO', "Ambient Occlusion", "Vertex visibility against this object, white is open"),
        ('CURVATURE', "Curvature", "Convex surfaces above gray, concave surfaces below"),
        ('CAVITY', "Cavity", "Strength of concave bends"),
        ('COVERAGE', "UV Coverage", "Occupied texels of the selected material")]


class MaterialPaintMap(PropertyGroup):
    signature: StringProperty()
    stale: BoolProperty(default=True)
    image: PointerProperty(type=bpy.types.Image)


class MATERIAL_OT_paint_map_check(bpy.types.Operator):
    bl_idname = "material.paint_map_check"
    bl_label = "Check Mesh Maps"
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        return MATERIAL_OT_paint_map_bake.poll(context)

    def execute(self, context):
        from .paint_maps import validate_maps
        validate_maps(context)
        count = sum(item.stale for item in context.object.active_material.paint_stack.maps)
        self.report({'INFO'}, "%d maps need rebaking" % count)
        return {'FINISHED'}


class MATERIAL_OT_paint_map_bake(bpy.types.Operator):
    bl_idname = "material.paint_map_bake"
    bl_label = "Bake Mesh Map"
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        return (MATERIAL_OT_paint_layer_edit.poll(context) and context.object.type == 'MESH' and
                context.object.active_material.paint_stack.tile_count == 1)

    def execute(self, context):
        from .paint_maps import fingerprint, lighting, packed_map, rasterize, validate_maps
        mat = context.object.active_material
        stack = mat.paint_stack
        if stack.map_type == 'LIGHT':
            validate_maps(context)
        obj = context.object.evaluated_get(context.evaluated_depsgraph_get())
        slots = {i for i, slot in enumerate(obj.material_slots) if slot.material and slot.material.original == mat}
        mesh = obj.to_mesh()
        try:
            rgba = (lighting(stack) if stack.map_type == 'LIGHT' else
                    rasterize(mesh, slots, stack.resolution, stack.map_type, classic=stack.version == 1))
            signature = fingerprint(mesh, slots, stack.resolution)
        except ValueError as error:
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}
        finally:
            obj.to_mesh_clear()
        image = packed_map(mat.name + " " + stack.map_type.title(), rgba)
        entry = stack.maps.get(stack.map_type) or stack.maps.add()
        entry.name = stack.map_type
        entry.image = image
        entry.signature = signature
        entry.stale = False
        return {'FINISHED'}


class PaintStencilState(PropertyGroup):
    previous: PointerProperty(type=bpy.types.Image)
    generated: PointerProperty(type=bpy.types.Image)
    enabled: BoolProperty()
    inverted: BoolProperty()


class MATERIAL_OT_paint_map_restrict(bpy.types.Operator):
    bl_idname = "material.paint_map_restrict"
    bl_label = "Restrict Projected Painting"
    bl_description = "Apply the mesh selection as the scene's Texture Paint stencil"
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        return bool(context.scene.paint_stencil.generated or MATERIAL_OT_paint_map_bake.poll(context))

    def execute(self, context):
        from .paint_maps import mask_values, packed_map, validate_maps
        import numpy as np
        state = context.scene.paint_stencil
        settings = context.tool_settings.image_paint
        if state.generated:
            if settings.stencil_image == state.generated:
                settings.stencil_image = state.previous
                settings.invert_stencil = state.inverted
                settings.use_stencil_layer = state.enabled
            state.generated = state.previous = None
            return {'FINISHED'}
        validate_maps(context)
        stack = context.object.active_material.paint_stack
        try:
            values = mask_values(stack)
        except ValueError as error:
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}
        rgba = np.ones((*values.shape, 4), dtype=np.float32)
        rgba[:, :, :3] = values[:, :, None]
        state.previous = settings.stencil_image
        state.enabled = settings.use_stencil_layer
        state.inverted = settings.invert_stencil
        state.generated = packed_map("Projected " + stack.map_type.title(), rgba)
        settings.stencil_image = state.generated
        settings.invert_stencil = True
        settings.use_stencil_layer = True
        return {'FINISHED'}


class MATERIAL_OT_paint_map_mask(bpy.types.Operator):
    bl_idname = "material.paint_map_mask"
    bl_label = "New Masked Fill"
    bl_description = "Add a fill layer with an editable mask derived from the current mesh map"
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        return MATERIAL_OT_paint_map_bake.poll(context)

    def execute(self, context):
        from .paint_maps import mask_values, validate_maps
        import numpy as np
        mat = context.object.active_material
        stack = mat.paint_stack
        validate_maps(context)
        try:
            values = mask_values(stack)
        except ValueError as error:
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}
        append_layer(mat, principled(mat))
        layer = stack.active
        layer.name = stack.map_type.title() + " Fill"
        layer.fill = True
        add_mask(layer)
        rgba = np.ones((*values.shape, 4), dtype=np.float32)
        rgba[:, :, 3] = values
        layer.mask.pixels.foreach_set(rgba.ravel())
        layer.mask.update()
        layer.mask.pack()
        context.view_layer.update()
        layer.edit_mask = True
        return {'FINISHED'}


def use_custom_tiles(stack):
    return bool(stack.tile_list.strip())


def set_custom_tiles(stack, enabled):
    # The list stays the source of truth for older files and scripts.
    if not stack.version and enabled != use_custom_tiles(stack):
        stack.tile_list = ", ".join(map(str, v2.tile_ids(stack))) if enabled else ""


class MaterialPaintStack(PropertyGroup):
    delivery: PointerProperty(type=material_sets.MaterialSetOptions)
    template: PointerProperty(type=material_delivery.MaterialExportTemplate)
    search: StringProperty(name="Filter Layers", options={'SKIP_SAVE'})
    select_many: BoolProperty(name="Select Multiple")
    solo: StringProperty(name="Solo Layer", update=material_layers.resync)
    original: PointerProperty(type=bpy.types.Material)
    source_object: PointerProperty(type=bpy.types.Object)
    uv_map: StringProperty(name="UV Map")
    tiles: CollectionProperty(type=v2.MaterialTile)
    uid: StringProperty(options={'HIDDEN'})
    cache_gpu_mib: IntProperty(name="GPU Cache (MiB)", default=128, min=0, max=16384)
    cache_disk_mib: IntProperty(name="Disk Cache (MiB)", default=0, min=0, max=65536)
    cache_mib: IntProperty(name="Preview Cache (MiB)", default=128, min=0, max=2048,
                           description="Maximum retained source composite. Zero disables reuse")
    custom_tiles: BoolProperty(name="Custom", get=use_custom_tiles, set=set_custom_tiles, options=set(),
                               description="Enter individual UDIM numbers. Turn off to clear the list and use the count")
    tile_list: StringProperty(name="UDIM List", description="Separate tile numbers with commas, e.g. 1001, 1002, 1011")
    tile_count: IntProperty(name="UDIM Tiles", min=1, max=100, default=1,
                            description="Consecutive tiles beginning with 1001. One uses a single image")
    export_format: EnumProperty(name="File Format", items=[
        ('EXR', "Linear EXR", "32-bit float with premultiplied alpha"),
        ('PNG', "16-bit PNG", "Straight sRGB color, linear data and height centered at half")])
    export_preset: EnumProperty(name="Export Preset", items=[
        ('SEPARATE', "Separate Maps", "Paint contribution with independent channel alpha"),
        ('ORM', "Base Color + ORM", "Opaque occlusion, roughness, metallic packed into RGB"),
        ('UNLIT', "Unlit Color", "Only the painted base color")])
    normal_convention: EnumProperty(name="Normal Format", items=[
        ('OPENGL', "OpenGL (+Y)", "Positive green axis"), ('DIRECTX', "DirectX (-Y)", "Negative green axis")])
    normal_strength: FloatProperty(name="Normal Strength", min=0, max=128, default=4)
    light_direction: FloatVectorProperty(name="Light Direction", subtype='DIRECTION', size=3, default=(.36, -.48, .8))
    light_fill: FloatProperty(name="Ambient Fill", min=0, max=1, default=.23)
    light_wrap: FloatProperty(name="Wrap", min=0, max=1, default=.25)
    map_axis: EnumProperty(name="Axis", items=[(c, c, "") for c in "XYZ"], default='Z')
    map_threshold: FloatProperty(name="Threshold", min=0, max=1, default=.5)
    map_width: FloatProperty(name="Transition", min=0, max=1, default=.2)
    map_inverse: BoolProperty(name="Invert Selection")
    maps: CollectionProperty(type=MaterialPaintMap)
    sculpt_maps: CollectionProperty(type=MaterialPaintMap)
    sculpt_padding: IntProperty(name="Edge Padding", min=0, max=32, default=4)
    map_type: EnumProperty(name="Mesh Map", items=MAPS, default='COVERAGE')
    results: CollectionProperty(type=MaterialPaintResult)
    inspection: EnumProperty(
        name="Inspect", update=inspect_channel,
        items=[('MATERIAL', "Material", "Shaded surface"),
               ('coverage', "Coverage", "Active layer alpha and opacity"),
               ('color', "Base Color", "Unlit base color"),
               ('roughness', "Roughness", "Unlit roughness"),
               ('metallic', "Metallic", "Unlit metallic value"),
               ('height', "Height", "Signed height centered on middle gray"),
               ('normal', "Normal", "World-space shading normal encoded as RGB"),
               ('mask', "Layer Mask", "Inspect mask coverage in the material output, white reveals the layer")],
    )
    version: IntProperty(default=0, options={'HIDDEN'})
    resolution: IntProperty(name="Resolution", default=2048, min=32, max=8192,
                            description="Width and height of each paint tile in pixels")
    groups: CollectionProperty(type=MaterialPaintGroup)
    layers: CollectionProperty(type=MaterialPaintLayer)
    active_index: IntProperty(default=0, min=0, update=activate_layer)

    @property
    def active(self):
        return self.layers[self.active_index] if self.active_index < len(self.layers) else None


def principled(material):
    tree = material.node_tree
    if tree:
        output = tree.get_output_node('ALL')
        if output and output.inputs["Surface"].is_linked:
            shader = output.inputs["Surface"].links[0].from_node
            if shader.type == 'BSDF_PRINCIPLED':
                return shader
    return None


def layer_canvas(layer):
    """Image selected for the layer, in paint target priority order."""
    if layer.edit_effect:
        for effect in layer.effects:
            if effect.uid == layer.edit_effect and effect.kind == 'PAINT':
                return effect.frozen
    if layer.edit_mask and layer.mask:
        return layer.mask
    if layer.paint_rgb and layer.paint_target != 'color':
        return targets.canvas(layer, layer.paint_target)
    if layer.edit_color and layer.pigment and not layer.is_filter:
        return layer.pigment
    return layer.coverage


def select_canvas(material):
    tree = material.node_tree
    layer = material.paint_stack.active
    target = layer_canvas(layer)
    if not target:
        return False
    node = next((node for node in tree.nodes if node.get("paint_uid") == layer.uid and
                 node.type == 'TEX_IMAGE' and node.image == target), None)
    if not node:
        return False
    tree.nodes.active = node
    node.select = True
    for i, image in enumerate(material.texture_paint_images or ()):
        if image == target:
            if material.paint_active_slot != i:
                material.paint_active_slot = i
            break
    from .material_workspace import follow
    follow(material, target)
    return True


def append_layer(mat, shader, pattern=None, *, paint_rgb=False):
    stack = mat.paint_stack
    tree = mat.node_tree
    for node in tree.nodes:
        if node.get("paint_uid"):
            node.location.x -= 1050
    layer = stack.layers.add()
    stack.active_index = len(stack.layers) - 1
    layer.uid = uuid4().hex
    if stack.version == 2:
        v2.identify(layer)
    if pattern:
        layer.pattern.assign(pattern)
        layer.name = next(label for kind, label, _ in surface_patterns.KINDS if kind == pattern.kind)
        layer.lock_metallic = layer.lock_roughness = True
        layer.height = -.02
        node = layer_node(tree, layer, "ShaderNodeGroup", "pattern", (0, 0))
        node.node_tree = surface_patterns.pattern_group(layer)
    else:
        layer.paint_rgb = paint_rgb
        if paint_rgb:
            # Color strokes should leave the material underneath intact on other channels.
            layer.lock_roughness = layer.lock_metallic = layer.lock_height = True
        suffix = " Base Color" if paint_rgb else " Coverage"
        image = new_canvas(stack, mat.name + suffix, color=paint_rgb)
        image.pack()
        layer.name = "Paint " + str(len(stack.layers))
        layer.coverage = image
        node = layer_node(tree, layer, "ShaderNodeTexImage", "canvas", (0, 0))
        node.label = layer.name + suffix
        node.image = image
    node.location = shader.location.x - 1000, shader.location.y - 400
    connect_channels(tree, shader, layer, node)
    if stack.delivery.locked:
        material_layers.lock(layer, None)


class MATERIAL_MT_paint_layer_add(bpy.types.Menu):
    bl_idname = "MATERIAL_MT_paint_layer_add"
    bl_label = "Add Layer"

    def draw(self, context):
        self.layout.operator("material.paint_layer_add", text="Add Paint Layer", icon='BRUSH_DATA').kind = 'PAINT'
        self.layout.operator("material.paint_layer_add", text="Add Fill Layer", icon='COLOR').kind = 'FILL'


class MATERIAL_OT_paint_layer_add(bpy.types.Operator):
    bl_idname = "material.paint_layer_add"
    bl_label = "Add Paint Layer"
    bl_options = {'UNDO'}

    # Keep calls from existing scripts and recipes compatible with coverage-only layers.
    kind: EnumProperty(name="Layer Type", options={'SKIP_SAVE'}, items=[
        ('COVERAGE', "Coverage", "Paint the coverage of one material color"),
        ('PAINT', "Paint", "Paint brush colors on a transparent layer"),
        ('FILL', "Fill", "Cover the surface with editable material values"),
    ], default='COVERAGE')

    @classmethod
    def description(cls, context, properties):
        values = bpy.ops.material.paint_layer_add.get_rna_type().properties["kind"].enum_items
        return values[properties.kind].description

    @classmethod
    def poll(cls, context):
        mat = getattr(context.object, "active_material", None)
        return bool(mat and mat.is_editable and mat.paint_stack.version in {1, 2} and
                    mat.paint_stack.inspection == 'MATERIAL' and principled(mat) and
                    (mat.paint_stack.version == 1 or (not v2.binding_error(mat.paint_stack, context.object)
                     and not mat.node_tree.get_output_node('ALL').get("material_preview"))))

    def execute(self, context):
        mat = context.object.active_material
        stack = mat.paint_stack
        fill = self.kind == 'FILL'
        paint_rgb = self.kind == 'PAINT'
        name = f"{'Fill' if fill else 'Paint'} {len(stack.layers) + 1}"
        if stack.version == 2:
            try:
                material_recipe.insert_layer(mat, name, fill=fill, paint_rgb=paint_rgb)
            except ValueError as ex:
                self.report({'WARNING'}, str(ex))
                return {'CANCELLED'}
        else:
            append_layer(mat, principled(mat), paint_rgb=paint_rgb)
            stack.active.name = name
            stack.active.fill = fill
        context.view_layer.update()
        select_canvas(mat)
        return {'FINISHED'}


def reorder_layers(mat, index, destination, *, order_override=None):
    """Reconnect only the managed chain. Refuse an edited graph before changing it."""
    tree = mat.node_tree
    stack = mat.paint_stack
    shader = principled(mat)
    nodes = {(n.get("paint_uid"), n.get("paint_role")): n for n in tree.nodes if n.get("paint_uid")}
    order = [layer.uid for layer in stack.layers]
    removed = order[index]
    connections = {}
    for role, name in CHANNELS.items():
        target = shader.inputs[name if role != "height" else "Normal"]
        if role == "height":
            if not target.is_linked or target.links[0].from_node.get("paint_role") != "bump":
                return False
            target = target.links[0].from_node.inputs["Height"]
        for uid in reversed(order):
            node = nodes.get((uid, role))
            if not node or not target.is_linked or target.links[0].from_node != node:
                return False
            target = node.inputs[6 if node.data_type == 'RGBA' else 2]
        connections[role] = (target.links[0].from_socket if target.is_linked else None,
                             tuple(target.default_value) if role == "color" else
                             target.default_value[0] if node.data_type == 'RGBA' else target.default_value)

    targets.detach_outputs(mat)
    order.pop(index)
    if order_override is not None:
        order = order_override
        for position, key in enumerate(order):
            old = next(i for i, layer in enumerate(stack.layers) if layer.uid == key)
            if old != position:
                stack.layers.move(old, position)
    elif destination is None:
        if stack.solo == removed:
            stack.solo = ""
        stack.layers.remove(index)
        for node in list(tree.nodes):
            if node.get("paint_uid") == removed:
                tree.nodes.remove(node)
    else:
        order.insert(destination, removed)
        stack.layers.move(index, destination)

    for role, name in CHANNELS.items():
        source, default = connections[role]
        for uid in order:
            node = nodes[uid, role]
            base = node.inputs[6 if node.data_type == 'RGBA' else 2]
            if base.is_linked:
                tree.links.remove(base.links[0])
            if source:
                tree.links.new(source, base)
            else:
                if role != "color" and node.data_type == 'RGBA':
                    base.default_value = (default, default, default, 1)
                else:
                    base.default_value = default
            source = node.outputs[2 if node.data_type == 'RGBA' else 0]
        target = shader.inputs[name] if role != "height" else shader.inputs["Normal"].links[0].from_node.inputs["Height"]
        tree.links.new(source, target)
    sync_clips(stack)
    targets.sync_outputs(mat)
    stack.active_index = destination if destination is not None else min(index, len(order)-1)
    return True


class MATERIAL_OT_paint_layer_edit(bpy.types.Operator):
    bl_idname = "material.paint_layer_edit"
    bl_label = "Edit Paint Layers"
    bl_options = {'UNDO'}

    action: EnumProperty(items=[('UP', "Move Up", ""), ('DOWN', "Move Down", ""),
                                ('COPY', "Duplicate", ""), ('REMOVE', "Remove", "")])

    resolve: EnumProperty(name="References", options={'SKIP_SAVE'}, items=[
        ('CANCEL', "Keep Layer", "Cancel removal"),
        ('FREEZE', "Freeze", "Keep each referenced signal as a packed image"),
        ('RELINK', "Relink", "Use a different lower layer")])
    replacement: EnumProperty(name="New Source", items=material_anchors.sources, options={'SKIP_SAVE'})

    def invoke(self, context, _event):
        stack = context.object.active_material.paint_stack
        if self.action == 'REMOVE' and material_anchors.consumers(stack, stack.active.uid):
            self.resolve = 'FREEZE'
            items = material_anchors.sources(self, context)
            if items:
                self.replacement = items[0][0]
            return context.window_manager.invoke_props_dialog(self, title="Remove Referenced Layer")
        return self.execute(context)

    def draw(self, context):
        stack = context.object.active_material.paint_stack
        if self.action == 'REMOVE':
            for layer, effect in material_anchors.consumers(stack, stack.active.uid):
                self.layout.label(text=f"{layer.name} · {effect.name}", icon='LINKED', translate=False)
            self.layout.prop(self, "resolve")
            if self.resolve == 'RELINK':
                if material_anchors.sources(self, context):
                    self.layout.prop(self, "replacement")
                else:
                    self.layout.label(text="No other layer below the reference", icon='INFO')

    @classmethod
    def poll(cls, context):
        return MATERIAL_OT_paint_layer_add.poll(context) and bool(context.object.active_material.paint_stack.active)

    def execute(self, context):
        mat = context.object.active_material
        stack = mat.paint_stack
        index = stack.active_index
        if self.action == 'COPY':
            source = stack.active
            if source.pattern.kind != 'NONE':
                append_layer(mat, principled(mat), source.pattern)
                source = stack.layers[index]
                layer = stack.active
                layer.name = source.name + " Copy"
                copy_channels(source, layer)
                for channel in CHANNELS:
                    for prefix in ("", "lock_", "amount_", "invert_"):
                        setattr(layer, prefix + channel, getattr(source, prefix + channel))
                for key in ("group", "clip", "opacity", "visible", "exposure", "saturation", "roughness_offset"):
                    setattr(layer, key, getattr(source, key))
                if source.mask:
                    add_mask(layer, source.mask)
                    layer.use_mask = source.use_mask
                    layer.invert_mask = source.invert_mask
                if stack.version == 2:
                    if stack.active_index != index + 1:
                        reorder_layers(mat, stack.active_index, index + 1)
                    if stack.active.effects:
                        material_recipe.sync_effects(stack.active)
                return {'FINISHED'}
            if not source.coverage:
                return {'CANCELLED'}
            import numpy as np
            append_layer(mat, principled(mat), paint_rgb=source.paint_rgb)
            layer = stack.active
            source = stack.layers[index]
            layer.name = source.name + " Copy"
            for key in (*CHANNELS, "group", "clip", "opacity", "visible", "fill", "exposure", "saturation", "roughness_offset", *("lock_" + key for key in CHANNELS)):
                setattr(layer, key, getattr(source, key))
            copy_channels(source, layer)
            for item in source.canvases:
                targets.add_canvas(layer, item.name, item.image)
            layer.paint_target = source.paint_target
            targets.sync_outputs(mat)
            copy_pixels(stack, source.coverage, layer.coverage)
            layer.coverage.pack()
            if source.pigment:
                from .paint_style import store_color
                rgba = np.empty(len(source.pigment.pixels), dtype=np.float32)
                source.pigment.pixels.foreach_get(rgba)
                store_color(layer, rgba.reshape(stack.resolution, stack.resolution, 4)[:, :, :3])
                layer.is_filter = source.is_filter
                for prop in source.style.keys():
                    setattr(layer.style, prop, getattr(source.style, prop))
            if source.mask:
                add_mask(layer, source.mask)
                layer.use_mask = source.use_mask
                layer.invert_mask = source.invert_mask
            if stack.version == 2 and stack.active_index != index + 1:
                reorder_layers(mat, stack.active_index, index + 1)
        else:
            destination = {'UP': index+1, 'DOWN': index-1, 'REMOVE': None}[self.action]
            if len(stack.layers) <= 1 or (destination is not None and not 0 <= destination < len(stack.layers)):
                return {'CANCELLED'}
            if destination is not None and not material_anchors.ordered(stack, index, destination):
                self.report({'WARNING'}, "Keep referenced layers below their consumers")
                return {'CANCELLED'}
            if destination is None and material_anchors.consumers(stack, stack.active.uid):
                try:
                    replacement = self.replacement if self.resolve == 'RELINK' else ""
                    material_anchors.remove_source(mat, self.resolve, replacement)
                except (ValueError, RuntimeError) as error:
                    self.report({'WARNING'}, str(error))
                    return {'CANCELLED'}
            elif not reorder_layers(mat, index, destination):
                self.report({'WARNING'}, "The paint node chain has been edited")
                return {'CANCELLED'}
        if stack.version == 2:
            material_anchors.queue(mat)
            if stack.active.effects:
                material_recipe.sync_effects(stack.active)
        context.view_layer.update()
        select_canvas(mat)
        return {'FINISHED'}


class MATERIAL_OT_paint_all_slots(bpy.types.Operator):
    bl_idname = "material.paint_all_slots"
    bl_label = "Select Canvases in All Slots"
    bl_description = "Use each stacked material's active layer for projected painting"
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        return context.object and context.object.type == 'MESH'

    def execute(self, context):
        count = blocked = 0
        for slot in context.object.material_slots:
            mat = slot.material
            if mat and mat.is_editable and mat.paint_stack.version in {1, 2} and mat.paint_stack.active:
                if select_canvas(mat):
                    count += 1
                    blocked += int(mat.paint_stack.delivery.locked or mat.paint_stack.active.locked)
        if not count:
            return {'CANCELLED'}
        context.tool_settings.image_paint.mode = 'MATERIAL'
        self.report({'INFO'}, f"{count} material slots · {blocked} paint locked")
        return {'FINISHED'}


class MATERIAL_OT_paint_stack_setup(bpy.types.Operator):
    bl_idname = "material.paint_stack_setup"
    bl_label = "Set Up Material Painting"
    paint_rgb: BoolProperty(name="Paint Brush Colors", options={'SKIP_SAVE'})
    editable: BoolProperty(name="Editable Material Stack", default=False, options={'SKIP_SAVE'})
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        mat = getattr(context.object, "active_material", None)
        return bool(mat and mat.is_editable and not getattr(getattr(mat, "native_paint", None), "version", 0) and
                    not mat.paint_stack.version and
                    not mat.paint_stack.layers and principled(mat))

    def execute(self, context):
        mat = context.object.active_material
        stack = mat.paint_stack
        shader = principled(mat)
        if self.editable:
            try:
                v2.bind(stack, context.object)
            except ValueError as error:
                self.report({'WARNING'}, str(error))
                return {'CANCELLED'}
        append_layer(mat, shader, paint_rgb=self.paint_rgb)
        stack.version = 2 if self.editable else 1
        if self.editable:
            stack.uid = uuid4().hex
            v2.identify(stack.active)
        context.view_layer.update()
        select_canvas(mat)
        return {'FINISHED'}


class MATERIAL_OT_paint_stack_select(bpy.types.Operator):
    bl_idname = "material.paint_stack_select"
    bl_label = "Select Paint Canvas"
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        mat = getattr(context.object, "active_material", None)
        return bool(mat and mat.is_editable and mat.paint_stack.version in {1, 2} and mat.paint_stack.active)

    def execute(self, context):
        if not select_canvas(context.object.active_material):
            self.report({'WARNING'}, "The paint image node is missing")
            return {'CANCELLED'}
        return {'FINISHED'}


# Scene-linear reflectance, roughness, metallic and signed relief.
PRESETS = {
    'WOOD': ("Warm Wood", (.34, .135, .046), .62, 0, .08),
    'LEATHER': ("Worn Leather", (.16, .052, .022), .48, 0, .04),
    'BRASS': ("Brushed Brass", (.87, .55, .19), .32, 1, .12),
    'STEEL': ("Cool Steel", (.5, .56, .65), .23, 1, .025),
    'CERAMIC': ("Glazed Ceramic", (.08, .42, .37), .16, 0, .14),
    'STONE': ("Chipped Stone", (.31, .29, .26), .89, 0, -.2),
}


class MATERIAL_OT_paint_stack_preset(bpy.types.Operator):
    bl_idname = "material.paint_stack_preset"
    bl_label = "Apply Material Preset"
    bl_options = {'UNDO'}

    preset: EnumProperty(items=[(key, values[0], "") for key, values in PRESETS.items()])

    @classmethod
    def poll(cls, context):
        return MATERIAL_OT_paint_stack_select.poll(context)

    def execute(self, context):
        layer = context.object.active_material.paint_stack.active
        for key, value in zip(CHANNELS, PRESETS[self.preset][1:]):
            if not getattr(layer, "lock_" + key):
                setattr(layer, key, value)
        return {'FINISHED'}


def sculpt_samples(mesh, slots, stack, channel):
    """Bilinear per-corner sampling with a single averaged value on shared UV seams."""
    import numpy as np
    count = len(mesh.vertices)
    loops = len(mesh.loops)
    uv = np.empty((loops, 2), np.float32)
    mesh.uv_layers.active.uv.foreach_get('vector', uv.ravel())
    vertices = np.empty(loops, np.int32)
    mesh.loops.foreach_get('vertex_index', vertices)
    materials = np.empty(len(mesh.polygons), np.int32)
    lengths = np.empty_like(materials)
    mesh.polygons.foreach_get('material_index', materials)
    mesh.polygons.foreach_get('loop_total', lengths)
    selected = np.repeat(np.isin(materials, list(slots)), lengths)
    # Choose the tile from the face center for loops precisely on a tile edge.
    starts = np.cumsum(lengths) - lengths
    centers = np.add.reduceat(uv, starts, axis=0) / lengths[:, None]
    tiles = np.repeat(np.floor(centers).astype(np.int32), lengths, axis=0)
    local = uv - tiles
    selected &= np.all((local >= -1e-5) & (local <= 1.00001), axis=1)
    selected &= (tiles[:, 0] >= 0) & (tiles[:, 0] < 10) & (tiles[:, 1] >= 0)
    ids = 1001 + tiles[:, 0] + 10 * tiles[:, 1]
    result = np.zeros(count, np.float32)
    weights = np.zeros(count, np.int32)
    n = stack.resolution
    for number in tile_numbers(stack):
        use = selected & (ids == number)
        if not use.any():
            continue
        values, alpha = composite(stack, channel if channel != 'coverage' else 'color', tile=number)
        image = (alpha if channel == 'coverage' else values)[:, :, 0]
        x, y = np.clip(local[use]*n - .5, 0, n-1).T
        u, v = x.astype(int), y.astype(int)
        a, b = np.minimum(u+1, n-1), np.minimum(v+1, n-1)
        fx, fy = x-u, y-v
        sample = ((1-fy)*((1-fx)*image[v, u] + fx*image[v, a]) +
                  fy*((1-fx)*image[b, u] + fx*image[b, a]))
        np.add.at(result, vertices[use], sample)
        np.add.at(weights, vertices[use], 1)
    if not weights.any() or not np.isfinite(result).all():
        raise ValueError("Check UV tiles and paint values")
    return result / np.maximum(weights, 1)


class MATERIAL_OT_paint_sculpt_transfer(bpy.types.Operator):
    """Transfer the active material's paint or sculpt a separate height layer"""
    bl_idname = "material.paint_sculpt_transfer"
    bl_label = "Transfer Sculpt and Paint"
    bl_options = {'REGISTER', 'UNDO'}

    mode: EnumProperty(items=(('HEIGHT', "Height to Sculpt Layer", ""),
                              ('COVERAGE', "Paint Coverage to Mask", ""),
                              ('ROUGHNESS', "Roughness to Mask", ""),
                              ('METALLIC', "Metallic to Mask", ""),
                              ('MASK', "Sculpt Mask to Paint Layer Mask", "Add a new mask to the active paint layer"),
                              ('TANGENT', "Tangent Normal", "Encode sculpt normals in the rest tangent frame"),
                              ('CAVITY', "Cavity", "Bake concave relief"),
                              ('WEAR', "Wear", "Bake convex relief"),
                              ('CHECK', "Check Sculpt Maps", "Compare rest mesh, UVs and current geometry"),
                              ('REFRESH', "Refresh Sculpt Maps", "Rebake changed maps in place"),
                              ('RELIEF', "Sculpt Relief to Image", "Pack signed displacement along the surface normal")))
    scale: FloatProperty(name="Height Scale", default=.05, soft_min=-1, soft_max=1)

    @classmethod
    def poll(cls, context):
        obj = context.sculpt_object
        return bool(obj and obj.active_material and obj.active_material.paint_stack.active and
                    obj.data.uv_layers.active and bpy.ops.sculpt.surface_mask.poll())

    def draw(self, context):
        self.layout.prop(self, "mode")
        if self.mode == 'HEIGHT':
            self.layout.prop(self, "scale")
        stack = context.sculpt_object.active_material.paint_stack
        if self.mode in {'TANGENT', 'WEAR', 'CAVITY', 'RELIEF', 'REFRESH'}:
            self.layout.prop(stack, "sculpt_padding")
            if self.mode in {'TANGENT', 'REFRESH'}:
                self.layout.prop(stack, "normal_convention")
        for entry in stack.sculpt_maps:
            self.layout.label(text=entry.name, icon='ERROR' if entry.stale else 'IMAGE_DATA')

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        import numpy as np
        from .paint_maps import fragments
        obj = context.sculpt_object
        mesh = obj.data
        mat = obj.active_material
        stack = mat.paint_stack
        slots = {i for i, slot in enumerate(obj.material_slots) if slot.material == mat}
        if self.mode in {'TANGENT', 'WEAR', 'CAVITY', 'RELIEF', 'CHECK', 'REFRESH'}:
            from .paint_maps import sculpt_bake, sculpt_refresh
            try:
                if self.mode in {'CHECK', 'REFRESH'}:
                    count = sculpt_refresh(mesh, slots, stack, self.mode == 'REFRESH')
                    label = " updated" if self.mode == 'REFRESH' else " need refresh"
                    self.report({'INFO'}, str(count) + " sculpt maps" + label)
                else:
                    image = sculpt_bake(mesh, slots, stack, self.mode)
                    self.report({'INFO'}, "Packed " + image.name)
            except (ValueError, RuntimeError) as ex:
                self.report({'ERROR'}, str(ex))
                return {'CANCELLED'}
            return {'FINISHED'}
        if self.mode == 'MASK':
            attr = mesh.attributes.get(".sculpt_mask")
            if not attr or stack.active.mask:
                self.report({'ERROR'}, "Requires a sculpt mask and a paint layer without a mask")
                return {'CANCELLED'}
            values = np.empty(len(mesh.vertices), np.float32)
            attr.data.foreach_get("value", values)
            add_mask(stack.active)
            image = stack.active.mask
            n = stack.resolution
            for number in tile_numbers(stack):
                rgba = np.zeros((n, n, 4), np.float32)
                for y, x, tri, weights in fragments(mesh, slots, n, tile=number):
                    samples = weights @ values[list(tri.vertices)]
                    rgba[y, x, :3] = samples[:, None]
                    rgba[y, x, 3] = samples if self.mode == 'MASK' else 1
                tile_buffer(image, number).pixels.foreach_set(rgba.ravel())
            image.update()
            image.pack()
            self.report({'INFO'}, "Packed " + image.name)
            return {'FINISHED'}
        if self.mode == 'HEIGHT' and not bpy.ops.sculpt.layer_edit.poll():
            self.report({'ERROR'}, "Height needs a single-user mesh without shape keys")
            return {'CANCELLED'}
        try:
            values = sculpt_samples(mesh, slots, stack, self.mode.lower())
        except ValueError as ex:
            self.report({'ERROR'}, str(ex))
            return {'CANCELLED'}
        attr = mesh.attributes.new(".paint_transfer", 'FLOAT', 'POINT')
        try:
            attr.data.foreach_set("value", values.astype(np.float32))
            if self.mode == 'HEIGHT':
                return bpy.ops.sculpt.layer_edit(action='HEIGHT', name="Paint Height", attribute=attr.name,
                                                 height_scale=self.scale)
            return bpy.ops.sculpt.surface_mask(source='ATTRIBUTE', name=attr.name)
        finally:
            mesh.attributes.remove(attr)


classes = (
    *surface_patterns.classes,
    *material_sets.classes,
    *material_delivery.classes,
    MATERIAL_OT_paint_sculpt_transfer,
    PaintStyle,
    MATERIAL_OT_paint_style,
    MATERIAL_OT_paint_export,
    MATERIAL_OT_paint_write_asset,
    MATERIAL_OT_paint_audit,
    MATERIAL_OT_paint_refresh,
    MATERIAL_OT_paint_refine,
    MATERIAL_OT_paint_style_convert,
    MATERIAL_OT_paint_style_preset,
    v2.MATERIAL_OT_paint_convert_copy,
    *material_effects.classes,
    material_layers.MATERIAL_OT_organize,
    material_anchors.MATERIAL_OT_anchor,
    material_anchors.MATERIAL_OT_follow_reference,
    material_anchors.MATERIAL_OT_paint_reference,
    material_anchors.MATERIAL_OT_paint_effect_remove,
    material_recipe.MATERIAL_OT_recipe_rebake,
    material_recipe.MATERIAL_OT_apply_steel,
    material_recipe.MATERIAL_OT_native_steel_controls,
    MATERIAL_OT_paint_proof,
    v2.MaterialTile,
    v2.MATERIAL_OT_paint_local_copy,
    v2.MaterialPaintEffect,
    MaterialPaintGroup,
    MaterialPaintChannel,
    MATERIAL_OT_channel_pattern_bake,
    targets.MaterialChannelCanvas,
    MaterialPaintLayer,
    PaintStencilState,
    MATERIAL_OT_paint_map_restrict,
    MaterialPaintMap,
    MATERIAL_OT_paint_map_bake,
    MATERIAL_OT_paint_map_mask,
    MATERIAL_OT_paint_map_check,
    MaterialPaintResult,
    MaterialPaintStack,
    MATERIAL_OT_paint_stack_merge,
    MATERIAL_OT_paint_stack_pack,
    MATERIAL_OT_paint_stack_setup,
    MATERIAL_OT_paint_all_slots,
    MATERIAL_OT_paint_stack_select,
    targets.MATERIAL_OT_paint_channel_select,
    MATERIAL_MT_paint_layer_add,
    MATERIAL_OT_paint_layer_add,
    MATERIAL_OT_paint_layer_mask,
    MATERIAL_OT_paint_layer_mask_clear,
    MATERIAL_OT_paint_layer_edit,
    MATERIAL_OT_paint_stack_preset,
)


def register():
    surface_patterns.register()
    bpy.types.Scene.paint_stencil = PointerProperty(type=PaintStencilState)
    bpy.types.Material.paint_stack = PointerProperty(type=MaterialPaintStack)
    bpy.app.handlers.load_post.append(v2.check_loaded)
    material_anchors.register(True)
    material_layers.register(True)


def unregister():
    material_layers.register(False)
    material_anchors.register(False)
    bpy.app.handlers.load_post.remove(v2.check_loaded)
    surface_patterns.unregister()
    del bpy.types.Scene.paint_stencil
    del bpy.types.Material.paint_stack
