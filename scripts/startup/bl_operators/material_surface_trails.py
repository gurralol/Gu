# SPDX-License-Identifier: GPL-2.0-or-later
"""Bounded deterministic surface particles. The overlay and final raster share the same integrator."""
import math

import numpy as np
from mathutils import Vector

from . import material_surface_paths as paths
from .material_surface_mesh import components


KINDS = [
    ('RAIN', "Rain", "A cluster of fine parallel streaks"),
    ('DRIP', "Drips", "Wandering runoff with rounded drops"),
    ('CRACK', "Cracks", "Jagged radial fractures"),
    ('IMPACT', "Impact Scatter", "Short radial traces with scattered endpoints"),
]


def integrate(surface, handles, options):
    total = options['particles']*options['steps']*len(handles)
    if total > 8192:
        raise ValueError("Reduce points, particles or steps to at most 8,192 particle steps")
    if not handles:
        raise ValueError("Place a particle source")
    mode = options['trail']
    if np.linalg.norm(options['field']) < 1e-8:
        raise ValueError("Choose a nonzero World Field direction")
    field = paths.unit(options['field'])
    length = options['travel']
    jitter = options['turbulence']
    rng = np.random.default_rng(options['seed'])
    result = []
    for handle in handles:
        hit = paths.anchor(surface, handle)
        if not hasattr(surface, 'trail_components'):
            surface.trail_components = {}
        if hit['face'] not in surface.trail_components:
            connected = components(surface.mesh, surface.visible, hit['face'], 'ELEMENT')
            surface.trail_components.update(dict.fromkeys(connected, connected))
        allowed = surface.trail_components[hit['face']]
        origin = np.asarray(hit['point'])
        up = np.asarray(hit['normal'])
        downhill = field - (field @ up)*up
        axis = paths.unit(downhill) if np.linalg.norm(downhill) > 1e-6 else paths.frame(up)[0]
        across = np.cross(up, axis)
        for particle in range(options['particles']):
            distance = length*rng.uniform(.48, 1.)
            step = distance/options['steps']
            if mode in {'CRACK', 'IMPACT'}:
                angle = math.tau*(particle+rng.uniform(-.35, .35))/options['particles']
                direction = math.cos(angle)*axis + math.sin(angle)*across
                point = origin.copy()
                if mode == 'IMPACT':
                    step *= .75
            else:
                point = origin + across*rng.uniform(-.22, .22)*length
                direction = axis.copy()
            normal = up.copy()
            points = []
            for index in range(options['steps']+1):
                hit_point, face, tri, gap = surface.bvh.find_nearest(Vector(point))
                if hit_point is None or gap > step*.7 or surface.triangles[tri].polygon_index not in allowed:
                    break
                if normal @ face < .25:
                    break
                normal = np.asarray(face)
                pos = np.asarray(hit_point)
                if points and np.linalg.norm(pos-points[-1]) < step*.42:
                    break
                points.append(pos)
                if mode in {'RAIN', 'DRIP'}:
                    direction = direction*.77 + field*.23
                tangent = direction - (direction @ normal)*normal
                if np.linalg.norm(tangent) < 1e-7:
                    break
                tangent = paths.unit(tangent)
                force = {'RAIN': .1, 'DRIP': .47, 'CRACK': 2.2, 'IMPACT': .65}[mode]
                turn = rng.uniform(-1., 1.)*force*jitter
                direction = math.cos(turn)*tangent+math.sin(turn)*np.cross(normal, tangent)
                point = pos+step*direction
            if len(points) > 1:
                result.append(np.asarray(points))
    if not result:
        raise ValueError("Move the emitter away from the boundary or adjust the field")
    return result


def paint(surface, stack, tile, handles, options):
    mode = options['trail']
    out = np.zeros((stack.resolution, stack.resolution), np.float32)
    width = options['width']
    for path in integrate(surface, handles, options):
        length = np.r_[0., np.linalg.norm(np.diff(path, axis=0), axis=1).cumsum()]
        opts = dict(width=width*(.36 if mode == 'RAIN' else .58), cap='ROUND', closed=False,
                    profile='CONSTANT', spacing=1., taper=.64 if mode == 'CRACK' else .22, stripe=False)
        ribbon = paths.ribbons(surface, path, length, stack, tile, opts)
        if mode == 'IMPACT':
            ribbon *= .18
        np.maximum(out, ribbon, out=out)
        if mode in {'DRIP', 'IMPACT'}:
            point = path[-1]
            r = width*.57
            normal = surface.bvh.find_nearest(Vector(point))[1]
            for y, x, pos, face, tri in paths.fragments(surface, stack, tile, (point-r, point+r)):
                if face @ normal > .3:
                    ink = np.clip((1.-np.linalg.norm(pos-point, axis=1)/r)*6., 0., 1.)
                    out[y, x] = np.maximum(out[y, x], ink)
    return {'coverage': out}
