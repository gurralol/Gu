# SPDX-License-Identifier: GPL-2.0-or-later
"""Reference CPU material evaluator. Source extraction runs on the main thread.

Values are scene-linear premultiplied RGB or linear scalars with separate coverage.
No intermediate result is written back to a source image or node.
"""
from dataclasses import dataclass, replace
from hashlib import blake2b
from itertools import groupby

import numpy as np

from . import material_cache, material_eval_masks, paint_stack as paint
from .material_stack_v2 import CHANNELS


TILE_SIZE = 256


class Plane:
    """Scalar image snapshot. Skip blank blocks and store solid blocks as a single number."""

    def __init__(self, data, *, tile_size=TILE_SIZE, dtype=np.float32):
        self.shape = data.shape
        self.tile_size = tile_size
        self.blocks = {}
        self.nbytes = 0
        for y in range(0, data.shape[0], tile_size):
            for x in range(0, data.shape[1], tile_size):
                block = data[y:y+tile_size, x:x+tile_size]
                low, high = block.min(), block.max()
                if low == high:
                    if low == 0:
                        continue
                    saved = dtype(low)
                else:
                    saved = block.astype(dtype, copy=True)
                self.blocks[y, x] = saved
                self.nbytes += saved.nbytes

    def __getitem__(self, region):
        y, x = region
        if y.stop-y.start > self.tile_size or x.stop-x.start > self.tile_size:
            return self.dense()[region]
        # Processing blocks are aligned to the same grid as the sparse planes.
        data = np.asarray(self.blocks.get((y.start, x.start), 0), dtype=np.float32)
        return np.broadcast_to(data, (y.stop-y.start, x.stop-x.start, 1))

    def dense(self):
        out = np.zeros(self.shape, np.float32)
        for (y, x), block in self.blocks.items():
            out[y:y+self.tile_size, x:x+self.tile_size] = block
        return out


@dataclass(frozen=True)
class _Motif:
    pattern: str
    scale: float


@dataclass(frozen=True)
class _Layer:
    uid: str
    opacity: float
    clip: bool
    locked: bool
    value: tuple
    invert_mask: bool
    isolated: str
    group_opacity: float
    blend: str
    low: tuple
    amount: float
    inverse: bool
    as_mask: bool
    response: tuple
    motif: _Motif | None
    pattern_owner: str


def _geometry_key(stack, obj):
    """Object-space inputs may change independently of images or material settings."""
    from .paint_maps import fingerprint
    slots = {i for i, slot in enumerate(obj.material_slots) if slot.material == stack.id_data}
    matrix = tuple(float(c) for row in obj.matrix_world for c in row)
    uv = obj.data.uv_layers.active
    return (obj.session_uid, matrix, uv.name if uv else "", fingerprint(obj.data, slots, stack.resolution))


class Cache:
    """Caller-owned final tiles. No Blender pointers, so edits and undo use the same path.

    A digest covers only the requested channel's local inputs. Encoded links and
    settings are immutable. Re-read image data because is_dirty cannot distinguish
    two successive strokes in an unsaved file.
    """
    def __init__(self, *, cpu_bytes=None, gpu_bytes=None, disk_bytes=None, directory=None):
        self.disk = material_cache.Spill(directory)
        self.cpu = material_cache.Budget(evict=self.disk.store)
        self.gpu = material_cache.Budget()
        self._limits = (cpu_bytes, gpu_bytes, disk_bytes)
        self.dirty = set()
        self.stats = None
        self.last_fallback = ""

    @property
    def _tiles(self):
        return self.cpu.items

    def clear(self):
        self.cpu.clear()
        self.gpu.clear()
        self.disk.clear()
        self.dirty.clear()

    def _begin(self, stack):
        self.dirty.clear()
        limits = (stack.cache_mib, getattr(stack, 'cache_gpu_mib', 128), getattr(stack, 'cache_disk_mib', 0))
        for store, override, mib in zip((self.cpu, self.gpu, self.disk), self._limits, limits):
            store.resize(mib * material_cache.MIB if override is None else override)

    def _update(self, address, rect, stamp, layers, samples, shape, base, compose):
        hasher = blake2b(digest_size=24)
        hasher.update(repr((material_cache.VERSION, stamp, layers, tuple(samples), shape, base is not None)).encode())
        for data in samples.values():
            hasher.update(repr((data.dtype.str, data.shape)).encode())
            hasher.update(np.ascontiguousarray(data))
        if base is not None:
            hasher.update(np.ascontiguousarray(base))
        key = hasher.digest()
        previous = self.cpu.get(address, stamp=key)
        if previous is not None:
            return previous[1:]
        recovered = self.disk.restore(address, key, shape)
        if recovered is None:
            values, alpha = compose()
            self.dirty.add(rect)
        else:
            _, values, alpha = recovered
        payload = sum(a.itemsize*a.shape[2] if a.strides[:2] == (0, 0) else a.nbytes for a in (values, alpha))
        entry = key, values, alpha
        if self.cpu.put(address, entry, payload):
            self.disk.discard(address)
        elif recovered is None:
            self.disk.store(address, entry)
        return values, alpha


