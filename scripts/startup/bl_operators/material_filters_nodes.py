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
