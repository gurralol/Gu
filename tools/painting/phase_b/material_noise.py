# SPDX-License-Identifier: GPL-2.0-or-later
"""Seeded periodic fields. Integer lattice addressing makes evaluation order independent."""

import numpy as np

from .material_nodes import operation, param
from .material_sources import reserve, stripes


def channel_pattern(kind, u, v, scale, op):
    """Build the same periodic UV signal for shader nodes and image compositing."""
    from math import tau
    x = op('SINE', op('MULTIPLY', u, scale * tau))
    if kind == 'STRIPES':
        signal = x
    else:
        y = op('SINE', op('MULTIPLY', v, scale * tau))
        if kind == 'DOTS':
            return op('GREATER_THAN', op('ADD', x, y), 1)
        signal = op('MULTIPLY', x, y)
        if kind == 'CHECKER':
            return op('GREATER_THAN', signal, 0)
    return op('ADD', op('MULTIPLY', signal, .5), .5)


SEED = param(0, 0, 16777215, '', "Local variation added to the graph seed")
_SCALE = param(4, 1, 512, '', "Whole lattice periods across the tile")
_BASE = dict(Scale=_SCALE, Seed=SEED)
_OCTAVES = dict(**_BASE, Octaves=param(4, 1, 8), Persistence=param(.5, 0., 1.))
_FIELD = {'Height': 'HEIGHT'}
_ANGLES = np.arange(256)*(np.pi/128)
_SIN, _COS = np.sin(_ANGLES).astype(np.float32), np.cos(_ANGLES).astype(np.float32)


def random_field(x, y, seed, stream=0):
    """Stateless per-cell variation using uint32 arithmetic. Exactly 24 bits map to float32."""
    salt = np.uint32((seed*2654435761 + stream*2246822519) & 0xffffffff)
    a = np.asarray(x, dtype=np.uint32)*np.uint32(73856093)
    b = np.asarray(y, dtype=np.uint32)*np.uint32(19349663)
    bits = a ^ b ^ salt
    bits ^= bits >> 16
    bits *= np.uint32(0x7feb352d)
    bits ^= bits >> 15
    bits *= np.uint32(0x846ca68b)
    bits ^= bits >> 16
    return (bits >> 8).astype(np.float32)*np.float32(1/16777216)


def _axis(a, scale):
    x = a*scale
    i = np.floor(x)
    return i.astype(np.int32), x-i


def _fade(t):
    return t*t*t*(t*(6*t-15)+10)


def gradient(u, v, sx, sy, seed):
    x, tx = _axis(u, sx)
    y, ty = _axis(v, sy)

    def slope(a, b):
        index = (random_field((x+a) % sx, (y+b) % sy, seed, 7)*256).astype(np.int32)
        return _COS[index]*(tx-a) + _SIN[index]*(ty-b)

    fx, fy = _fade(tx), _fade(ty)
    row0 = slope(0, 0)*(1-fx) + slope(1, 0)*fx
    row1 = slope(0, 1)*(1-fx) + slope(1, 1)*fx
    return row0 + (row1-row0)*fy


def _detail(u, v, params, seed):
    value, weight, total = 0., 1., 0.
    for octave in range(params['Octaves']):
        period = int(params['Scale']) << octave
        value = value + weight*gradient(u, v, period, period, seed + octave*101)
        total += weight
        weight *= params['Persistence']
    return value / total


def axes(ctx, rows):
    u = (np.arange(ctx.width, dtype=np.float32)[None, :]+.5)/ctx.width
    v = (np.arange(rows.start, rows.stop, dtype=np.float32)[:, None]+.5)/ctx.height
    return u, v


def _field(ctx, fn):
    reserve(ctx, 4, 240)
    out = np.empty((ctx.height, ctx.width, 1), np.float32)
    for rows in stripes(ctx, 4, 240):
        out[rows, :, 0] = np.clip(fn(*axes(ctx, rows)), 0, 1)
    return {'Height': out}


@operation('NOISE', "Gradient Noise", "Noise", outputs=_FIELD, params=_BASE,
           description="Smooth periodic gradient noise with a whole number of lattice periods")
def noise(ctx, inputs, params):
    n = int(params['Scale'])
    return _field(ctx, lambda u, v: .5 + .7*gradient(u, v, n, n, ctx.seed+params['Seed']))


@operation('FRACTAL', "Fractal Noise", "Noise", outputs=_FIELD, params=_OCTAVES,
           description="Layer seamless octaves. Persistence controls fine detail")
def fractal(ctx, inputs, params):
    return _field(ctx, lambda u, v: .5 + _detail(u, v, params, ctx.seed+params['Seed']))


