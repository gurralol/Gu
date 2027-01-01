# SPDX-License-Identifier: GPL-2.0-or-later
"""Material Designer CPU image filters. Coordinates are zero-based pixel centers."""
from math import cos, radians, sin

import numpy as np

from .material_nodes import operation, param

classes = ()
TILE = 128


def _check(ctx, needed):
    if needed > ctx.budget:
        raise ValueError(f"Filter needs at least {(needed + 1048575)//1048576} MiB. "
                         "Reduce the resolution or raise the evaluation budget")


def _blocks(ctx, output_bytes, *, halo=0, scratch=192):
    """Shrink the work area first, then reject before allocating a partial output."""
    w, h = ctx.width, ctx.height
    tile = min(TILE, max(w, h))

    def cost():
        return output_bytes + (min(tile, w)+2*halo) * (min(tile, h)+2*halo) * scratch

    while tile > 8 and cost() > ctx.budget:
        tile //= 2
    _check(ctx, cost())
    return ((slice(y, min(y+tile, h)), slice(x, min(x+tile, w)))
            for y in range(0, h, tile) for x in range(0, w, tile))


def _grid(region):
    y, x = region
    return (np.arange(x.start, x.stop, dtype=np.float32)[None, :],
            np.arange(y.start, y.stop, dtype=np.float32)[:, None])


def _bound(value, size, wrap):
    return value % size if wrap else np.clip(value, 0, size-1)


def _pad(image, region, radius, wrap):
    y, x = region
    rows = _bound(np.arange(y.start-radius, y.stop+radius), len(image), wrap)
    cols = _bound(np.arange(x.start-radius, x.stop+radius), image.shape[1], wrap)
    return image[rows[:, None], cols]


def _sample(src, x, y, wrap):
    """Reduce unbounded offsets before converting to integer array subscripts."""
    x = _bound(x, src.shape[1], wrap)
    y = _bound(y, src.shape[0], wrap)
    ix, iy = np.floor(x).astype(np.int32), np.floor(y).astype(np.int32)
    dx = (x - ix).astype(np.float32)[..., None]
    dy = (y - iy).astype(np.float32)[..., None]
    x0, x1 = _bound(ix, src.shape[1], wrap), _bound(ix+1, src.shape[1], wrap)
    y0, y1 = _bound(iy, src.shape[0], wrap), _bound(iy+1, src.shape[0], wrap)
    return ((1-dx)*src[y0, x0]+dx*src[y0, x1])*(1-dy) + ((1-dx)*src[y1, x0]+dx*src[y1, x1])*dy


def _gradient(src, region, wrap):
    pad = _pad(src, region, 1, wrap)
    return ((pad[1:-1, 2:] - pad[1:-1, :-2])*.5,
            (pad[2:, 1:-1] - pad[:-2, 1:-1])*.5)


def _gaussian(src, region, radius, wrap):
    if not radius:
        return src[region]
    values = _pad(src, region, radius, wrap)
    x = np.arange(-radius, radius+1, dtype=np.float32)
    kernel = np.exp(-.5 * (x / max(.5, radius/3))**2)
    kernel /= kernel.sum()
    for axis in (1, 0):
        windows = np.lib.stride_tricks.sliding_window_view(values, len(kernel), axis=axis)
        values = np.einsum("...i,i->...", windows, kernel)
    return values


def _image_pair(key, title, group, function, params, description, inputs=None):
    """Register matching color and scalar operations with predictable socket names."""
    for color in (False, True):
        kind, socket = ('COLOR', 'Color') if color else ('SCALAR', 'Value')

        def run(ctx, data, settings, *, name=socket, code=key):
            src = data[name]
            if src is None:
                raise ValueError(f"Connect a {name} source")
            return {name: function(ctx, src, data, settings, code)}

        operation(key + ('_COLOR' if color else ''), title + (' Color' if color else ''), group,
                  inputs={socket: (kind, None), **(inputs or {})}, outputs={socket: kind},
                  params=params, description=description)(run)


def _neighborhood(ctx, src, data, settings, code):
    radius = int(settings['Radius'])
    blocks = _blocks(ctx, src.nbytes, halo=radius, scratch=224 if src.shape[-1] == 4 else 128)
    result = np.empty_like(src)
    if radius == 0:
        result[:] = src
        if code == 'HIGH_PASS':
            result[..., :3] = 0
        return result
    theta = radians(settings.get('Angle', 0))
    slope = data.get('Slope')
    if code == 'SLOPE_BLUR' and slope is None:
        raise ValueError("Connect the slope height map")
    for region in blocks:
        center = src[region]
        if code in {'DIRECTIONAL_BLUR', 'SLOPE_BLUR'}:
            x, y = _grid(region)
            if code == 'SLOPE_BLUR':
                dx, dy = _gradient(slope, region, ctx.wrap)
                norm = np.maximum(1e-8, np.hypot(dx, dy))[..., 0]
                dx, dy = dx[..., 0]/norm, dy[..., 0]/norm
                steps = range(radius+1)
            else:
                dx, dy = cos(theta), sin(theta)
                steps = range(-radius, radius+1)
            values = np.zeros_like(center)
            mode = settings.get('Mode', 'MEAN')
            if mode != 'MEAN':
                values[:] = center
            for i in steps:
                sample = _sample(src, x+dx*i, y+dy*i, ctx.wrap)
                if mode == 'MEAN':
                    values += sample / len(steps)
                elif mode == 'MIN':
                    np.minimum(values, sample, out=values)
                else:
                    np.maximum(values, sample, out=values)
        else:
            values = _gaussian(src, region, radius, ctx.wrap)
            if code == 'HIGH_PASS':
                values = center-values
            elif code == 'SHARPEN':
                values = center+(center-values)*settings['Strength']
            if code in {'SHARPEN', 'HIGH_PASS'} and src.shape[-1] == 4:
                values[..., 3] = center[..., 3]
        result[region] = values
    return result