preview_cache = Cache()


def _read(image, size, tile):
    source = paint.tile_buffer(image, tile)
    if source.size[:] != (size, size) or source.channels != 4:
        raise ValueError(f"{image.name}: expected a {size} × {size} RGBA image")
    pixels = np.empty((size, size, 4), dtype=np.float32)
    source.pixels.foreach_get(pixels.ravel())
    if not np.isfinite(pixels).all():
        raise ValueError(f"{image.name}: nonfinite image samples")
    return pixels


class _Inputs:
    """One synchronous evaluation. Share map, anchor and image reads across channels."""
    def __init__(self, stack, obj, tile, *, quality="FINAL", cache=None, backend='CPU'):
        self.quality = quality
        if quality not in {"PREVIEW", "FINAL"}:
            raise ValueError("Choose preview or final quality")
        self.cache = preview_cache if quality == "PREVIEW" and cache is None else cache
        if self.cache is not None:
            self.cache._begin(stack)
        if backend not in {'CPU', 'GPU', 'AUTO'}:
            raise ValueError("Unknown material evaluation backend")
        self.gpu = None
        if backend != 'CPU':
            from . import material_gpu
            self.gpu = material_gpu.engine(stack, self.cache, automatic=backend == 'AUTO')
            if self.gpu and self.cache:
                self.cache.stats = self.gpu.stats
                self.cache.last_fallback = ""
        self.stack = stack
        self.obj = obj or stack.source_object
        self.tile = tile
        self.size = stack.resolution
        self.layers = list(stack.layers)
        self.index = {layer.uid: i for i, layer in enumerate(self.layers)}
        self.images = {}
        self.planes = {}
        self.masks = {}
        self.references = {}
        self.surfaces = {}
        self.mask_stride = 1
        self.pad_creases = False
        self.crease_coverage = None

    def surface(self, layer, role, settings):
        """Use the shader's own generator in the existing isolated CPU bake scene.

        Preserve editable graph inputs and paint targets. Linked channels share one
        temporary evaluation. A live layer also needs the local control attribute.
        """
        from . import surface_patterns
        import bpy

        key = layer.uid, role
        if key in self.surfaces:
            return self.surfaces[key]
        if not self.obj or self.obj.type != 'MESH' or not self.obj.data.uv_layers.active:
            raise ValueError(f"{layer.name}: select an unwrapped mesh for this live pattern")
        if settings.mapping == 'UV' and settings.uv_map and settings.uv_map not in self.obj.data.uv_layers:
            raise ValueError(f"{layer.name}: restore UV map {settings.uv_map}")
        if surface_patterns.SurfacePattern.missing(settings):
            raise ValueError(f"{layer.name}: relink the surface image")
        tree = self.stack.id_data.node_tree
        group = next((node.node_tree for node in tree.nodes if node.type == 'GROUP'
                      and node.get("paint_uid") == layer.uid and node.get("paint_role") == role), None)
        if not group:
            raise ValueError(f"{layer.name}: restore the live pattern group")
        image = paint.new_canvas(self.stack, "Material Evaluation", floating=True)
        try:
            surface_patterns.bake_signals(bpy.context, self.obj, layer, group, image)
            pixels = _read(image, self.size, self.tile)
            signal = np.clip(pixels[..., 0:1], 0, 1)
            local = np.clip(pixels[..., 1:2], 0, 1) if role == "pattern" else None
            self.surfaces[key] = signal, local
            return signal, local
        finally:
            bpy.data.images.remove(image)

    def image(self, image, *, pigment=False):
        key = image.session_uid, pigment
        if key not in self.images:
            data = _read(image, self.size, self.tile)
            self.images[key] = (data[..., :3] if pigment else data[..., 3:]).copy()
        return self.images[key]

    def plane(self, image, stride):
        key = image.session_uid, stride
        if key not in self.planes:
            pixels = _read(image, self.size, self.tile)
            self.planes[key] = Plane(pixels[::stride, ::stride, 3:], tile_size=TILE_SIZE)
        return self.planes[key]

    def signal(self, layer, effect):
        """One enabled mesh-map, frozen image or layer reference."""
        if effect.version != 1:
            raise ValueError(f"{effect.name}: unsupported effect version")
        validity = None
        if effect.frozen:
            signal = self.image(effect.frozen)[..., 0]
        elif effect.anchor_uid:
            index = self.index.get(effect.anchor_uid)
            if index is None or index >= self.index[layer.uid]:
                raise ValueError(f"{layer.name}: reference must target a layer below")
            signal = self.reference(self.layers[index], effect.anchor_channel)
        elif effect.map_role in {'CURVATURE', 'CAVITY', 'AO'}:
            from .material_bake import map_key
            entry = self.stack.maps.get(map_key(effect.map_role, self.tile))
            if not entry or not entry.image or entry.stale:
                raise ValueError(f"Bake a current {effect.map_role} map for {layer.name}")
            data = _read(entry.image, self.size, 1001)[::self.mask_stride, ::self.mask_stride]
            signal, validity = data[..., 0], data[..., 3]
        else:
            raise ValueError(f"{effect.name}: choose a map or reference")
        return material_eval_masks.mask(effect, signal, self.tile, validity, gpu=self.gpu)

    def effects(self, layer):
        if layer.uid in self.masks:
            return self.masks[layer.uid]
        if any(getattr(e, 'kind', 'SOURCE') != 'SOURCE' or e.get('mix') is not None or e.get('operation') is not None
               for e in layer.effects):
            from .material_effects import masks
            result = masks(self, layer)
            self.masks[layer.uid] = result
            return result
        result = None
        for effect in layer.effects:
            if not effect.enabled:
                continue
            mask = self.signal(layer, effect)
            if result is None:
                result = mask
            else:
                result *= mask
        self.masks[layer.uid] = result
        return result

    def reference(self, layer, channel):
        key = layer.uid, channel
        if key in self.references:
            return self.references[key]
        if channel != "coverage" and channel not in CHANNELS:
            raise ValueError(f"Unknown reference channel {channel}")
        index = self.index[layer.uid]
        previous = None
        if index and layer.clip:
            previous = self.reference(self.layers[index - 1], "coverage")[..., None]
        role = 'height' if channel == 'coverage' else channel
        layers, samples = _extract(self, role, 1, [layer], coverage_only=channel == 'coverage')
        region = np.s_[0:self.size, 0:self.size]
        samples = {key: pixels[region] for key, pixels in samples.items()}
        _sample_motifs(layers, samples, region, self.size, 1, self.tile)
        value = np.zeros((self.size, self.size, CHANNELS[role].components), np.float32)
        coverage = _blend(layers, samples, value, np.zeros_like(value[..., :1]), previous)
        if channel == 'coverage':
            result = coverage[..., 0]
        elif channel == 'color':
            result = value @ np.array((.2126, .7152, .0722), np.float32)
        else:
            result = value[..., 0]
        if layers[0].isolated:
            result = result * layers[0].group_opacity
        self.references[key] = result
        return result


