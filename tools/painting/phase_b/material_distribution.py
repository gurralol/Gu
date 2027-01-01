# SPDX-License-Identifier: GPL-2.0-or-later
"""Deterministic texture-space placement. An omitted cell never re-numbers its neighbors."""

import math

import numpy as np

from .material_nodes import operation, param
from .material_noise import random_field, SEED
from .material_shapes import distance
from .material_sources import MASK, finite, reserve
from .material_transforms import sample


_INPUTS = {'Density': MASK, 'Mask': MASK}
_OUTPUTS = {'Height': 'HEIGHT', 'Mask': 'MASK', 'ID': 'ID'}
_FORMS = ('RECTANGLE', 'ELLIPSE', 'CAPSULE', 'HEXAGON', 'SCALE')


def _options(columns, rows, *, scale=.9, scatter=0., jitter=0., rotation=0., offset=0., order='ROW'):
    return dict(
        Columns=param(columns, 1, 128), Rows=param(rows, 1, 128),
        Scale=param(scale, .01, 2., '', "Size relative to grid spacing"),
        Offset=param(offset, 0., 1., '', "Shift every other row by a fraction of a cell"),
        Scatter=param(scatter, 0., 1., '', "Randomize positions within each cell"),
        Rotation=param(0., -360., 360., "°", "Rotation in local cell space"),
        RotationJitter=param(rotation, 0., 180., "°"),
        ScaleJitter=param(jitter, 0., 1., '', "Randomly reduce individual sizes"),
        Order=('ROW', 'RANDOM') if order == 'ROW' else ('RANDOM', 'ROW'),
        Seed=SEED)


def _copies(center, extent, limit, wrap):
    """Enumerate periodic copies, including a wide stamp's own overlaps."""
    first = math.floor((-extent-center)/limit)+1 if wrap else 0
    last = math.ceil((limit+extent-center)/limit)-1 if wrap else 0
    for shift in range(first, last+1):
        origin = center + shift*limit
        bounds = slice(max(0, math.floor(origin-extent)), min(limit, math.ceil(origin+extent)))
        if bounds.start < bounds.stop:
            yield origin, bounds


def _weave(x, y, crossing, run, aa):
    horizontal = crossing < run
    a, b = (x, y) if horizontal else (y, x)
    step = crossing if horizontal else 2*run-1-crossing
    outer = np.clip((1-np.maximum(np.abs(a), np.abs(b)))*aa+.5, 0., 1.)
    top = np.sqrt(np.maximum(0., 1-(b/.94)**2))
    under = np.sqrt(np.maximum(0., 1-(a/.94)**2))
    phase = (2*step+a+1)/run-1
    height = np.maximum(.25*under, (.76+.24*np.cos(np.pi*phase))*top)
    return outer * np.clip((.94-np.minimum(np.abs(a), np.abs(b)))*aa+.5, 0., 1.), height


def _stamp(x, y, kind, pattern, params, col, row, scale):
    if kind == 'WEAVE':
        twill = params['Twill']
        return _weave(x, y, (col-row) % (2*twill), twill, scale)
    if kind == 'TILE_SAMPLER':
        clip = np.clip((1-np.maximum(np.abs(x), np.abs(y)))*scale+.5, 0., 1.)
        uv = np.stack((.5*x+.5, .5*y+.5), axis=-1)
        value = sample(pattern, uv, wrap=False)[..., 0]
        return clip*np.clip(value, 0, 1), np.ones_like(value)
    shape = params.get('Shape', 'RECTANGLE')
    if shape == 'SCALE':
        # Broad shoulders and a tapered tip on the lower side.
        d = np.hypot(x*(1.17-.38*y), y)-1
    else:
        d = distance('POLYGON' if shape == 'HEXAGON' else shape, x, y, 1., 1., params.get('Radius', 0.), 6, 1.)
    mask = np.clip(.5-d*scale, 0., 1.)
    bevel = params.get('Bevel', 0.)
    height = np.clip(-d/bevel, 0., 1.) if bevel else np.ones_like(mask)
    if shape == 'SCALE':
        height *= .6-.34*y+.06*np.cos(8*x)
    return mask, height


