# SPDX-License-Identifier: GPL-2.0-or-later
"""Analytic primitives and combinations in short-edge units. Negative distances are inside."""
import math

import numpy as np

from .material_nodes import operation, param
from .material_sources import finite, reserve, stripes


def distance(shape, x, y, w, h, radius, sides, inner):
    """Distances in pixels. Rounded boxes and segments are exact, conics use the edge gradient."""
    if shape == 'RECTANGLE':
        r = min(radius, w, h)
        a, b = np.abs(x) - (w-r), np.abs(y) - (h-r)
        return np.hypot(np.maximum(a, 0), np.maximum(b, 0)) + np.minimum(np.maximum(a, b), 0) - r
    if shape == 'CAPSULE':
        r = min(w, h)
        return np.hypot(x - np.clip(x, r-w, w-r), y - np.clip(y, r-h, h-r)) - r
    if shape == 'ELLIPSE':
        radial = np.hypot(x/w, y/h)
        gradient = np.hypot(x/(w*w), y/(h*h))
        return (radial-1) * np.divide(radial, gradient, out=np.full_like(radial, min(w, h)), where=gradient > 0)

    # Fold all sectors onto a single outer-to-inner segment.
    step = math.pi / sides
    angle = np.abs((np.arctan2(y/h, x/w) + step) % (2*step) - step)
    ratio = math.cos(step) if shape == 'POLYGON' else inner
    radial = np.hypot(x/w, y/h)
    u, v = radial*np.cos(angle)-1, radial*np.sin(angle)
    du, dv = ratio*math.cos(step)-1, ratio*math.sin(step)
    t = np.clip((u*du + v*dv)/(du*du + dv*dv), 0, 1)
    return np.copysign(np.hypot(u-t*du, v-t*dv), u*dv - v*du)*min(w, h)


def _mask(distance, scale, feather):
    value = distance * (-scale/feather)
    value += .5
    return np.clip(value, 0., 1., out=value)


_FEATHER = param(1., 1., 128., 'px', "Width of the transition across the edge in pixels")
_OUTPUTS = {'Mask': 'MASK', 'Distance': 'HEIGHT'}


@operation('SHAPE', "Shape", "Shapes", outputs=_OUTPUTS, params={
    'Shape': ('RECTANGLE', 'ELLIPSE', 'POLYGON', 'STAR', 'CAPSULE'),
    'Width': param(.5, .001, 1.), 'Height': param(.5, .001, 1.),
    'CenterX': param(.5, 0., 1.), 'CenterY': param(.5, 0., 1.),
    'Rotation': param(0., -360., 360., "°"),
    'Radius': param(0., 0., .5, '', "Rounded rectangle corner radius in short-edge units"),
    'Sides': param(5, 3, 64), 'Inner': param(.45, .01, 1., '', "Inner radius of the star relative to its tips"),
    'Feather': _FEATHER,
}, description="Make a shape mask and signed distance for further combinations")
def primitive(ctx, inputs, params):
    unit = min(ctx.width, ctx.height)
    w, h = params['Width']*ctx.width*.5, params['Height']*ctx.height*.5
    angle = math.radians(params['Rotation'])
    c, s = math.cos(angle), math.sin(angle)
    x0 = params['CenterX']*ctx.width
    y0 = params['CenterY']*ctx.height

    def offsets(center, size, extent):
        yield center
        if ctx.wrap:
            if center < extent:
                yield center + size
            if center + extent > size:
                yield center - size

    reserve(ctx, 8, 96)
    result = np.full((ctx.height, ctx.width, 1), np.inf, np.float32)
    for tx in offsets(x0, ctx.width, abs(c)*w + abs(s)*h + params['Feather']):
        x = np.arange(ctx.width, dtype=np.float32)[None, :] + (.5-tx)
        for ty in offsets(y0, ctx.height, abs(s)*w + abs(c)*h + params['Feather']):
            for rows in stripes(ctx, 8, 96):
                y = np.arange(rows.start, rows.stop, dtype=np.float32)[:, None] + (.5-ty)
                value = distance(params['Shape'], c*x+s*y, c*y-s*x, w, h, params['Radius']*unit,
                                 params['Sides'], params['Inner'])
                np.minimum(result[rows, :, 0], value, out=result[rows, :, 0])
    result /= unit
    return {'Mask': _mask(result, unit, params['Feather']), 'Distance': result}


@operation('SDF', "Combine Signed Distances", "Shapes", inputs={'A': ('HEIGHT', 0.), 'B': ('HEIGHT', 0.)},
           outputs=_OUTPUTS, params={'Operation': ('UNION', 'INTERSECTION', 'DIFFERENCE'), 'Feather': _FEATHER},
           description="Join, intersect or subtract signed shapes. Negative values are inside")
def combine(ctx, inputs, params):
    reserve(ctx, 12)
    a, b = finite(inputs['A']), finite(inputs['B'])
    op = params['Operation']
    if op == 'UNION':
        value = np.minimum(a, b)
    else:
        value = np.maximum(a, -b if op == 'DIFFERENCE' else b)
    return {'Mask': _mask(value, min(ctx.width, ctx.height), params['Feather']), 'Distance': value}
