# SPDX-License-Identifier: GPL-2.0-or-later
"""Material Paint mask primitives. Inputs are bottom-up linear scalar fields."""
import numpy as np


def _outer_band(signal, radius):
    """Dilation minus the source. Never wrap across the opposite texture edge."""
    maximum = signal
    for axis in (0, 1):
        widths = [(0, 0), (0, 0)]
        widths[axis] = (radius, radius)
        field = np.moveaxis(np.pad(maximum, widths, mode='edge'), axis, 0)
        # Double the sliding maximum window on each pass and overlap the last two.
        window = 1
        while window < radius*2 + 1:
            step = min(window, radius*2 + 1 - window)
            field = np.maximum(field[:-step], field[step:])
            window += step
        maximum = np.moveaxis(field, 0, axis)
    return maximum - signal


def _smooth(t):
    return t*t*(3 - 2*t)


def _breakup(size, tile, scale, seed):
    """Two bands of seeded value noise, continuous at adjacent UDIM boundaries."""
    grid = np.random.default_rng(seed).random((256, 256), dtype=np.float32) - .5
    output = np.empty((size, size), np.float32)

    def coordinates(offset, frequency):
        p = ((np.arange(size, dtype=np.float64) + .5)/size + offset) * frequency
        start = np.floor(p)
        cell = (start % 256).astype(np.int32)
        return cell, (cell + 1) % 256, _smooth((p - start).astype(np.float32))

    for frequency, amount in ((scale, .65), (scale * 4.7, .35)):
        x0, x1, fx = coordinates((tile - 1001) % 10, frequency)
        y0, y1, fy = coordinates((tile - 1001) // 10, frequency)
        for start in range(0, size, 64):
            rows = slice(start, start + 64)
            a, b = y0[rows, None], y1[rows, None]
            bottom = grid[a, x0] * (1 - fx) + grid[a, x1] * fx
            top = grid[b, x0] * (1 - fx) + grid[b, x1] * fx
            value = (bottom + (top - bottom) * fy[rows, None]) * amount
            if frequency == scale:
                output[rows] = value
            else:
                output[rows] += value
    return output


def mask(effect, source, tile, validity=None, *, gpu=None):
    """Apply levels and inversion to a copy. Zero strength hides this layer's contribution."""
    if effect.edge_width:
        from .material_filters import Op, apply
        width = effect.edge_width
        source = apply(source, [Op(lambda data: _outer_band(data, width), radius=width)])
    if effect.noise:
        source = source + effect.noise * _breakup(len(source), tile, effect.scale, effect.seed)
    if gpu is not None:
        return gpu.levels(source, effect, validity)
    if effect.width:
        value = _smooth(np.clip((source - effect.threshold) / effect.width + .5, 0, 1))
    else:
        value = (source >= effect.threshold).astype(np.float32)
    if effect.invert:
        value = 1 - value
    if validity is not None:
        value *= validity
    value *= effect.strength
    return value