def _extract(inputs, channel, stride, selection=None, *, coverage_only=False):
    stack = inputs.stack
    layers, images = [], {}
    for layer in inputs.layers if selection is None else selection:
        uid = layer.uid
        settings = getattr(layer, channel + "_settings")
        owner = paint.pattern_owner(layer, channel)
        source = getattr(layer, owner + "_settings")
        group = stack.groups.get(layer.group) if layer.group else None
        isolated = group and group.isolate
        motif = None
        if source.pattern != 'NONE' and source.pattern not in paint.SURFACE_KINDS:
            motif = _Motif(source.pattern, source.scale)
        layers.append(_Layer(
            uid=uid, opacity=(layer.opacity if layer.visible else 0) if isolated else paint.effective_opacity(layer),
            clip=layer.clip, locked=coverage_only or getattr(layer, "lock_" + channel),
            value=tuple(np.atleast_1d(paint.adjusted_value(layer, channel))), invert_mask=layer.invert_mask,
            isolated=layer.group if isolated else "", group_opacity=group.opacity if isolated and group.visible else 0,
            blend=settings.blend, low=tuple(np.atleast_1d(paint.adjusted_value(layer, channel, low=True))),
            amount=getattr(layer, "amount_" + channel), inverse=getattr(layer, "invert_" + channel),
            as_mask=settings.use_pattern_as_mask, response=paint.pattern_response(settings), motif=motif,
            pattern_owner=owner))
        mask = inputs.effects(layer)
        if mask is not None:
            images[uid, "effects"] = mask[::stride, ::stride, None]
        if source.pattern in paint.SURFACE_KINDS and not layers[-1].locked:
            if source.baked:
                signal = inputs.image(source.baked)
            else:
                signal, _ = inputs.surface(layer, "uv_" + owner + "_surface", source)
            images[uid, "pattern"] = signal[::stride, ::stride]
        if layer.pattern.kind != 'NONE':
            signal, local = inputs.surface(layer, "pattern", layer.pattern)
            images[uid, "coverage"] = signal[::stride, ::stride]
            images[uid, "local"] = local[::stride, ::stride]
        else:
            if layer.baked_mask:
                images[uid, "local"] = inputs.plane(layer.baked_mask, stride)
            if not layer.fill:
                if not layer.coverage:
                    raise ValueError(f"{layer.name}: missing paint coverage")
                independent = None if coverage_only else paint.targets.canvas(layer, channel)
                if independent:
                    samples = _read(independent, inputs.size, inputs.tile)[::stride, ::stride]
                    value = samples[..., :1].copy()
                    images[uid, "pigment"] = 2*value-1 if channel == 'height' else value
                    images[uid, "coverage"] = Plane(samples[..., 3:])
                elif layer.paint_rgb and channel == 'color' and not coverage_only:
                    samples = _read(layer.coverage, inputs.size, inputs.tile)[::stride, ::stride]
                    images[uid, "pigment"] = paint.painted_rgb(samples)
                    images[uid, "coverage"] = Plane(samples[..., 3:])
                else:
                    images[uid, "coverage"] = inputs.plane(layer.coverage, stride)
        if layer.mask and layer.use_mask:
            images[uid, "mask"] = inputs.plane(layer.mask, stride)
        if channel == 'color' and layer.pigment:
            images[uid, "pigment"] = inputs.image(layer.pigment, pigment=True)[::stride, ::stride]
        if (getattr(layer, 'raster', False) or getattr(layer, 'use_mapping', False) or
                any(getattr(e, 'target', 'MASK') == 'LAYER' for e in layer.effects)):
            from .material_effects import channels
            for key, data in images.items():
                if key[0] == uid and isinstance(data, Plane):
                    images[key] = data.dense()
            if layer.raster and coverage_only:
                from . import material_flatten
                material_flatten.channels(inputs, layer, 'signal', images, stride)
            elif channels(inputs, layer, channel, images, stride):
                layers[-1] = replace(layers[-1], motif=None)
    return tuple(layers), images


