# SPDX-License-Identifier: GPL-2.0-or-later
"""Slow NumPy version of the stylization filters, to compare the native ones with."""


def luminance(rgb):
    return rgb[:, :, 0]*.2126 + rgb[:, :, 1]*.7152 + rgb[:, :, 2]*.0722


def simplify(rgb, alpha, levels):
    """Bilateral neighborhood followed by luminance bands in perceptual space."""
    import numpy as np
    total = rgb.copy()
    weight = np.ones_like(alpha)
    for dy, dx in ((0, 1), (1, 0), (1, 1), (1, -1)):
        for sign in (-1, 1):
            sy, sx = sign*dy, sign*dx
            shifted = np.roll(rgb, (sy, sx), axis=(0, 1))
            w = np.roll(alpha, (sy, sx), axis=(0, 1))
            if sy:
                w[0 if sy > 0 else -1] = 0
            if sx:
                w[:, 0 if sx > 0 else -1] = 0
            w *= np.exp(-14*np.sum((shifted-rgb)**2, axis=2, keepdims=True))
            total += shifted*w
            weight += w
    color = total/weight
    light = luminance(color)
    steps = levels - 1
    bands = (np.round(np.sqrt(light)*steps)/steps)**2
    return color*(bands/np.maximum(light, 1e-6))[:, :, None]


def box_blur(values, radius=2):
    import numpy as np
    for axis in (0, 1):
        widths = [(0, 0)]*values.ndim
        widths[axis] = (radius+1, radius)
        summed = np.cumsum(np.pad(values, widths, mode="edge"), axis=axis, dtype=np.float64)
        length = radius*2+1
        values = ((summed[length:]-summed[:-length]) if axis == 0 else
                  (summed[:, length:]-summed[:, :-length]))
        values = (values/length).astype(np.float32)
    return values


def orientation(rgb, alpha, fallback):
    """Undirected tangent of the local structure tensor, with an angle for flat regions."""
    import numpy as np
    y, x = np.gradient(luminance(rgb)*alpha[:, :, 0])
    xx, yy, xy = box_blur(x*x), box_blur(y*y), box_blur(x*y)
    angle = .5*np.arctan2(2*xy, xx-yy) + np.pi/2
    return np.where(np.hypot(xx-yy, 2*xy) > 1e-6, angle, fallback).astype(np.float32)


def finish(steps):
    while True:
        try:
            next(steps)
        except StopIteration as done:
            return done.value


def brushwork(rgb, alpha, angles, size, seed):
    return finish(stamp_rows(rgb, alpha, angles, size, seed))


def stamp_rows(rgb, alpha, angles, size, seed):
    """Stamp oriented broken ellipses on a jittered lattice in bounded row blocks."""
    import numpy as np
    rng = np.random.default_rng(seed)
    h, w = angles.shape
    rows, cols = (h+size-1)//size, (w+size-1)//size
    gy, gx = np.mgrid[:rows, :cols]
    def centers(grid, bound):
        return np.clip(((grid+rng.uniform(.18, .82, grid.shape))*size).astype(int), 0, bound-1)
    cy, cx = centers(gy, h), centers(gx, w)
    theta = angles[cy, cx]+rng.normal(0, .13, gy.shape).astype(np.float32)
    cos, sin = np.cos(theta), np.sin(theta)
    tint = rng.uniform(.94, 1.06, gy.shape).astype(np.float32)
    pigment = rgb[cy, cx]*tint[:, :, None]
    valid = alpha[cy, cx, 0] > 0
    cx, cy = cx.astype(np.float32), cy.astype(np.float32)
    output = rgb.copy()
    for start in range(0, h, 64):
        yield
        end = min(start+64, h)
        y, x = np.ogrid[start:end, :w]
        iy, ix = y//size, x//size
        y, x = y.astype(np.float32), x.astype(np.float32)
        best = np.zeros((end-start, w), dtype=np.float32)
        block = output[start:end]
        for j in (-1, 0, 1):
            for i in (-1, 0, 1):
                cell = (np.clip(iy+j, 0, rows-1), np.clip(ix+i, 0, cols-1))
                u = (x-cx[cell])/size
                v = (y-cy[cell])/size
                c, s = cos[cell], sin[cell]
                a = u*c + v*s
                b = v*c - u*s
                strength = 1 - .55*a*a - 3.5*b*b + .09*np.cos(44*b+tint[cell]*30)
                keep = (strength > best) & valid[cell]
                np.copyto(best, strength, where=keep)
                np.copyto(block, pigment[cell], where=keep[:, :, None])
        blend = np.clip(best*4, 0, 1)[:, :, None]*(alpha[start:end] > 0)
        block[:] = rgb[start:end] + blend*(block-rgb[start:end])
    return output


def detail_mask(rgb, alpha):
    """Preserve narrow lines, color edges and cutout boundaries."""
    import numpy as np
    diff = np.max(np.abs(rgb - box_blur(rgb, 1)), axis=2, keepdims=True)
    boundary = np.abs(alpha - box_blur(alpha, 1))
    return np.clip(np.maximum(diff, boundary)*8, 0, 1)


def palette_map(rgb, shadow, middle, light):
    import numpy as np
    level = np.sqrt(np.clip(luminance(rgb), 0, 1))[:, :, None]*2
    low, mid, high = (np.array(value, dtype=np.float32) for value in (shadow, middle, light))
    return low + np.minimum(level, 1)*(mid-low) + np.maximum(level-1, 0)*(high-mid)


def relief(rgb, curvature, edge, cavity):
    import numpy as np
    signed = (2*curvature[:, :, :1]-1)*curvature[:, :, 3:]
    dark = np.clip(-signed*3, 0, 1)*cavity
    bright = np.clip(signed*3, 0, 1)*edge
    return rgb*(1-dark) + np.maximum(1-rgb, 0)*bright


def lit_color(rgb, light, tint, amount):
    import numpy as np
    shadow = (1-light[:, :, :1])*light[:, :, 3:]*amount
    return rgb*(1 - shadow*(1-np.asarray(tint, dtype=np.float32)))


def surface(rgb, seed, amount, weave):
    import numpy as np
    y, x = np.ogrid[:rgb.shape[0], :rgb.shape[1]]
    fibers = np.sin(x*1.35+.24*np.sin(y*.18))*np.cos(y*1.46)
    grain = np.random.default_rng(seed).random(rgb.shape[:2], dtype=np.float32) - .5
    scale = 1 + .26*amount*grain + .105*weave*fibers.astype(np.float32)
    return rgb*scale[:, :, None]


def filter_steps(rgb, alpha, settings, stride=1):
    import numpy as np
    # Contrast around linear middle gray.
    result = np.maximum(0, .18 + (rgb - .18)*settings.contrast)
    yield
    if settings.simplify:
        smooth = simplify(result, alpha, settings.levels)
        result += settings.simplify*(smooth-result)

    yield
    if settings.strokes:
        angles = orientation(rgb, alpha, settings.direction)
        marks = yield from stamp_rows(result, alpha, angles, max(2, settings.size//stride), settings.seed)
        result += settings.strokes*(marks-result)
    yield
    if settings.protect:
        result += settings.protect*detail_mask(rgb, alpha)*(rgb-result)
    if settings.palette:
        mapped = palette_map(result, settings.shadow, settings.middle, settings.light)
        result += settings.palette*(mapped-result)
    if settings.finish or settings.weave:
        result = surface(result, settings.seed, settings.finish, settings.weave)
    return result