_RADIUS = param(4, 0, 32, unit="px", description="Pixel reach from the center sample")
_ANGLE = param(0., -360., 360., unit="°")
_STRENGTH = param(1., 0., 64.)
for _code, _title, _params, _description in (
        ('GAUSSIAN_BLUR', "Gaussian Blur", {}, "Smooth with a normalized separable Gaussian kernel"),
        ('DIRECTIONAL_BLUR', "Directional Blur", {'Angle': _ANGLE}, "Average along a line at the chosen angle"),
        ('SLOPE_BLUR', "Slope Blur", {'Mode': ('MEAN', 'MIN', 'MAX')}, "Blur uphill along the local slope"),
        ('SHARPEN', "Sharpen", {'Strength': _STRENGTH}, "Add amplified high-frequency detail without clipping"),
        ('HIGH_PASS', "High Pass", {}, "Subtract the local mean and retain signed detail")):
    _image_pair(_code, _title, 'Filters', _neighborhood, {'Radius': _RADIUS, **_params}, _description,
                {'Slope': ('HEIGHT', None)} if _code == 'SLOPE_BLUR' else {})


def _derivative(ctx, src, strength, angle):
    blocks = _blocks(ctx, src.nbytes)
    out = np.empty_like(src)
    for region in blocks:
        dx, dy = _gradient(src, region, ctx.wrap)
        if angle is None:
            out[region] = np.clip(np.hypot(dx, dy)*strength, 0, 1)
        else:
            out[region] = strength*(cos(angle)*dx + sin(angle)*dy)
    return out


@operation('EDGE_DETECT', 'Edge Detect', 'Filters', inputs={'Value': ('SCALAR', 0.)}, outputs={'Mask': 'MASK'},
           params={'Strength': _STRENGTH}, description="Extract edges from local differences")
def edges(ctx, data, settings):
    return {'Mask': _derivative(ctx, data['Value'], settings['Strength'], None)}


@operation('RELIEF', 'Relief', 'Filters', inputs={'Height': ('HEIGHT', 0.)}, outputs={'Height': 'HEIGHT'},
           params={'Strength': _STRENGTH, 'Angle': _ANGLE}, description="Emboss a height field along a direction")
def relief(ctx, data, settings):
    return {'Height': _derivative(ctx, data['Height'], settings['Strength'], radians(settings['Angle']))}


def _read_window(src, x, y, wrap):
    """Keep local displacements in one small window. Arbitrary offsets address the full source."""
    if not (np.isfinite(x).all() and np.isfinite(y).all()):
        raise ValueError("Reduce the distortion or correct nonfinite offsets")
    x0, x1 = int(np.floor(x.min())), int(np.ceil(x.max()))+1
    y0, y1 = int(np.floor(y.min())), int(np.ceil(y.max()))+1
    if (0 <= x0 < x1 <= src.shape[1] and 0 <= y0 < y1 <= src.shape[0] and
            max(x1-x0, y1-y0) <= 2*TILE):
        return _sample(src[y0:y1, x0:x1], x-x0, y-y0, False)
    return _sample(src, x, y, wrap)


