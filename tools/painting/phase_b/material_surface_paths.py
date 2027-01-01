# SPDX-License-Identifier: GPL-2.0-or-later
"""Surface-anchored paths. Sample in world space before rasterizing against the paint UVs."""
import math

import numpy as np
from mathutils import Vector

from . import paint_maps


def unit(v):
    size = np.linalg.norm(v)
    if size < 1e-10:
        raise ValueError("Move consecutive points apart")
    return np.asarray(v) / size


def frame(normal):
    u = unit(np.cross((0, 0, 1) if abs(normal[2]) < .99 else (0, 1, 0), normal))
    return u, np.cross(normal, u)


def position(surface, handle):
    vertices = handle['vertices']
    face = handle['face']
    if face not in surface.visible or not set(vertices) <= set(surface.mesh.polygons[face].vertices):
        raise ValueError("Restore the original topology, material and visible path faces")
    return np.asarray(handle['weights']) @ np.array([surface.coords[i][:] for i in vertices])


def anchor(surface, handle):
    return surface.anchor(surface.bvh.find_nearest(Vector(position(surface, handle))))


def curve(surface, handles, options):
    """Catmull-Rom interpolation with a straight option and an optional dragged tangent."""
    loop = options['closed']
    controls = np.array([position(surface, handle) for handle in handles])
    if len(controls) < 2+loop:
        raise ValueError("Place three points for a loop or two for an open path")
    path = []
    for i in range(len(controls)-1+loop):
        j = (i+1) % len(controls)
        a, b = controls[i], controls[j]
        prev = controls[i-1] if i or loop else a
        after = controls[(j+1) % len(controls)] if j < len(controls)-1 or loop else b

        def tangent(k, auto):
            tip = handles[k].get('tangent')
            return 3*(position(surface, tip)-controls[k]) if tip else auto

        u, v = tangent(i, (b-prev)*.5), tangent(j, (after-a)*.5)
        steps = min(96, max(8, math.ceil(np.linalg.norm(b-a)/options['width']*3)))
        for t in np.arange(steps) / steps:
            p = a + t*(b-a)
            if options['smooth'] or 'tangent' in handles[i] or 'tangent' in handles[j]:
                p = (1-t)**2*((1+2*t)*a + t*u) + t*t*((3-2*t)*b - (1-t)*v)
            point = np.array(surface.bvh.find_nearest(Vector(p))[0])
            if not path or np.linalg.norm(point-path[-1]) > 1e-7:
                path.append(point)
    if len(path) < 2:
        raise ValueError("Move consecutive points apart")
    path.append(controls[0 if loop else -1])
    points = np.asarray(path)
    length = np.r_[0., np.linalg.norm(np.diff(points, axis=0), axis=1).cumsum()]
    return points, length


def stitches(surface, handles, opts):
    path, length = curve(surface, handles, opts)
    total = length[-1]
    loop, step = opts['closed'], opts['spacing']
    if total / step > 8192:
        raise ValueError("Increase stitch spacing to stay within 8,192 stamps")
    n = max(1, round(total / step))
    marks = np.arange(n)*total/n if loop else np.arange(step*.5, total, step)
    if not len(marks):
        marks = [total*.5]
    for along in marks:
        pos = np.array([np.interp(along, length, axis) for axis in path.T])
        point, normal, _, _ = surface.bvh.find_nearest(Vector(pos))
        normal = np.array(normal)
        i = min(len(path)-2, np.searchsorted(length, along, side='right')-1)
        tangent = path[i+1]-path[i]
        side = unit(np.cross(normal, tangent))
        forward = np.cross(side, normal)
        angle = opts['twist']
        forward = math.cos(angle)*forward + math.sin(angle)*side
        side = np.cross(normal, forward)
        taper = 1 if loop else 1 - opts['taper']*abs(2*along/total-1)
        yield np.array(point), forward, side, normal, taper


def fragments(surface, stack, tile, bounds=None):
    """Reject untargeted triangles before interpolating each fragment's world location."""
    mesh = surface.mesh
    slots = {mesh.polygons[i].material_index for i in surface.visible}
    for y, x, tri, weights in paint_maps.fragments(mesh, slots, stack.resolution, tile):
        if tri.polygon_index not in surface.visible:
            continue
        coords = np.array([surface.coords[i][:] for i in tri.vertices])
        if bounds is not None and (np.any(coords.max(0) < bounds[0]) or np.any(coords.min(0) > bounds[1])):
            continue
        normal = np.cross(coords[1]-coords[0], coords[2]-coords[0])
        if np.linalg.norm(normal) < 1e-10:
            continue
        yield y, x, weights @ coords, unit(normal), tri