@operation('DIRECTIONAL', "Directional Noise", "Noise", outputs=_FIELD,
           params=dict(**_BASE, Direction=('HORIZONTAL', 'VERTICAL', 'RISING', 'FALLING'), Stretch=param(6, 1, 32)),
           description="Anisotropic periodic grain along the selected direction")
def directional(ctx, inputs, params):
    def field(u, v):
        mode = params['Direction']
        if mode == 'VERTICAL':
            u, v = v, u
        elif mode != 'HORIZONTAL':
            v = v-u if mode == 'RISING' else v+u
        n = int(params['Scale'])
        return .5 + .8*gradient(u, v, n, n*params['Stretch'], ctx.seed+params['Seed'])
    return _field(ctx, field)


@operation('CLOUDS', "Clouds", "Noise", outputs=_FIELD, params=dict(**_OCTAVES, Distortion=param(.9, 0., 4.)),
           description="Warp a periodic fractal field with broad currents")
def clouds(ctx, inputs, params):
    n, seed = int(params['Scale']), ctx.seed+params['Seed']

    def field(u, v):
        warp = params['Distortion']/n
        x = gradient(u, v, n, n, seed+79)
        y = gradient(u, v, n, n, seed+42)
        return .5 + _detail(u+warp*x, v+warp*y, params, seed)*1.3
    return _field(ctx, field)


@operation('GRUNGE', "Grunge", "Noise", outputs=_FIELD, params=dict(**_OCTAVES, Contrast=param(2., .1, 8.)),
           description="Mix ridged noise with fine directional grain to break up masks")
def grunge(ctx, inputs, params):
    n, seed = int(params['Scale']), ctx.seed+params['Seed']

    def field(u, v):
        ridge = np.abs(_detail(u, v, params, seed))
        grain = gradient(u, v, n*6, n*23, seed+171)
        return .5 + params['Contrast']*(.14-ridge+.23*grain)
    return _field(ctx, field)


@operation('PATTERN', "Paint Pattern", "Noise", outputs=_FIELD,
           params=dict(**_BASE, Pattern=('STRIPES', 'WEAVE', 'DOTS', 'CHECKER')),
           description="Use Material Paint's periodic UV generators. Zero seed preserves the original phase")
def pattern(ctx, inputs, params):
    ops = {'SINE': np.sin, 'MULTIPLY': np.multiply, 'ADD': np.add, 'GREATER_THAN': np.greater}
    seed = ctx.seed+params['Seed']
    dx = (seed*31 % 1009)/1009
    dy = (seed*71 % 1013)/1013
    return _field(ctx, lambda u, v: channel_pattern(params['Pattern'], u+dx, v+dy, params['Scale'],
                                                  lambda op, *args: ops[op](*args)))


def _cells(u, v, n, seed, jitter):
    x, fx = _axis(u, n)
    y, fy = _axis(v, n)
    shape = np.broadcast_shapes(x.shape, y.shape)
    best = np.full(shape, np.inf, np.float32)
    other = best.copy()
    labels = np.zeros(shape, np.uint32)
    # Include the outer ring for the second-closest site near highly jittered cell borders.
    for j in range(-2, 3):
        ty = (y+j) % n
        for i in range(-2, 3):
            tx = (x+i) % n
            dx = fx - (.5+i) - jitter*(random_field(tx, ty, seed, 1)-.5)
            dy = fy - (.5+j) - jitter*(random_field(tx, ty, seed, 2)-.5)
            d = dx*dx + dy*dy
            better = d < best
            labels = np.where(better, (ty*n+tx+1).astype(np.uint32), labels)
            other = np.minimum(other, np.maximum(best, d))
            best = np.minimum(best, d)
    h = np.sqrt(best)
    return np.minimum(h, 1.), .5*(np.sqrt(other)-h), labels


@operation('CELLS', "Cells", "Noise", outputs={'Height': 'HEIGHT', 'Edge': 'SCALAR', 'ID': 'ID'},
           params=dict(**_BASE, Jitter=param(.85, 0., 1.)),
           description="Distance to the nearest point, boundary proximity and a repeatable point ID")
def cells(ctx, inputs, params):
    reserve(ctx, 12, 144)
    size = (ctx.height, ctx.width, 1)
    result = {'Height': np.empty(size, np.float32), 'Edge': np.empty(size, np.float32), 'ID': np.empty(size, np.uint32)}
    for rows in stripes(ctx, 12, 144):
        channels = _cells(*axes(ctx, rows), int(params['Scale']), ctx.seed+params['Seed'], params['Jitter'])
        for output, channel in zip(result.values(), channels):
            output[rows, :, 0] = channel
    return result
