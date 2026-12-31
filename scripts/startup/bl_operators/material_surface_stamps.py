# SPDX-License-Identifier: GPL-2.0-or-later
"""Material marks in a local surface frame. Each profile drives all authored channels."""
import math

import numpy as np

from . import material_surface_paths as paths
from .material_surface_clone import tangent_frame


STAMPS = [
    ('BOLT', "Bolt", "Slotted steel head with a recessed ring"),
    ('SCAR', "Scar", "An irregular groove with a raised rim"),
    ('SEAM', "Seam", "A stitched ridge between two fabric panels"),
    ('PANEL', "Panel", "Inset panel with a rolled metal edge"),
]


def ramp(d):
    return np.clip(d, 0., 1.)


def profile(kind, x, y):
    if kind == 'BOLT':
        r = np.hypot(x, y)
        slot = ramp((.095-np.abs(y))*34.)*ramp((.55-np.abs(x))*28.)
        head = ramp((.76-r)*9.)
        height = head*(.94-.24*r**2-.59*slot) - .22*ramp((.95-r)*14.)*(1-head)
        return ramp((1-r)*16.), height, .88, .31+.29*slot, .9
    if kind == 'SCAR':
        d = np.abs(y-.07*np.sin(9*x)-.045*np.sin(17*x)) / np.maximum(.15, 1.-x*x)
        rim = np.exp(-((d-.18)*12)**2)
        return ramp((.45-d)*7.)*ramp((1-np.abs(x))*12.), .35*rim-np.exp(-(d*9.)**2), .4+.4*rim, .61, 0.
    if kind == 'SEAM':
        d = np.abs(y)
        stitch = ramp((.11-np.abs(d-.25))*16.) * ramp((.34-np.abs((x*4+.5) % 1.-.5))*10.)
        return (ramp((.56-d)*12.)*ramp((1-np.abs(x))*20.),
                .17+.52*stitch-.5*np.exp(-(y*14.)**2), .54+.43*stitch, .8-.2*stitch, 0.)
    r = np.hypot(np.maximum(np.abs(x)-.85, 0.), np.maximum(np.abs(y)-.63, 0.)) + np.minimum(
        np.maximum(np.abs(x)-.85, np.abs(y)-.63), 0.)
    trim = np.exp(-((r+.025)*16.)**2)
    return ramp((.15-r)*15.), .38*trim-.42*ramp(-r*12.), .46+.35*trim, .42-.18*trim, .62


def blank(size):
    shape = (size, size)
    fields = {role: np.zeros(shape, np.float32) for role in ('coverage', 'roughness', 'metallic', 'height')}
    fields['color'] = np.zeros((*shape, 3), np.float32)
    fields['normal'] = np.empty((*shape, 3), np.float32)
    fields['normal'][:] = (.5, .5, 1.)
    fields['signal'] = np.ones(shape, np.float32)
    return fields


def paint(surface, stack, tile, handles, options):
    if not handles:
        raise ValueError("Place at least one mark")
    fields = blank(stack.resolution)
    radius = options['width']*.5
    kind = options['mark']
    tint = np.array(options['tint'])
    for handle in handles:
        hit = paths.anchor(surface, handle)
        center, normal = np.array(hit['point']), np.array(hit['normal'])
        angle = options['rotation']
        u, v = paths.frame(normal)
        u = math.cos(angle)*u+math.sin(angle)*v
        v = np.cross(normal, u)
        pressure = handle.get('pressure', 1.)
        depth = options['relief'] * (pressure if options['pressure_height'] else 1.)
        extent = radius*1.6
        for row, col, pos, face, tri in paths.fragments(surface, stack, tile, (center-extent, center+extent)):
            if normal @ face <= .15:
                continue
            delta = (pos-center)/radius
            select = (np.abs(delta @ normal) <= .35) & (np.abs(delta) <= 1.6).all(axis=1)
            if not select.any():
                continue
            x, y = delta[select] @ u, delta[select] @ v
            a, height, luminance, roughness, metallic = profile(kind, x, y)
            use = a > 0
            if not use.any():
                continue
            rc = row[select][use], col[select][use]
            fields['coverage'][rc] = a[use]
            fields['height'][rc] = height[use]*depth
            fields['color'][rc] = np.broadcast_to(luminance, x.shape)[use, None]*tint
            fields['roughness'][rc] = np.broadcast_to(roughness, x.shape)[use]
            fields['metallic'][rc] = metallic
            # Differentiate in mark coordinates, then express the slope in this triangle's UV basis.
            x, y = x[use], y[use]
            eps = .01
            dx = (profile(kind, x+eps, y)[1]-profile(kind, x-eps, y)[1])/(2*eps)
            dy = (profile(kind, x, y+eps)[1]-profile(kind, x, y-eps)[1])/(2*eps)
            tbn = tangent_frame(surface, tri)
            gradient = (np.outer(dx, u)+np.outer(dy, v)) @ tbn.T
            direction = -depth*gradient
            direction[:, 2] = 1.
            direction /= np.linalg.norm(direction, axis=1, keepdims=True)
            fields['normal'][rc] = .5+.5*direction
    return fields
