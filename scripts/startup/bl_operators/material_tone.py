# SPDX-License-Identifier: GPL-2.0-or-later
"""Tone mapping for scalar fields and straight, linear RGBA colors."""
import math

import numpy as np

from .material_nodes import operation, param
from .material_sources import COLOR, SCALAR, finite, reserve, stripes


_VALUE = {'Value': SCALAR}
_RESULT = {'Value': 'SCALAR'}
_COLOR = {'Color': 'COLOR'}


@operation('HISTOGRAM', "Histogram", "Tone", inputs=_VALUE, outputs={'Value': 'SCALAR', 'Histogram': 'MASK'},
           params={'Mode': ('EQUALIZE', 'NORMALIZE', 'ORIGINAL'), 'Bins': param(256, 2, 1024)},
           description="Equalize, normalize or pass through a field and display its sample distribution")
def histogram(ctx, inputs, params):
    bins = params['Bins']
    if ctx.budget < 8*ctx.width*ctx.height + 48*ctx.width + bins*64:
        raise ValueError("Histogram needs the full image. Reduce resolution or increase the memory budget")
    field = finite(inputs['Value'])
    # Two passes keep integer bin indices local to a stripe. The output uses one global table.
    low, high = float(field.min()), float(field.max())
    counts = np.zeros(bins, np.int64)
    spread = high-low if high > low else 1.

    def chunks():
        batch = min(128, (ctx.budget-8*field.size-bins*64)//(48*ctx.width))
        for first in range(0, ctx.height, batch):
            rows = slice(first, first+batch)
            unit = (field[rows].astype(np.float64)-low)/spread
            yield rows, unit, np.minimum((unit*bins).astype(np.int32), bins-1)

    for rows, unit, codes in chunks():
        counts += np.bincount(codes.ravel(), minlength=bins)
    value = np.empty_like(field)
    table = np.cumsum(counts)
    table = (table-table[0])/max(1, table[-1]-table[0])
    for rows, unit, codes in chunks():
        if high == low or params['Mode'] == 'ORIGINAL':
            value[rows] = field[rows]
        elif params['Mode'] == 'NORMALIZE':
            value[rows] = unit
        else:
            value[rows] = table[codes]
    # A thin peak must survive when there are more bins than output columns.
    heights = np.zeros(ctx.width, np.float32)
    np.maximum.at(heights, np.arange(bins)*ctx.width//bins, counts/counts.max())
    if ctx.width > bins:
        heights[:] = counts[np.arange(ctx.width)*bins//ctx.width]/counts.max()
    y = (np.arange(ctx.height, dtype=np.float32)+.5)/ctx.height
    graph = (y[:, None] <= heights).astype(np.float32)
    return {'Value': value, 'Histogram': graph[..., None]}


@operation('LEVELS', "Levels", "Tone", inputs=_VALUE, outputs=_RESULT,
           params={'InBlack': 0., 'InWhite': 1., 'Gamma': param(1., .01, 10.), 'OutBlack': 0., 'OutWhite': 1.},
           description="Clip input levels, apply midtone gamma and remap the output range")
def levels(ctx, inputs, params):
    low, high = params['InBlack'], params['InWhite']
    if high <= low:
        raise ValueError("Set In White above In Black")
    value = np.clip((finite(inputs['Value'])-low)/(high-low), 0, 1)
    value **= 1/params['Gamma']
    return {'Value': value*(params['OutWhite']-params['OutBlack']) + params['OutBlack']}


def ramp(x, center, width):
    if width == 0:
        return (x >= center).astype(np.float32)
    u = np.clip((x-center)/width+.5, 0, 1)
    return u*u*(3-2*u)


@operation('SCAN', "Histogram Scan", "Tone", inputs=_VALUE, outputs=_RESULT,
           params={'Position': .5, 'Width': param(.1, 0., 10.), 'Invert': False},
           description="Select values at or above the threshold, with a controllable transition width")
def scan(ctx, inputs, params):
    value = ramp(finite(inputs['Value']), params['Position'], params['Width'])
    return {'Value': 1-value if params['Invert'] else value}


@operation('RANGE_SELECT', "Range Select", "Tone", inputs=_VALUE, outputs=_RESULT,
           params={'Low': .25, 'High': .75, 'Width': param(.1, 0., 10.)},
           description="Select values inside an inclusive interval with softened edges")
def range_select(ctx, inputs, params):
    if params['High'] < params['Low']:
        raise ValueError("High must be at least Low")
    value, width = finite(inputs['Value']), params['Width']
    return {'Value': ramp(value, params['Low'], width)*ramp(-value, -params['High'], width)}


@operation('CURVES', "Curves", "Tone", inputs=_VALUE, outputs=_RESULT,
           params={'Black': 0., 'Quarter': .25, 'Midpoint': .5, 'ThreeQuarter': .75, 'White': 1.,
                   'Interpolation': ('SMOOTH', 'LINEAR')},
           description="Map five equally spaced control points. Values beyond 0 and 1 follow the end slopes")
def curves(ctx, inputs, params):
    reserve(ctx, 4, 112)
    points = np.array([params[k] for k in ('Black', 'Quarter', 'Midpoint', 'ThreeQuarter', 'White')], np.float32)
    d = np.diff(points)
    # Shape-preserving Hermite tangents, horizontal at local extrema.
    slopes = np.zeros(5, np.float32)
    slopes[0], slopes[-1] = d[0], d[-1]
    np.divide(2*d[:-1]*d[1:], d[:-1]+d[1:], where=d[:-1]*d[1:] > 0, out=slopes[1:-1])
    source = finite(inputs['Value'])
    result = np.empty_like(source)
    for rows in stripes(ctx, 4, 112):
        x = source[rows]*4
        i = np.clip(x, 0, 3).astype(np.int32)
        t = x-i.astype(np.float32)
        linear = points[i] + t*d[i]
        if params['Interpolation'] == 'LINEAR':
            result[rows] = linear
        else:
            q = np.clip(t, 0, 1)
            correction = (1-q)*(slopes[i]-d[i]) + q*(d[i]-slopes[i+1])
            result[rows] = linear + q*(1-q)*correction
    return {'Value': finite(result)}


@operation('GRADIENT_MAP', "Gradient Map", "Color", outputs=_COLOR,
           inputs={'Value': SCALAR, 'Low': COLOR, 'Mid': ('COLOR', (.5, .5, .5, 1.)),
                   'High': ('COLOR', (1., 1., 1., 1.))},
           params={'Midpoint': param(.5, .001, .999), 'Smooth': False},
           description="Color a grayscale field with three editable linear RGBA stops")
def gradient_map(ctx, inputs, params):
    reserve(ctx, 16, 160)
    value, low, mid, high = (finite(inputs[key]) for key in ('Value', 'Low', 'Mid', 'High'))
    result = np.empty_like(low)
    m = params['Midpoint']
    for rows in stripes(ctx, 16, 160):
        x = np.clip(value[rows], 0, 1)
        u = np.where(x < m, x/m, (x-m)/(1-m))
        if params['Smooth']:
            u = u*u*(3-2*u)
        a = np.where(x < m, low[rows], mid[rows])
        b = np.where(x < m, mid[rows], high[rows])
        result[rows] = a + u*(b-a)
    return {'Color': finite(result)}


@operation('PALETTE', "Palette Quantization", "Color", outputs=_COLOR, params={'Count': param(4, 2, 4)},
           inputs={'Color': COLOR, 'First': COLOR, 'Second': ('COLOR', (1., 1., 1., 1.)),
                   'Third': ('COLOR', (.25, .25, .25, 1.)), 'Fourth': ('COLOR', (.75, .75, .75, 1.))},
           description="Choose the closest linear RGB swatch. Retain the source alpha")
def palette(ctx, inputs, params):
    reserve(ctx, 16, 128)
    result = finite(inputs['Color']).copy()
    choices = [finite(inputs[k]) for k in ('First', 'Second', 'Third', 'Fourth')[:params['Count']]]
    for rows in stripes(ctx, 16, 128):
        target = result[rows, :, :3]
        original = target.copy()
        best = np.full((*target.shape[:2], 1), np.inf, np.float32)
        for choice in choices:
            rgb = choice[rows, :, :3]
            error = np.sum((original-rgb)**2, axis=-1, keepdims=True)
            np.copyto(target, rgb, where=error < best)
            np.minimum(best, error, out=best)
    return {'Color': result}


@operation('COLOR_ADJUST', "Color Adjustment", "Color", inputs={'Color': COLOR}, outputs=_COLOR,
           params={'Exposure': param(0., -16., 16., "EV"), 'Contrast': param(1., 0., 8.),
                   'Hue': param(0., -180., 180., "°"), 'Saturation': param(1., 0., 8.), 'Clamp': False},
           description="Adjust hue, saturation and exposure in scene-linear RGB, preserving alpha")
def adjust(ctx, inputs, params):
    reserve(ctx, 16, 112)
    result = finite(inputs['Color']).copy()
    angle = math.radians(params['Hue'])
    c, s = math.cos(angle), math.sin(angle)
    for rows in stripes(ctx, 16, 112):
        rgb = result[rows, :, :3]
        if angle or params['Saturation'] != 1.:
            r, g, b = np.moveaxis(rgb, -1, 0)
            luma = .2126*r + .7152*g + .0722*b
            u, v = r-luma, b-luma
            r[:] = luma + params['Saturation']*(c*u-s*v)
            b[:] = luma + params['Saturation']*(s*u+c*v)
            g[:] = (luma-.2126*r-.0722*b)/.7152
        rgb *= 2.**params['Exposure']
        if params['Contrast'] != 1.:
            rgb[:] = (rgb-.18)*params['Contrast'] + .18
        if params['Clamp']:
            np.clip(rgb, 0, 1, out=rgb)
    return {'Color': finite(result)}