def _grid(ctx, inputs, params, kind, *, reverse=False):
    cols, rows = params['Columns'], params['Rows']
    available = ctx.budget - 48*cols*rows
    if available < 16*ctx.width*ctx.height + 320*ctx.width:
        raise ValueError("Increase the material memory budget or reduce the grid or output resolution")
    batch = min(128, (available - 16*ctx.width*ctx.height)//(320*ctx.width))
    density, limit = finite(inputs['Density'])[..., 0], finite(inputs['Mask'])[..., 0]
    pattern = inputs.get('Pattern')
    if kind == 'TILE_SAMPLER' and pattern is None:
        raise ValueError("Connect a shape or grayscale source to Pattern")
    if pattern is not None:
        pattern = finite(pattern)
    size = (ctx.height, ctx.width)
    labels = np.zeros(size, np.uint32)
    coverage = np.zeros(size, np.float32)
    height = np.zeros(size, np.float32)
    sx, sy = ctx.width/cols, ctx.height/rows
    y, x = np.indices((rows, cols), dtype=np.uint32)
    seed = ctx.seed + params['Seed']
    shifts = [random_field(x, y, seed, k).ravel() for k in range(1, 7)]
    if params['Order'] == 'RANDOM':
        priorities = np.argsort(np.argsort(shifts[5], kind='stable')).astype(np.uint32)
        priorities = np.concatenate((np.zeros(1, np.uint32), priorities+1))
    else:
        priorities = None
    depth = np.zeros(size, np.uint32)

    sequence = range(cols*rows)
    for index in reversed(sequence) if reverse else sequence:
        row, col = divmod(index, cols)
        uid = index + 1
        dx, dy, spawn, shrink, turn = (float(field[index]) for field in shifts[:5])
        cx = (col+.5 + (row % 2)*params['Offset'] + (dx-.5)*params['Scatter'])*sx
        cy = (row+.5 + (dy-.5)*params['Scatter'])*sy
        px = int(cx) % ctx.width if ctx.wrap else min(ctx.width-1, int(cx))
        py = int(cy) % ctx.height if ctx.wrap else min(ctx.height-1, int(cy))
        if spawn >= density[py, px]:
            continue
        r = .5*params['Scale']*(1-shrink*params['ScaleJitter'])
        angle = math.radians(params['Rotation'] + (turn*2-1)*params['RotationJitter'])
        c, s = math.cos(angle), math.sin(angle)
        extent = (abs(c)+abs(s))*r
        for ox, rx in _copies(cx, sx*extent+.5, ctx.width, ctx.wrap):
            u = (np.arange(rx.start, rx.stop, dtype=np.float32)[None, :]+(.5-ox))/(sx*r)
            for oy, ry in _copies(cy, sy*extent+.5, ctx.height, ctx.wrap):
                if priorities is not None:
                    rank = priorities[uid]
                else:
                    # Rank the periodic copy by its actual row. The first course overlaps
                    # the preceding tile's last course just like any two interior rows.
                    order_y = row + (4 + round((oy-cy)/ctx.height))*rows
                    order_x = col + (4 + round((ox-cx)/ctx.width))*cols
                    rank = order_y*(8*cols) + order_x + 1
                for first in range(ry.start, ry.stop, batch):
                    stripe = slice(first, min(first+batch, ry.stop))
                    v = (np.arange(stripe.start, stripe.stop, dtype=np.float32)[:, None]+(.5-oy))/(sy*r)
                    mask, relief = _stamp(c*u+s*v, c*v-s*u, kind, pattern, params, col, row, min(sx, sy)*r)
                    occupied = labels[stripe, rx]
                    alpha = coverage[stripe, rx]
                    z = height[stripe, rx]
                    active = depth[stripe, rx]
                    priority = rank > active
                    # Two copies of the same ID can overlap. Break ties with coverage then relief.
                    same = (active == rank) & ((mask > alpha) | ((mask == alpha) & (relief > z)))
                    use = (mask > 0) & (priority | same)
                    np.copyto(active, rank, where=use)
                    np.copyto(occupied, uid, where=use)
                    np.copyto(z, relief, where=use)
                    np.copyto(alpha, mask, where=use)
    for first in range(0, ctx.height, batch):
        stripe = slice(first, first+batch)
        coverage[stripe] *= np.clip(limit[stripe], 0, 1)
        height[stripe] *= coverage[stripe]
        labels[stripe][coverage[stripe] == 0] = 0
    return {'Mask': coverage[..., None], 'Height': height[..., None], 'ID': labels[..., None]}


@operation('BRICK', "Brick", "Distribution", inputs=_INPUTS, outputs=_OUTPUTS, params={
    **_options(5, 10, offset=.5, scale=.93), 'Radius': param(.07, 0., 1.), 'Bevel': param(.14, 0., 1.)},
    description="Stagger courses of rounded bricks with separate joint and relief outputs")
def brick(ctx, inputs, params):
    return _grid(ctx, inputs, params, 'BRICK')


@operation('TILE_GENERATOR', "Tile Generator", "Distribution", inputs=_INPUTS, outputs=_OUTPUTS, params={
    **_options(8, 8), 'Shape': _FORMS, 'Bevel': param(.2, 0., 1.)},
    description="Distribute editable shapes on a grid with stable cell IDs")
def tiles(ctx, inputs, params):
    return _grid(ctx, inputs, params, 'TILE_GENERATOR')


@operation('TILE_SAMPLER', "Tile Sampler", "Distribution", inputs={'Pattern': ('MASK', None), **_INPUTS},
           outputs=_OUTPUTS, params=_options(5, 5, jitter=.2, rotation=15.),
           description="Stamp a connected grayscale pattern once at each selected grid cell")
def sampler(ctx, inputs, params):
    return _grid(ctx, inputs, params, 'TILE_SAMPLER')


@operation('WEAVE', "Weave", "Distribution", inputs=_INPUTS, outputs={**_OUTPUTS, 'Warp': 'MASK'},
           params={**_options(16, 16, scale=1.), 'Twill': param(1, 1, 8, '', "Cross this many threads before passing under")},
           description="Interlace threads with rounded profiles and repeating over-under runs")
def weave(ctx, inputs, params):
    reserve(ctx, 16, 320)
    result = _grid(ctx, inputs, params, 'WEAVE')
    # Thread direction follows the same cell IDs even after jitter, rotation and masking.
    cols, rows, twill = params['Columns'], params['Rows'], params['Twill']
    ids = np.arange(cols*rows)
    warp = (ids % cols - ids // cols) % (2*twill) >= twill
    result['Warp'] = np.concatenate(([0.], warp)).astype(np.float32)[result['ID']]
    return result


@operation('SPLATTER', "Splatter", "Distribution", inputs=_INPUTS, outputs=_OUTPUTS, params={
    **_options(13, 13, scale=.76, scatter=1., jitter=.8, rotation=180., order='RANDOM'),
    'Shape': ('ELLIPSE', 'RECTANGLE', 'SCALE', 'HEXAGON')},
    description="Scatter randomized marks with density, masking and predictable overlap")
def splatter(ctx, inputs, params):
    return _grid(ctx, inputs, params, 'SPLATTER')
