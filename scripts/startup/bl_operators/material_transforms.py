# SPDX-License-Identifier: GPL-2.0-or-later
"""Inverse pixel-center mapping and straight RGBA compositing for Designer."""

import math

import numpy as np

from .material_nodes import operation, param
from .material_sources import COLOR, MASK, SCALAR, finite, reserve, stripes


def sample(data, uv, wrap=True, nearest=False):
    """Sample an arbitrary channel count at normalized coordinates with texel-center alignment."""
    h, w = data.shape[:2]
    xy = np.asarray(uv, dtype=np.float32) * np.array([w, h], dtype=np.float32)
    if not np.isfinite(xy).all():
        raise ValueError("Check texture coordinates")
    if nearest:
        loc = np.floor(xy)
    else:
        xy -= .5
        loc = np.floor(xy)
        u, v = np.moveaxis(xy - loc, -1, 0)
        u, v = u[..., None], v[..., None]

    def addresses(p, limit):
        if wrap:
            low = (p % limit).astype(np.int32)
            return low, (low+1) % limit
        return np.clip(p, 0, limit-1).astype(np.int32), np.clip(p+1, 0, limit-1).astype(np.int32)

    x0, x1 = addresses(loc[..., 0], w)
    y0, y1 = addresses(loc[..., 1], h)
    if nearest:
        return data[y0, x0]
    bottom, top = data[y0, x0], data[y1, x0]
    bottom += (data[y0, x1]-bottom)*u
    top += (data[y1, x1]-top)*u
    return bottom + (top-bottom)*v


_FILTER = ('LINEAR', 'NEAREST')
_COLOR = {'Color': 'COLOR'}


def _mapping(ctx, inputs, params, transform, wrap=None):
    reserve(ctx, 16, 300)
    image = finite(inputs['Color'])
    result = np.empty((ctx.height, ctx.width, 4), dtype=np.float32)
    u = (np.arange(ctx.width, dtype=np.float32)[None, :]+.5)/ctx.width
    for rows in stripes(ctx, 16, 300):
        v = (np.arange(rows.start, rows.stop, dtype=np.float32)[:, None]+.5)/ctx.height
        x, y = transform(u, v)
        coords = np.stack(np.broadcast_arrays(x, y), axis=-1)
        result[rows] = sample(image, coords, ctx.wrap if wrap is None else wrap, params['Filter'] == 'NEAREST')
    return {'Color': result}


@operation('TRANSFORM', "Affine Transform", "Transform", inputs={'Color': COLOR}, outputs=_COLOR,
           params={'OffsetX': 0., 'OffsetY': 0., 'Rotation': param(0., -360., 360., "°"),
                   'ScaleX': 1., 'ScaleY': 1., 'Shear': param(0., -10., 10.), 'Filter': _FILTER},
           description="Scale and shear around the center, then rotate and offset in UV space")
def affine(ctx, inputs, params):
    angle = math.radians(params['Rotation'])
    c, s = math.cos(angle), math.sin(angle)
    if params['ScaleX'] == 0 or params['ScaleY'] == 0:
        raise ValueError("Use a nonzero scale on both axes")

    def mapping(u, v):
        x = (u - .5 - params['OffsetX'])*ctx.width
        y = (v - .5 - params['OffsetY'])*ctx.height
        j = c*y-s*x
        i = c*x+s*y-params['Shear']*j
        return i/(params['ScaleX']*ctx.width)+.5, j/(params['ScaleY']*ctx.height)+.5
    return _mapping(ctx, inputs, params, mapping)


@operation('MIRROR', "Mirror", "Transform", inputs={'Color': COLOR}, outputs=_COLOR,
           params={'Axis': ('X', 'Y', 'BOTH')}, description="Flip an image on either or both axes")
def mirror(ctx, inputs, params):
    axis = params['Axis']
    data = finite(inputs['Color'])
    return {'Color': np.flip(data, axis={'X': 1, 'Y': 0, 'BOTH': (0, 1)}[axis])}


@operation('CROP', "Crop", "Transform", inputs={'Color': COLOR}, outputs=_COLOR,
           params={'Left': param(0., 0., 1.), 'Bottom': param(0., 0., 1.), 'Right': param(1., 0., 1.),
                   'Top': param(1., 0., 1.), 'Filter': _FILTER},
           description="Fit a normalized subregion to the output, clamping the image borders")
def crop(ctx, inputs, params):
    w = params['Right'] - params['Left']
    h = params['Top'] - params['Bottom']
    if min(w, h) <= 0:
        raise ValueError("Set the right and top crop edges above the left and bottom edges")
    return _mapping(ctx, inputs, params, lambda u, v: (params['Left'] + u*w, params['Bottom'] + v*h), wrap=False)