def _compose(layers, images, shape, base, *, inner=False):
    if (not inner and shape[:2] != (1, 1) and (base is None or base.strides[:2] == (0, 0))
            and all(a.strides[:2] == (0, 0) for a in images.values())):
        # Constant fills and unpainted regions only require a single texel's work.
        constants = {key: a[:1, :1] for key, a in images.items()}
        one = None if base is None else base[:1, :1]
        pixel, alpha = _compose(layers, constants, (1, 1, shape[2]), one)
        return np.broadcast_to(pixel, shape), np.broadcast_to(alpha, (*shape[:2], 1))
    values = np.zeros(shape, np.float32)
    alpha = np.zeros((*shape[:2], 1), np.float32)
    if base is not None:
        values[:] = base
        alpha.fill(1)
    previous = None
    for group, members in groupby(layers, lambda layer: layer.isolated if not inner else ""):
        if group:
            run = list(members)
            child, coverage = _compose(run, images, shape, None, inner=True)
            opacity = run[0].group_opacity
            previous = coverage * opacity
            values *= 1 - previous
            values += child * opacity
            alpha += (1 - alpha) * previous
            continue
        previous = _blend(members, images, values, alpha, previous)
    return values, alpha


def _blend(layers, images, values, alpha, previous):
    for layer in layers:
        weight = np.full_like(alpha, layer.opacity)
        source = images.get((layer.uid, "coverage"))
        local = images.get((layer.uid, "local"))
        if local is not None:
            weight *= local
        elif source is not None:
            weight *= source
        mask = images.get((layer.uid, "mask"))
        if mask is not None:
            weight *= 1 - mask if layer.invert_mask else mask
        effects = images.get((layer.uid, "effects"))
        if effects is not None:
            weight *= effects
        if layer.clip and previous is not None:
            weight *= previous
        np.clip(weight, 0, 1, out=weight)
        previous = weight
        if (layer.uid, 'raster_alpha') in images:
            previous = weight * images[layer.uid, 'raster_signal']
            weight *= images[layer.uid, 'raster_alpha']
        if local is not None:
            signal = source if source is not None else 1
            previous = weight * signal
            weight *= (1 - signal if layer.inverse else signal) * layer.amount
        if layer.locked:
            continue
        value = images.get((layer.uid, "pigment"))
        if value is None:
            value = np.asarray(layer.value, dtype=np.float32)
        signal = images.get((layer.uid, "pattern"))
        if signal is not None:
            scale, offset = layer.response
            factor = offset + scale * signal
            if layer.as_mask:
                weight = weight * factor
            else:
                low = np.asarray(layer.low, dtype=np.float32)
                value = low + factor * (value - low)
        if layer.blend != 'MIX':
            value = paint.blend_value(layer.blend, values, alpha, value)
        values *= 1 - weight
        values += value * weight
        alpha += (1 - alpha) * weight
    return previous