def paint_stitches(surface, stack, tile, handles, options):
    marks = list(stitches(surface, handles, options))
    width = options['width']
    centers = np.array([m[0] for m in marks])
    bounds = centers.min(0)-2*width, centers.max(0)+2*width
    out = np.zeros((stack.resolution, stack.resolution), np.float32)
    for y, x, pos, face, tri in fragments(surface, stack, tile, bounds):
        candidates = ((centers >= pos.min(0)-2*width) & (centers <= pos.max(0)+2*width)).all(axis=1)
        for i in np.flatnonzero(candidates):
            origin, u, v, normal, taper = marks[i]
            if normal @ face < .05:
                continue
            delta = pos-origin
            active = (np.abs(delta) <= width).all(axis=1)
            if not np.any(active):
                continue
            vector = delta[active] / max(1e-8, width*taper)
            distance = np.hypot(np.maximum(np.abs(vector @ u)-.34, 0.), vector @ v)
            amount = np.clip((.16-distance)*35, 0., 1.) * (np.abs(vector @ normal) <= .25)
            row, col = y[active], x[active]
            out[row, col] = np.maximum(out[row, col], amount)
    return {'coverage': out}


def ribbons(surface, path, length, stack, tile, opts):
    """Sample a swept circular brush, joining each pair of segments with a round arc."""
    radius = opts['width']*.5
    output = np.zeros((stack.resolution, stack.resolution), np.float32)
    total = length[-1]
    loop = opts['closed']
    marks = max(1, round(total / opts['spacing'])) if loop else total / opts['spacing']
    bounds = path.min(0) - 2*radius, path.max(0) + 2*radius
    low = np.minimum(path[:-1], path[1:]) - 2*radius
    high = np.maximum(path[:-1], path[1:]) + 2*radius
    mid = [surface.bvh.find_nearest(Vector((a+b)*.5))[1] for a, b in zip(path, path[1:])]
    for y, x, pos, face, tri in fragments(surface, stack, tile, bounds):
        best = np.full(len(x), np.inf)
        values = np.zeros(len(x), np.float32)
        candidates = np.all((low <= pos.max(0)) & (high >= pos.min(0)), axis=1)
        for i in np.flatnonzero(candidates):
            normal = np.asarray(mid[i])
            if face @ normal <= .05:
                continue
            inside = np.nonzero(((pos >= low[i]) & (pos <= high[i])).all(axis=1))[0]
            if not len(inside):
                continue
            a, b = path[i:i+2]
            span = length[i+1]-length[i]
            if span < 1e-8:
                continue
            direction = (b-a) / span
            delta = pos[inside]-a
            t = delta @ direction
            offset = np.clip(t, 0., span)
            residual = delta-offset[:, None]*direction
            d = np.linalg.norm(residual, axis=1)
            if not loop and opts['cap'] != 'ROUND':
                extension = radius if opts['cap'] == 'SQUARE' else 0.
                # Clip the swept tube, including neighboring subdivisions reaching past an endpoint.
                if length[i] <= radius:
                    past = (pos[inside]-path[0]) @ unit(path[1]-path[0])
                    d[past < -extension] = np.inf
                if total-length[i+1] <= radius:
                    past = (pos[inside]-path[-1]) @ unit(path[-1]-path[-2])
                    d[past > extension] = np.inf
                if extension:
                    edge = ((t < 0) & (i == 0) | (t > span) & (i == len(path)-2)) & np.isfinite(d)
                    d[edge] = np.linalg.norm(delta[edge] - t[edge, None]*direction, axis=1)
            u = (length[i] + offset)/total
            factor = 1.
            if opts['profile'] == 'BELL':
                factor = .35 + .65*np.sin(u*np.pi)
            elif opts['profile'] == 'PULSE':
                factor = .68 + .32*np.cos(u*np.pi*6.)
            if not loop:
                factor *= 1-opts['taper']*np.abs(2*u-1)
            ratio = d / np.maximum(1e-8, radius*factor)
            use = (ratio < best[inside]) & (np.abs(delta @ normal) <= radius*.55)
            amount = np.clip((1-ratio)*18., 0., 1.)
            if opts['stripe']:
                amount *= .65+.35*np.cos((u*marks+opts['phase'])*2*np.pi)
            values[inside[use]] = amount[use]
            best[inside[use]] = ratio[use]
        output[y, x] = np.maximum(output[y, x], values)
    return output


def paint_ribbon(surface, stack, tile, handles, options):
    path, length = curve(surface, handles, options)
    return {'coverage': ribbons(surface, path, length, stack, tile, options)}