@operation('REPEAT', "Repeat", "Transform", inputs={'Color': COLOR}, outputs=_COLOR,
           params={'Columns': param(2, 1, 512), 'Rows': param(2, 1, 512), 'Filter': _FILTER},
           description="Repeat a whole number of tiles horizontally and vertically")
def repeat(ctx, inputs, params):
    return _mapping(ctx, inputs, params, lambda u, v: (u*params['Columns'], v*params['Rows']), wrap=True)


@operation('POLAR', "Polar Coordinates", "Transform", inputs={'Color': COLOR}, outputs=_COLOR,
           params={'Mode': ('WRAP', 'UNWRAP'), 'Radius': param(.5, .001, 2.), 'Filter': _FILTER},
           description="Wrap a horizontal strip around a center or unroll a radial image")
def polar(ctx, inputs, params):
    radius = min(ctx.width, ctx.height)*params['Radius']

    def mapping(u, v):
        if params['Mode'] == 'UNWRAP':
            angle = u*math.tau
            return .5+v*np.cos(angle)*radius/ctx.width, .5+v*np.sin(angle)*radius/ctx.height
        x, y = (u-.5)*ctx.width, (v-.5)*ctx.height
        return (np.arctan2(y, x)/math.tau) % 1., np.hypot(x, y)/radius

    return _mapping(ctx, inputs, params, mapping)


@operation('SPLIT', "Separate RGBA", "Compositing", inputs={'Color': COLOR}, outputs=dict.fromkeys('RGBA', 'SCALAR'),
           description="Separate RGB and alpha without premultiplication")
def split(ctx, inputs, params):
    color = finite(inputs['Color'])
    return {key: color[..., i:i+1] for i, key in enumerate('RGBA')}


@operation('COMBINE', "Combine RGBA", "Compositing",
           inputs={'R': SCALAR, 'G': SCALAR, 'B': SCALAR, 'A': ('SCALAR', 1.)}, outputs=_COLOR,
           description="Build a straight RGB color with an independent alpha channel")
def combine(ctx, inputs, params):
    reserve(ctx, 16)
    return {'Color': finite(np.concatenate([inputs[key] for key in 'RGBA'], axis=-1))}


_STACK = {'A': COLOR, 'B': COLOR, 'Mask': MASK}
_OPACITY = param(1., 0., 1.)
_MODES = ('MIX', 'MULTIPLY', 'ADD', 'SUBTRACT', 'SCREEN', 'OVERLAY', 'MIN', 'MAX', 'DIFFERENCE')


def _blend(a, b, mode):
    match mode:
        case 'MIX':
            return b
        case 'MULTIPLY':
            return a*b
        case 'ADD':
            return a+b
        case 'SUBTRACT':
            return a-b
        case 'SCREEN':
            return 1-(1-a)*(1-b)
        case 'OVERLAY':
            return np.where(a < .5, 2*a*b, 1-2*(1-a)*(1-b))
        case 'MIN':
            return np.minimum(a, b)
        case 'MAX':
            return np.maximum(a, b)
        case 'DIFFERENCE':
            return np.abs(a-b)
    raise ValueError("Unknown blend mode")


@operation('BLEND', "Blend", "Compositing", inputs=_STACK, outputs=_COLOR,
           params={'Mode': _MODES, 'Opacity': _OPACITY},
           description="Composite B over A, blending only where both layers contribute")
def blend(ctx, inputs, params):
    reserve(ctx, 16, 180)
    a, b, mask = (finite(inputs[name]) for name in _STACK)
    result = np.empty_like(a)
    for rows in stripes(ctx, 16, 180):
        x, y = a[rows, :, :3], b[rows, :, :3]
        p, q = np.clip(a[rows, :, 3:], 0, 1), np.clip(b[rows, :, 3:], 0, 1)
        q *= np.clip(mask[rows], 0, 1)*params['Opacity']
        mode = params.get('Mode', 'MIX')
        if mode == 'MIX':
            rgb = y*q + x*p*(1-q)
        else:
            rgb = y*q*(1-p) + x*p*(1-q) + _blend(x, y, mode)*p*q
        alpha = p + q*(1-p)
        result[rows, :, 3:] = alpha
        result[rows, :, :3] = np.divide(rgb, alpha, out=np.zeros_like(rgb), where=alpha > 0)
    return {'Color': finite(result)}


@operation('ALPHA', "Alpha Over", "Compositing", inputs=_STACK, outputs=_COLOR, params={'Opacity': _OPACITY},
           description="Combine straight RGBA inputs with B over A and an optional mask")
def alpha_over(ctx, inputs, params):
    return blend(ctx, inputs, params)
