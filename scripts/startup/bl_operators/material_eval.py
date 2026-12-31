# SPDX-License-Identifier: GPL-2.0-or-later
"""Reference CPU material evaluator. Source extraction runs on the main thread.

Values are scene-linear premultiplied RGB or linear scalars with separate coverage.
No intermediate result is written back to a source image or node.
"""
from dataclasses import dataclass
from itertools import groupby

import numpy as np

from . import paint_stack as paint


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


def _read(image, size, tile):
    source = paint.tile_buffer(image, tile)
    if source.size[:] != (size, size) or source.channels != 4:
        raise ValueError(f"{image.name}: expected a {size} × {size} RGBA image")
    pixels = np.empty((size, size, 4), dtype=np.float32)
    source.pixels.foreach_get(pixels.ravel())
    if not np.isfinite(pixels).all():
        raise ValueError(f"{image.name}: nonfinite image samples")
    return pixels


def _extract(stack, channel, tile):
    layers, images = [], {}
    for layer in stack.layers:
        uid = layer.uid
        settings = getattr(layer, channel + "_settings")
        owner = paint.pattern_owner(layer, channel)
        source = getattr(layer, owner + "_settings")
        group = stack.groups.get(layer.group) if layer.group else None
        isolated = group and group.isolate
        layers.append(_Layer(
            uid=uid, opacity=(layer.opacity if layer.visible else 0) if isolated else paint.effective_opacity(layer),
            clip=layer.clip, locked=getattr(layer, "lock_" + channel),
            value=tuple(np.atleast_1d(paint.adjusted_value(layer, channel))), invert_mask=layer.invert_mask,
            isolated=layer.group if isolated else "", group_opacity=group.opacity if isolated and group.visible else 0,
            blend=settings.blend, low=tuple(np.atleast_1d(paint.adjusted_value(layer, channel, low=True))),
            amount=getattr(layer, "amount_" + channel), inverse=getattr(layer, "invert_" + channel),
            as_mask=settings.use_pattern_as_mask, response=paint.pattern_response(settings)))
        if source.pattern != 'NONE' and not layers[-1].locked:
            if source.pattern in paint.SURFACE_KINDS:
                if not source.baked:
                    raise ValueError(f"{layer.name}: live surface needs a target object")
                images[uid, "pattern"] = _read(source.baked, stack.resolution, tile)[..., 3:].copy()
            else:
                full = stack.resolution
                region = np.s_[0:full, 0:full]
                signal = paint.pattern_pixels(source, region, full, 1, tile)
                images[uid, "pattern"] = np.broadcast_to(signal, (full, full, 1))
        if layer.baked_mask:
            images[uid, "local"] = _read(layer.baked_mask, stack.resolution, tile)[..., 3:].copy()
        if not layer.fill:
            if not layer.coverage:
                raise ValueError(f"{layer.name}: missing paint coverage")
            images[uid, "coverage"] = _read(layer.coverage, stack.resolution, tile)[..., 3:].copy()
        if layer.mask and layer.use_mask:
            images[uid, "mask"] = _read(layer.mask, stack.resolution, tile)[..., 3:].copy()
        if channel == 'color' and layer.pigment:
            images[uid, "pigment"] = _read(layer.pigment, stack.resolution, tile)[..., :3].copy()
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


def evaluate(stack, channel, *, obj=None, tile=1001, base=None):
    """Composite one channel, with optional opaque base under the paint."""
    if channel not in paint.CHANNELS:
        raise ValueError(f"Unknown paint channel {channel}")
    size = stack.resolution
    layers, images = _extract(stack, channel, tile)
    return _compose(layers, images, (size, size, 3 if channel == 'color' else 1), base)