def _distort(ctx, src, data, settings, code):
    blocks = _blocks(ctx, src.nbytes, scratch=256)
    out = np.empty_like(src)
    strength = float(settings['Strength'])
    theta = radians(settings.get('Angle', 0))
    key = {'WARP': 'Height', 'DIRECTIONAL_WARP': 'Amount', 'VECTOR_WARP': 'Offset', 'DISPLACE': 'Offset'}
    if code in key and data.get(key[code]) is None:
        raise ValueError(f"Connect the {key[code]} input")
    for region in blocks:
        x, y = _grid(region)
        if code == 'SWIRL':
            cx, cy = settings['CenterX']*ctx.width-.5, settings['CenterY']*ctx.height-.5
            u, v = x-cx, y-cy
            radius = settings['Radius'] * min(ctx.width, ctx.height)
            theta = np.maximum(1.-np.hypot(u, v)/radius, 0.)**2 * radians(strength)
            c, s = np.cos(theta), np.sin(theta)
            sx, sy = cx + c*u - s*v, cy + s*u + c*v
        else:
            if code == 'WARP':
                h = _pad(data['Height'], region, 1, ctx.wrap)[..., 0].astype(np.float64)
                dx, dy = .5*(h[1:-1, 2:]-h[1:-1, :-2]), .5*(h[2:, 1:-1]-h[:-2, 1:-1])
            elif code == 'DIRECTIONAL_WARP':
                value = data['Amount'][region][..., 0].astype(np.float64)
                dx, dy = cos(theta) * value, sin(theta) * value
            else:
                vector = data['Offset'][region].astype(np.float64)
                dx, dy = vector[..., 0], vector[..., 1]
                if code == 'DISPLACE':
                    dx, dy = dx*ctx.width, dy*ctx.height
            sx, sy = x + dx*strength, y + dy*strength
        out[region] = _read_window(src, sx, sy, ctx.wrap)
    return out


_WARP = param(12., -16384., 16384., unit='px')
for _code, _title, _inputs, _params, _description in (
        ('WARP', 'Warp', {'Height': ('HEIGHT', None)}, {'Strength': _WARP},
         "Offset the sample location along the gradient of a height image"),
        ('DIRECTIONAL_WARP', 'Directional Warp', {'Amount': ('SCALAR', 1.)},
         {'Angle': _ANGLE, 'Strength': _WARP}, "Move samples in a fixed direction, scaled by a signed amount"),
        ('VECTOR_WARP', 'Vector Warp', {'Offset': ('VECTOR', None)}, {'Strength': _WARP},
         "Offset samples by the X and Y components in pixels"),
        ('DISPLACE', 'Displace UV', {'Offset': ('VECTOR', None)}, {'Strength': param(1., -128., 128.)},
         "Offset the sample coordinates with a signed UV displacement map"),
        ('SWIRL', 'Swirl', {}, {'Strength': param(90., -3600., 3600., unit='°'),
                                'CenterX': param(.5, 0., 1.), 'CenterY': param(.5, 0., 1.),
                                'Radius': param(.5, .001, 2.)},
         "Rotate samples inside a radius measured against the shorter dimension")):
    _image_pair(_code, _title, 'Distortion', _distort, _params, _description, _inputs)


def _edt_columns(cost, wrap):
    """Lower envelope of (y-row)² + cost[row] for a strip of image columns."""
    h, columns = cost.shape
    index = np.arange(columns)
    height = h*(3 if wrap else 1)
    site = np.zeros((height, columns), np.int32)
    start = np.full((height+1, columns), np.inf)
    start[0] = -np.inf
    top = np.zeros(columns, np.int32)
    for row in range(1, height):
        pending = index
        while len(pending):
            previous = site[top[pending], pending]
            intersection = .5*(row+previous + (
                cost[row % h, pending] - cost[previous % h, pending])/(row-previous))
            pop = intersection <= start[top[pending], pending]
            keep = pending[~pop]
            top[keep] += 1
            site[top[keep], keep] = row
            start[top[keep], keep] = intersection[~pop]
            pending = pending[pop]
            top[pending] -= 1
    start[top+1, index] = np.inf
    top.fill(0)
    # Read all candidates before overwriting any of this column strip.
    result = np.empty_like(cost)
    for y in range(h):
        row = y+h if wrap else y
        while True:
            move = start[top+1, index] < row
            if not np.any(move):
                break
            top[move] += 1
        nearest = site[top, index]
        result[y] = cost[nearest % h, index] + (row-nearest)**2
    cost[:] = result


def _edt(mask, wrap, chunk):
    """Exact center-to-center Euclidean distance to the closest true pixel."""
    h, w = mask.shape
    d = np.empty((h, w), np.float32)
    # First pass uses a nearest-seed scan, independently per row.
    sentinel = 4*(w+h)
    x = np.arange(w, dtype=np.int32)
    for y in range(0, h, chunk):
        rows = mask[y:y+chunk]
        left = np.maximum.accumulate(np.where(rows, x, -sentinel), axis=1)
        right = np.minimum.accumulate(np.where(rows, x, sentinel)[:, ::-1], axis=1)[:, ::-1]
        if wrap:
            left = np.maximum(left, left[:, -1:]-w)
            right = np.minimum(right, right[:, :1]+w)
        delta = np.minimum(x-left, right-x)
        delta = np.where(rows.any(axis=1, keepdims=True), delta, sentinel)
        np.square(delta, out=d[y:y+chunk], dtype=np.float32)
    for x0 in range(0, w, chunk):
        _edt_columns(d[:, x0:x0+chunk], wrap)
    return np.sqrt(d, out=d)