def _regions(rect, size):
    """Yield aligned processing blocks plus the overlap in block and result coordinates."""
    x0, y0, x1, y1 = rect
    for y in range(y0 // TILE_SIZE * TILE_SIZE, y1, TILE_SIZE):
        for x in range(x0 // TILE_SIZE * TILE_SIZE, x1, TILE_SIZE):
            end_x, end_y = min(size, x + TILE_SIZE), min(size, y + TILE_SIZE)
            left, bottom = max(x0, x), max(y0, y)
            right, top = min(x1, end_x), min(y1, end_y)
            yield (np.s_[y:end_y, x:end_x],
                   np.s_[bottom-y:top-y, left-x:right-x],
                   np.s_[bottom-y0:top-y0, left-x0:right-x0])


def _sample_motifs(layers, samples, region, full, stride, tile, *, procedural=False):
    for layer in layers:
        if layer.motif and not layer.locked:
            if procedural and layer.motif.pattern in {'STRIPES', 'WEAVE'}:
                continue
            samples[layer.uid, "pattern"] = paint.pattern_pixels(layer.motif, region, full, stride, tile)


def _attempt(inputs, compute):
    """Retry the complete request including earlier channels so no mixed generation is published."""
    if not inputs.gpu:
        return compute(inputs)
    from .material_gpu import Unavailable
    try:
        return compute(inputs)
    except Unavailable as error:
        cache = inputs.cache
        if cache is not None:
            cache.clear()
            cache.last_fallback = str(error)
        retry = _Inputs(inputs.stack, inputs.obj, inputs.tile, quality=inputs.quality, cache=cache)
        retry.mask_stride = inputs.mask_stride
        return compute(retry)


def effective_mask(stack, layer, *, obj=None, tile=1001, mip=0, backend='CPU', pad_creases=False,
                   live_shader=False, coverage=None):
    """Return only the product of live effects, excluding layer coverage and the painted mask."""
    inputs = _Inputs(stack, obj, tile, backend=backend)
    inputs.pad_creases = pad_creases or coverage is not None
    inputs.live_shader_layer = layer.uid if live_shader else None
    if mip:
        from .material_runtime import preview_mip
        if not 0 <= mip <= preview_mip(stack, layer):
            raise ValueError("This effect requires full resolution")
        inputs.mask_stride = 1 << mip
    result = _attempt(inputs, lambda state: state.effects(layer))
    if result is not None and inputs.crease_coverage is not None:
        # Pad the shader texture only. Sampling across an empty UV gutter can
        # otherwise cut a hairline through the center of the generated band.
        from .material_bake_tiles import extend_islands
        if coverage is not None:
            coverage.append(inputs.crease_coverage)
        if pad_creases:
            extend_islands(result, inputs.crease_coverage)
    size = (stack.resolution + inputs.mask_stride - 1) // inputs.mask_stride
    return result if result is not None else np.ones((size, size), np.float32)


def reference_values(stack, source_layer, channel, *, obj=None, tile=1001):
    """Return coverage or an isolated premultiplied channel, using luminance for color."""
    return _Inputs(stack, obj, tile).reference(source_layer, channel)


def evaluate_all(stack, *, obj=None, tile=1001, mip=0, rect=None, bases=None, cache=None,
                 quality="FINAL", backend='CPU'):
    """Compute all material channels in one pass over source data."""
    inputs = _Inputs(stack, obj, tile, quality=quality, cache=cache, backend=backend)
    bases = bases or {}
    return _attempt(inputs, lambda state: {
        role: _evaluate(state, role, bases.get(role), mip, rect) for role in CHANNELS})


def evaluate(stack, channel, *, obj=None, tile=1001, base=None, mip=0, rect=None, cache=None,
             quality="FINAL", backend='CPU'):
    """Composite a half-open (x0,y0,x1,y1) rectangle of one UDIM in mip pixels.

    Base may be a constant or full mip-sized image. Mips follow the v1 preview's
    decimation rule, sampling full-resolution texel centers including odd edges.
    """
    inputs = _Inputs(stack, obj, tile, quality=quality, cache=cache, backend=backend)
    return _attempt(inputs, lambda state: _evaluate(state, channel, base, mip, rect))


def _evaluate(inputs, channel, base, mip, rect):
    stack, tile = inputs.stack, inputs.tile
    if channel not in CHANNELS:
        raise ValueError(f"Unknown paint channel {channel}")
    if not isinstance(mip, int) or not 0 <= mip <= (stack.resolution - 1).bit_length():
        raise ValueError(f"Invalid mip {mip}")
    if tile not in paint.tile_numbers(stack):
        raise ValueError(f"Unbound UDIM {tile}")
    stride = 1 << mip
    size = (stack.resolution + stride - 1) // stride
    if rect is None:
        rect = (0, 0, size, size)
    x0, y0, x1, y1 = rect
    if not (0 <= x0 < x1 <= size and 0 <= y0 < y1 <= size):
        raise ValueError(f"Rectangle {rect} outside {size} × {size} image")
    inputs.orm = (channel in {'roughness', 'metallic'} and np.isscalar(base) and
                  base == (.5 if channel == 'roughness' else 0.))
    layers, images = _extract(inputs, channel, stride)
    n = CHANNELS[channel].components
    values = np.empty((y1-y0, x1-x0, n), dtype=np.float32)
    alpha = np.empty((y1-y0, x1-x0, 1), dtype=np.float32)
    if base is not None:
        base = np.broadcast_to(np.asarray(base, np.float32), (size, size, n))
    cache = inputs.cache
    if cache is not None and not (cache.cpu.limit or cache.disk.limit):
        cache = None
    if cache is not None:
        obj = inputs.obj
        geometry = _geometry_key(stack, obj) if obj else None
        bindings = tuple((entry.name, entry.signature, entry.stale, entry.image.session_uid if entry.image else 0)
                         for entry in stack.maps)
        stamp = (stack.uid, stack.resolution, stack.uv_map, geometry, bindings,
                 material_cache.color_config(), inputs.quality, bool(inputs.gpu))
    for region, src, dest in _regions(rect, size):
        samples = {key: pixels[region] for key, pixels in images.items()}
        shape = (*(axis.stop - axis.start for axis in region), n)
        backdrop = None if base is None else base[region]
        y, x = region
        gpu = inputs.gpu if inputs.gpu and inputs.gpu.eligible(layers, samples, shape) else None
        uv = (x.start, y.start, stride, stack.resolution) if gpu and tile == 1001 else None
        _sample_motifs(layers, samples, region, stack.resolution, stride, tile, procedural=uv is not None)

        def compose():
            if gpu:
                return gpu.compose(layers, samples, shape, backdrop, uv)
            return _compose(layers, samples, shape, backdrop)

        if cache is None:
            color, coverage = compose()
        else:
            block = (x.start, y.start, x.stop, y.stop)
            address = (stack.id_data.session_uid, channel, tile, mip, block)
            color, coverage = cache._update(address, block, stamp, layers, samples, shape, backdrop, compose)
        values[dest], alpha[dest] = color[src], coverage[src]
    return values, alpha
