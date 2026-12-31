# SPDX-License-Identifier: GPL-2.0-or-later
"""Reference CPU material evaluator. Source extraction runs on the main thread.

Values are scene-linear premultiplied RGB or linear scalars with separate coverage.
No intermediate result is written back to a source image or node.
"""
from dataclasses import dataclass
from itertools import groupby

import numpy as np

from . import paint_stack as paint


TILE_SIZE = 256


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


def _read(image, size, tile):
    source = paint.tile_buffer(image, tile)
    if source.size[:] != (size, size) or source.channels != 4:
        raise ValueError(f"{image.name}: expected a {size} × {size} RGBA image")
    pixels = np.empty((size, size, 4), dtype=np.float32)
    source.pixels.foreach_get(pixels.ravel())
    if not np.isfinite(pixels).all():
        raise ValueError(f"{image.name}: nonfinite image samples")
    return pixels


def _extract(stack, channel, tile, stride):
    layers, images = [], {}
    for layer in stack.layers:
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
            clip=layer.clip, locked=getattr(layer, "lock_" + channel),
            value=tuple(np.atleast_1d(paint.adjusted_value(layer, channel))), invert_mask=layer.invert_mask,
            isolated=layer.group if isolated else "", group_opacity=group.opacity if isolated and group.visible else 0,
            blend=settings.blend, low=tuple(np.atleast_1d(paint.adjusted_value(layer, channel, low=True))),
            amount=getattr(layer, "amount_" + channel), inverse=getattr(layer, "invert_" + channel),
            as_mask=settings.use_pattern_as_mask, response=paint.pattern_response(settings), motif=motif))
        if source.pattern in paint.SURFACE_KINDS and not layers[-1].locked:
            if not source.baked:
                raise ValueError(f"{layer.name}: live surface needs a target object")
            images[uid, "pattern"] = _read(source.baked, stack.resolution, tile)[::stride, ::stride, 3:].copy()
        if layer.baked_mask:
            images[uid, "local"] = _read(layer.baked_mask, stack.resolution, tile)[::stride, ::stride, 3:].copy()
        if not layer.fill:
            if not layer.coverage:
                raise ValueError(f"{layer.name}: missing paint coverage")
            images[uid, "coverage"] = _read(layer.coverage, stack.resolution, tile)[::stride, ::stride, 3:].copy()
        if layer.mask and layer.use_mask:
            images[uid, "mask"] = _read(layer.mask, stack.resolution, tile)[::stride, ::stride, 3:].copy()
        if channel == 'color' and layer.pigment:
            images[uid, "pigment"] = _read(layer.pigment, stack.resolution, tile)[::stride, ::stride, :3].copy()
    return tuple(layers), images


def _compose(layers, images, shape, base, *, inner=False):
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
        if layer.clip and previous is not None:
            weight *= previous
        np.clip(weight, 0, 1, out=weight)
        previous = weight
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


def evaluate(stack, channel, *, obj=None, tile=1001, base=None, mip=0, rect=None):
    """Composite a half-open (x0,y0,x1,y1) rectangle of one UDIM in mip pixels.

    Base may be a constant or full mip-sized image. Mips follow the v1 preview's
    decimation rule, sampling full-resolution texel centers including odd edges.
    """
    if channel not in paint.CHANNELS:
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
    layers, images = _extract(stack, channel, tile, stride)
    n = 3 if channel == 'color' else 1
    values = np.empty((y1-y0, x1-x0, n), dtype=np.float32)
    alpha = np.empty((y1-y0, x1-x0, 1), dtype=np.float32)
    if base is not None:
        base = np.broadcast_to(np.asarray(base, np.float32), (size, size, n))
    for region, src, dest in _regions(rect, size):
        samples = {key: pixels[region] for key, pixels in images.items()}
        for layer in layers:
            if layer.motif and not layer.locked:
                samples[layer.uid, "pattern"] = paint.pattern_pixels(layer.motif, region, stack.resolution, stride, tile)
        shape = (*(axis.stop - axis.start for axis in region), n)
        backdrop = None if base is None else base[region]
        color, coverage = _compose(layers, samples, shape, backdrop)
        values[dest], alpha[dest] = color[src], coverage[src]
    return values, alpha