def _signed(ctx, mask):
    count = ctx.width*ctx.height
    # Keep one full horizontal pass, then reduce column chunks under memory pressure.
    fixed = 16*count
    per_line = 64*max(ctx.width, ctx.height)+256
    _check(ctx, fixed + per_line)
    chunk = min(max(ctx.width, ctx.height), (ctx.budget-fixed)//per_line)
    inside = _edt(~mask, ctx.wrap, chunk)
    outside = _edt(mask, ctx.wrap, chunk)
    inside[~mask] = -outside[~mask]
    return inside


def _morphology(code):
    def run(ctx, data, settings):
        mask = data['Mask']
        if mask is None:
            raise ValueError("Connect a mask")
        _check(ctx, 16*ctx.width*ctx.height)
        binary = mask[..., 0] >= settings['Threshold']
        uniform = binary.all() or not binary.any()
        unit = ctx.size / ctx.width if settings['Units'] == 'METERS' else 1.
        if uniform:
            distance = np.full(binary.shape, np.hypot(*binary.shape)*(1 if binary[0, 0] else -1), np.float32)
        else:
            distance = _signed(ctx, binary)
        width = settings.get('Width', 0.) / unit
        if code == 'DISTANCE':
            mode = settings['Mode']
            if mode != 'SIGNED':
                if mode == 'OUTSIDE':
                    distance *= -1
                np.maximum(distance, 0, out=distance)
            distance *= unit
            return {'Distance': distance[..., None]}
        if code == 'BEVEL':
            if uniform or not width:
                value = binary.astype(np.float32)
            else:
                value = np.clip((distance-.5)/width, 0, 1)
                value = value*value*(3-2*value)
            return {'Height': value[..., None]}
        if code == 'OUTLINE':
            out = np.zeros_like(binary) if uniform else np.abs(distance) <= width
        elif uniform:
            out = binary
        elif code == 'ERODE':
            out = distance > width
        else:
            out = distance >= -width
        return {'Mask': out[..., None].astype(np.float32)}
    return run


for _code, _title, _output, _description in (
        ('DILATE', 'Dilate', {'Mask': 'MASK'}, "Expand a thresholded mask by a disk radius"),
        ('ERODE', 'Erode', {'Mask': 'MASK'}, "Shrink a thresholded mask by a disk radius"),
        ('DISTANCE', 'Distance Transform', {'Distance': 'HEIGHT'}, "Measure distance to the opposite mask region"),
        ('BEVEL', 'Bevel', {'Height': 'HEIGHT'}, "Soften the inside edge with a smooth height ramp"),
        ('OUTLINE', 'Outline', {'Mask': 'MASK'}, "Trace inside and outside edges, including holes")):
    operation(_code, _title, 'Morphology', inputs={'Mask': ('MASK', None)}, outputs=_output,
              params={'Threshold': param(.5, 0., 1.), 'Units': ('PIXELS', 'METERS'),
                      **({'Mode': ('SIGNED', 'INSIDE', 'OUTSIDE')} if _code == 'DISTANCE' else
                         {'Width': param(4., 0., 16384.)})},
              description=_description)(_morphology(_code))


def _roots(parent, values):
    ids = parent[values]
    while True:
        ancestors = parent[ids]
        if np.array_equal(ids, ancestors):
            return ids
        parent[ids] = ancestors
        ids = ancestors


def _join(parent, left, right):
    """Union toward the smallest pixel ID. Retry shared roots after merging collisions."""
    valid = (left > 0) & (right > 0) & (left != right)
    left, right = left[valid], right[valid]
    while len(left):
        left, right = _roots(parent, left), _roots(parent, right)
        separate = left != right
        left, right = left[separate], right[separate]
        np.minimum.at(parent, np.maximum(left, right), np.minimum(left, right))


def _labels(ctx, mask, settings):
    if mask is None:
        raise ValueError("Connect a mask to identify islands")
    h, w = ctx.height, ctx.width
    blocks = _blocks(ctx, 14*w*h, scratch=128)
    interior = mask[..., 0] >= settings['Threshold']
    parent = np.arange(w*h+1, dtype=np.uint32)
    ids = np.zeros((h, w), np.uint32)
    # First collapse horizontal runs. Adjacent runs across tile boundaries meet
    # in the same union table as all vertical and optional diagonal neighbors.
    tile = 1
    for region in blocks:
        tile = max(tile, *(a.stop-a.start for a in region))
        seed = parent[1:].reshape(h, w)[region]
        active = interior[region]
        start = active.copy()
        start[:, 1:] &= ~active[:, :-1]
        ids[region] = np.maximum.accumulate(np.where(start, seed, np.uint32(0)), axis=1)*active
    for y in range(0, h, tile):
        for x in range(0, w, tile):
            rows = np.arange(y, min(y+tile, h))
            cols = np.arange(x, min(x+tile, w))
            local = ids[rows[:, None], cols]
            wrap = settings['Repeat']
            for dx, dy in ((1, 0), (0, 1), (-1, 1), (1, 1)):
                if dx and dy and settings['Connectivity'] != 'EIGHT':
                    continue
                neighbor = ids[_bound(rows+dy, h, wrap)[:, None], _bound(cols+dx, w, wrap)]
                _join(parent, local, neighbor)
    # Avoid a large gather or a chain dependent on the block traversal order.
    for y in range(0, h, tile):
        for x in range(0, w, tile):
            local = ids[y:y+tile, x:x+tile]
            local[:] = _roots(parent, local)
    return ids[..., None]


_CONNECT = {'Connectivity': ('FOUR', 'EIGHT'), 'Repeat': True, 'Threshold': param(.5, 0., 1.)}


@operation('COMPONENTS', 'Connected Components', 'Regions', inputs={'Mask': ('MASK', None)},
           outputs={'ID': 'ID'}, params=_CONNECT, description="Assign a stable integer to each connected island")
def components(ctx, data, settings):
    return {'ID': _labels(ctx, data['Mask'], settings)}


@operation('FLOOD_FILL', 'Flood Fill', 'Regions', inputs={'Mask': ('MASK', None)},
           outputs={'ID': 'ID', 'Mask': 'MASK'},
           params={**_CONNECT, 'SeedX': param(.5, 0., 1.), 'SeedY': param(.5, 0., 1.)},
           description="Label islands and select the connected region under a UV seed")
def flood(ctx, data, settings):
    ids = _labels(ctx, data['Mask'], settings)
    y = min(ctx.height-1, int(settings['SeedY']*ctx.height))
    x = min(ctx.width-1, int(settings['SeedX']*ctx.width))
    seed = ids[y, x, 0]
    return {'ID': ids, 'Mask': ((ids == seed) & (seed != 0)).astype(np.float32)}


def _random(ids, seed):
    # Integer mixer. Evaluate each ID independently so inserting a lower island
    # does not change the colors or directions of surviving islands.
    x = ids.astype(np.uint32) ^ np.uint32(seed & 0xFFFFFFFF)
    x ^= x >> 16
    x *= np.uint32(0x7feb352d)
    x ^= x >> 15
    x *= np.uint32(0x846ca68b)
    x ^= x >> 16
    return ((x >> 8).astype(np.float32) / 16777216.) * (ids != 0)


_ID = {'ID': ('ID', None)}
_SEED = {'Seed': param(0, 0, 16777215)}


def _ids(ctx, data, per_pixel):
    value = data.get('ID')
    if value is None:
        raise ValueError("Connect integer island IDs from Connected Components or Flood Fill")
    _check(ctx, ctx.width*ctx.height*per_pixel)
    return value[..., 0]


@operation('ISLAND_RANDOM', 'Random per Island', 'Regions', inputs=_ID, outputs={'Value': 'SCALAR'},
           params=_SEED, description="Generate deterministic grayscale values from region IDs")
def island_random(ctx, data, settings):
    ids = _ids(ctx, data, 24)
    return {'Value': _random(ids, ctx.seed + settings['Seed'])[..., None]}


def _axis(groups, n, axis, length, repeat):
    # Cut the coordinate circle inside its largest empty gap. Bounding boxes
    # crossing an edge then have a continuous local coordinate system.
    if repeat:
        order = np.lexsort((axis, groups))
        position, group = axis[order], groups[order]
        starts = np.nonzero(np.r_[True, np.diff(group) != 0])[0]
        ends = np.r_[starts[1:] - 1, len(order)-1]
        gaps = position - np.roll(position, 1)
        gaps[starts] = position[starts] + length-position[ends]
        biggest = np.maximum.reduceat(gaps, starts)
        first = np.minimum.reduceat(np.where(gaps == biggest[group], position, length), starts)
        axis = np.where(axis < first[groups], axis+length, axis)
    start, stop = np.full(n, 2*length), np.zeros(n, dtype=np.int64)
    np.minimum.at(start, groups, axis)
    np.maximum.at(stop, groups, axis)
    mean = np.bincount(groups, axis)/np.bincount(groups)
    return axis, start, stop+1, mean+.5


def _region_graph(code):
    def run(ctx, data, settings):
        ids = _ids(ctx, data, 272)
        labels, groups = np.unique(ids.ravel(), return_inverse=True)
        groups = groups.ravel()
        n = len(labels)
        coords = np.arange(ids.size)
        x = _axis(groups, n, coords % ctx.width, ctx.width, settings['Repeat'])
        y = _axis(groups, n, coords // ctx.width, ctx.height, settings['Repeat'])
        if code == 'ISLAND_GRADIENT':
            dx = (x[0]+.5-x[1][groups])/(x[2]-x[1])[groups]-.5
            dy = (y[0]+.5-y[1][groups])/(y[2]-y[1])[groups]-.5
            angle = radians(settings['Angle']) + settings['Variation'] * _random(labels, ctx.seed+settings['Seed'])*np.pi*2
            c, s = np.cos(angle), np.sin(angle)
            grad = .5 + (dx*c[groups]+dy*s[groups])/(np.abs(c)+np.abs(s))[groups]
            value = grad.astype(np.float32).reshape(ids.shape)
            value[ids == 0] = 0
            return {'Value': value[..., None]}

        def vector(index):
            result = np.zeros((*ids.shape, 3), np.float32)
            for i, (axis, length) in enumerate(((x, ctx.width), (y, ctx.height))):
                value = axis[index] / length
                if index == 3:
                    value %= 1.
                result[..., i] = value[groups].reshape(ids.shape)
            result[ids == 0] = 0
            return result
        if code == 'ISLAND_CENTROID':
            return {'Center': vector(3)}
        lo, hi = vector(1), vector(2)
        return {'Min': lo, 'Max': hi, 'Size': hi-lo}
    return run


for _code, _title, _outputs, _params, _description in (
        ('ISLAND_BOUNDS', 'Island Bounding Box', {'Min': 'VECTOR', 'Max': 'VECTOR', 'Size': 'VECTOR'}, {},
         "Find the smallest rectangular UV extent of each region"),
        ('ISLAND_CENTROID', 'Island Centroid', {'Center': 'VECTOR'}, {},
         "Return the average pixel center of each island"),
        ('ISLAND_GRADIENT', 'Island Gradient', {'Value': 'SCALAR'},
         {**_SEED, 'Angle': _ANGLE, 'Variation': param(0., 0., 1.)}, "Orient a gradient inside each local box")):
    operation(_code, _title, 'Regions', inputs=_ID, outputs=_outputs, params={'Repeat': True, **_params},
              description=_description)(_region_graph(_code))


@operation('ISLAND_COLOR', 'Island Color', 'Regions', inputs={**_ID, 'Color': ('COLOR', None)},
           outputs={'Color': 'COLOR'}, params=_SEED,
           description="Average the connected color per island or generate a random color when absent")
def island_color(ctx, data, settings):
    ids = _ids(ctx, data, 96)
    source = data.get('Color')
    if source is None:
        seed = ctx.seed + settings['Seed']
        field = np.stack([_random(ids, seed+i*37) for i in range(3)] + [(ids > 0).astype(np.float32)], axis=-1)
    else:
        _, groups, count = np.unique(ids.ravel(), return_inverse=True, return_counts=True)
        groups = groups.ravel()
        field = np.empty_like(source)
        for i in range(4):
            value = np.bincount(groups, source[..., i].ravel())/count
            field[..., i] = value[groups].reshape(ids.shape)
        field[ids == 0] = 0
    return {'Color': field}


def _normalize(value):
    norm = np.linalg.norm(value, axis=-1, keepdims=True)
    if np.any(norm < 1e-8):
        raise ValueError("A tangent normal needs a nonzero direction")
    return value / norm


def _normal(value, directx=False):
    v = value*2-1
    if directx:
        v[..., 1] *= -1
    return _normalize(v)


def _encode(n, directx=False):
    result = n*.5+.5
    if directx:
        result[..., 1] = 1-result[..., 1]
    return result


_FLAT = ('NORMAL', (.5, .5, 1.))
_FORMAT = {'Format': ('OPENGL', 'DIRECTX')}
_HEIGHT = {'Height': ('HEIGHT', 0.)}
_UNITS = {'Strength': _STRENGTH, 'Units': ('PIXELS', 'METERS')}


def _scale(ctx, settings):
    return settings['Strength'] * (ctx.width/ctx.size if settings['Units'] == 'METERS' else 1.)


@operation('HEIGHT_NORMAL', 'Height to Normal', 'Surface', inputs=_HEIGHT, outputs={'Normal': 'NORMAL'},
           params={**_UNITS, **_FORMAT}, description="Convert slopes to normalized tangent-space directions")
def height_normal(ctx, data, settings):
    blocks = _blocks(ctx, ctx.width*ctx.height*12)
    out = np.empty((ctx.height, ctx.width, 3), np.float32)
    scale = _scale(ctx, settings)
    for region in blocks:
        x, y = _gradient(data['Height'], region, ctx.wrap)
        normal = np.concatenate((-scale*x, -scale*y, np.ones_like(x)), axis=2)
        out[region] = _encode(_normalize(normal), settings['Format'] == 'DIRECTX')
    return {'Normal': out}


@operation('NORMAL_BLEND', 'Normal Blend', 'Surface',
           inputs={'Base': _FLAT, 'Detail': _FLAT, 'Mask': ('MASK', 1.)}, outputs={'Normal': 'NORMAL'},
           params={**_FORMAT, 'Strength': param(1., 0., 1.)},
           description="Reorient the detail normal on the base tangent surface")
def normal_blend(ctx, data, settings):
    blocks = _blocks(ctx, ctx.width*ctx.height*12)
    out = np.empty((ctx.height, ctx.width, 3), np.float32)
    dx = settings['Format'] == 'DIRECTX'
    for region in blocks:
        base = _normal(data['Base'][region], dx)
        detail = _normal(data['Detail'][region], dx)
        mask = np.clip(data['Mask'][region]*settings['Strength'], 0, 1)
        # Reoriented normal mapping. At the singular south pole choose a half-turn about X.
        t = base.copy()
        t[..., 2] += 1
        u = detail.copy()
        u[..., :2] *= -1
        mixed = t*(np.sum(t*u, axis=-1, keepdims=True) / np.maximum(t[..., 2:], 1e-7))-u
        pole = t[..., 2] < 1e-7
        mixed[pole] = detail[pole]*(1., -1., -1.)
        out[region] = _encode(_normalize(base*(1-mask)+mixed*mask), dx)
    return {'Normal': out}


@operation('CURVATURE', 'Normal to Curvature', 'Surface', inputs={'Normal': _FLAT},
           outputs={'Curvature': 'MASK'}, params={**_FORMAT, 'Strength': _STRENGTH},
           description="Estimate convex and concave curvature from tangent normal differences")
def curvature(ctx, data, settings):
    blocks = _blocks(ctx, ctx.width*ctx.height*4, halo=1)
    out = np.empty((ctx.height, ctx.width, 1), np.float32)
    for region in blocks:
        pad = _normal(_pad(data['Normal'], region, 1, ctx.wrap), settings['Format'] == 'DIRECTX')
        divergence = (pad[1:-1, 2:, 0] - pad[1:-1, :-2, 0] + pad[2:, 1:-1, 1] - pad[:-2, 1:-1, 1])
        out[region][..., 0] = np.clip(.5 + .25*settings['Strength']*divergence, 0., 1.)
    return {'Curvature': out}


@operation('HEIGHT_AO', 'Height AO (Approximate)', 'Surface', inputs=_HEIGHT,
           outputs={'AO': 'MASK'}, params={**_UNITS, 'Radius': param(8, 1, 128, unit='px')},
           description="Approximate visibility along eight height-field horizons without mesh rays")
def height_ao(ctx, data, settings):
    blocks = _blocks(ctx, data['Height'].nbytes)
    out = np.empty_like(data['Height'])
    radius = int(settings['Radius'])
    steps = sorted({1 << i for i in range(radius.bit_length())} | {radius})
    scale = _scale(ctx, settings)
    for region in blocks:
        center = data['Height'][region]
        x, y = _grid(region)
        visibility = np.ones_like(center)
        for dx, dy in ((1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1)):
            horizon = np.zeros_like(center)
            length = (dx*dx + dy*dy)**.5
            for d in steps:
                cols = _bound(x.astype(np.int32)+dx*d, ctx.width, ctx.wrap)
                rows = _bound(y.astype(np.int32)+dy*d, ctx.height, ctx.wrap)
                slope = (data['Height'][rows, cols] - center)*(scale/(d*length))
                np.maximum(horizon, slope, out=horizon)
            visibility -= .125*horizon/np.hypot(1., horizon)
        out[region] = np.maximum(0., visibility)
    return {'AO': out}


@operation('CAVITY', 'Height Cavity (Approximate)', 'Surface', inputs=_HEIGHT,
           outputs={'Cavity': 'MASK'}, params={**_UNITS, 'Radius': param(4, 1, 32, unit='px')},
           description="Estimate local depressions from height contrast without mesh rays")
def cavity(ctx, data, settings):
    radius = int(settings['Radius'])
    blocks = _blocks(ctx, data['Height'].nbytes, halo=radius)
    out = np.empty_like(data['Height'])
    for region in blocks:
        mean = _gaussian(data['Height'], region, radius, ctx.wrap)
        out[region] = np.clip((mean-data['Height'][region])*_scale(ctx, settings), 0., 1.)
    return {'Cavity': out}


_CHANNELS = {
    'Color': ('COLOR', (.8, .8, .8, 1.)), 'Metallic': ('MASK', (0.,)), 'Roughness': ('MASK', (.5,)),
    'Height': ('HEIGHT', (0.,)), 'Normal': _FLAT, 'AO': ('MASK', (1.,)), 'Opacity': ('MASK', (1.,)),
    'Emission': ('COLOR', (0., 0., 0., 1.)),
}
_OPTIONAL = {key: (kind, None) for key, (kind, _) in _CHANNELS.items()}
_MATERIAL = ('MATERIAL', None)
_BUNDLE = {'Material': 'MATERIAL'}


def _material(data, name='Material'):
    if not data.get(name):
        raise ValueError(f"Connect a material bundle to {name}")
    return data[name]


def _channels(data):
    return {key.lower(): data[key] for key in _OPTIONAL if data.get(key) is not None}


@operation('BUNDLE', 'Bundle Material', 'Material', inputs=_OPTIONAL, outputs=_BUNDLE,
           description="Collect only the connected material channels into a single output")
def bundle(ctx, data, settings):
    result = _channels(data)
    if not result:
        raise ValueError("Connect at least one channel")
    return {'Material': result}


def _constant(ctx, value):
    return np.broadcast_to(np.array(value, dtype=np.float32), (ctx.height, ctx.width, len(value)))


@operation('UNPACK', 'Unpack Material', 'Material', inputs={'Material': _MATERIAL},
           outputs={key: entry[0] for key, entry in _CHANNELS.items()},
           description="Read individual channels, using neutral values for absent fields")
def unpack(ctx, data, settings):
    material = _material(data)
    return {key: material.get(key.lower(), _constant(ctx, default)) for key, (_, default) in _CHANNELS.items()}


@operation('OVERRIDE', 'Override Channels', 'Material', inputs={'Material': _MATERIAL, **_OPTIONAL},
           outputs=_BUNDLE, description="Replace only the connected inputs and keep all other channels")
def override(ctx, data, settings):
    return {'Material': _material(data) | _channels(data)}


@operation('HEIGHT_BLEND', 'Height Blend', 'Material', outputs=_BUNDLE,
           inputs={'Base': _MATERIAL, 'Top': _MATERIAL, 'Mask': ('MASK', .5)},
           params={'Influence': param(1., 0., 64.), 'Bias': param(0., -1., 1.)},
           description="Bias a material crossfade toward higher features without dropping single-sided channels")
def height_blend(ctx, data, settings):
    base, top = _material(data, 'Base'), _material(data, 'Top')
    shared = base.keys() & top.keys()
    result = base | top
    blocks = _blocks(ctx, sum(base[k].nbytes for k in shared))
    result.update({k: np.empty_like(base[k]) for k in shared})
    for region in blocks:
        mask = np.clip(data['Mask'][region], 0, 1)
        if 'height' in shared:
            difference = top['height'][region] - base['height'][region] + settings['Bias']
            # Keep full masks at exactly 0 and 1 while admitting raised details near the transition.
            mask = np.clip(mask + mask*(1-mask)*difference*settings['Influence'], 0, 1)
        for name in shared:
            value = base[name][region]*(1-mask)+top[name][region]*mask
            if name == 'normal':
                value = _encode(_normal(value))
            result[name][region] = value
    return {'Material': result}


@operation('WEATHER', 'Weather Material', 'Material', outputs=_BUNDLE,
           inputs={'Material': _MATERIAL, 'Mask': ('MASK', 1.), 'Tint': ('COLOR', (.14, .065, .018, 1.))},
           params={'Strength': param(.5, 0., 1.), 'Roughness': param(.78, 0., 1.), 'Metallic': param(0., 0., 1.)},
           description="Tint exposed areas and adjust existing roughness and metallic channels")
def weather(ctx, data, settings):
    material = _material(data)
    affected = {'color', 'roughness', 'metallic'} & material.keys()
    blocks = _blocks(ctx, sum(material[k].nbytes for k in affected))
    result = material | {k: np.empty_like(material[k]) for k in affected}
    for region in blocks:
        weight = np.clip(data['Mask'][region]*settings['Strength']*data['Tint'][region][..., 3:], 0, 1)
        for name in affected:
            src = material[name][region]
            value = data['Tint'][region] if name == 'color' else settings[name.title()]
            result[name][region] = src + weight*(value-src)
            if name == 'color':
                result[name][region][..., 3] = src[..., 3]
    return {'Material': result}


@operation('MASK_COMBINE', 'Combine Masks', 'Material', outputs={'Mask': 'MASK'},
           inputs={'A': ('MASK', 0.), 'B': ('MASK', 1.)},
           params={'Mode': ('MULTIPLY', 'MAX', 'MIN', 'UNION', 'SUBTRACT', 'DIFFERENCE'),
                   'Opacity': param(1., 0., 1.)}, description="Apply a mask operation with adjustable opacity")
def mask_combine(ctx, data, settings):
    blocks = _blocks(ctx, data['A'].nbytes)
    out = np.empty_like(data['A'])
    fn = {'MULTIPLY': np.multiply, 'MAX': np.maximum, 'MIN': np.minimum, 'UNION': lambda a, b: a+b-a*b,
          'SUBTRACT': np.subtract, 'DIFFERENCE': lambda a, b: np.abs(a-b)}[settings['Mode']]
    for region in blocks:
        a, b = data['A'][region], data['B'][region]
        out[region] = np.clip(a+settings['Opacity']*(fn(a, b)-a), 0, 1)
    return {'Mask': out}


@operation('PACK_ORM', 'Pack ORM', 'Material', outputs={'Color': 'COLOR'},
           inputs={'Material': _MATERIAL, 'AO': ('MASK', None), 'Roughness': ('MASK', None),
                   'Metallic': ('MASK', None)},
           description="Pack occlusion, roughness and metallic into linear RGB data with full alpha")
def pack_orm(ctx, data, settings):
    material = data.get('Material') or {}
    _check(ctx, 16*ctx.width*ctx.height)
    out = np.ones((ctx.height, ctx.width, 4), np.float32)
    for i, name in enumerate(('AO', 'Roughness', 'Metallic')):
        value = data.get(name)
        if value is None:
            value = material.get(name.lower())
        out[..., i:i+1] = _CHANNELS[name][1][0] if value is None else np.clip(value, 0, 1)
    return {'Color': out}
