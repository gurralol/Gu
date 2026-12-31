# SPDX-License-Identifier: GPL-2.0-or-later
"""Reference CPU material evaluator. Source extraction runs on the main thread.

Values are scene-linear premultiplied RGB or linear scalars with separate coverage.
No intermediate result is written back to a source image or node.
"""
from dataclasses import dataclass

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
        layers.append(_Layer(
            uid, paint.effective_opacity(layer), layer.clip, getattr(layer, "lock_" + channel),
            tuple(np.atleast_1d(paint.adjusted_value(layer, channel))), layer.invert_mask))
        if not layer.fill:
            if not layer.coverage:
                raise ValueError(f"{layer.name}: missing paint coverage")
            images[uid, "coverage"] = _read(layer.coverage, stack.resolution, tile)[..., 3:].copy()
        if layer.mask and layer.use_mask:
            images[uid, "mask"] = _read(layer.mask, stack.resolution, tile)[..., 3:].copy()
        if channel == 'color' and layer.pigment:
            images[uid, "pigment"] = _read(layer.pigment, stack.resolution, tile)[..., :3].copy()
    return tuple(layers), images


def _compose(layers, images, shape, base):
    values = np.zeros(shape, np.float32)
    alpha = np.zeros((*shape[:2], 1), np.float32)
    if base is not None:
        values[:] = base
        alpha.fill(1)
    previous = None
    for layer in layers:
        weight = np.full_like(alpha, layer.opacity)
        source = images.get((layer.uid, "coverage"))
        if source is not None:
            weight *= source
        mask = images.get((layer.uid, "mask"))
        if mask is not None:
            weight *= 1 - mask if layer.invert_mask else mask
        if layer.clip and previous is not None:
            weight *= previous
        np.clip(weight, 0, 1, out=weight)
        previous = weight
        if layer.locked:
            continue
        value = images.get((layer.uid, "pigment"))
        if value is None:
            value = np.asarray(layer.value, dtype=np.float32)
        values *= 1 - weight
        values += value * weight
        alpha += (1 - alpha) * weight
    return values, alpha


def evaluate(stack, channel, *, obj=None, tile=1001, base=None):
    """Composite one channel, with optional opaque base under the paint."""
    if channel not in paint.CHANNELS:
        raise ValueError(f"Unknown paint channel {channel}")
    size = stack.resolution
    layers, images = _extract(stack, channel, tile)
    return _compose(layers, images, (size, size, 3 if channel == 'color' else 1), base)
