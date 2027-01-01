# SPDX-License-Identifier: GPL-2.0-or-later
"""Read the garment fitter's panel offsets, UVs and sewn runs without advancing cloth."""
from collections import defaultdict
import heapq
import math

import numpy as np


KINDS = [
    ('SEAM', "Seam Distance", "Fade across the original panel from its sewn edge"),
    ('PANEL', "Garment Panel ID", "Select one garment panel by its one-based ID"),
    ('GRAIN', "Grain Direction", "Align grain to the warp or weft of the flat Pattern UVs"),
    ('STITCH', "Stitch Path", "Match stitches across corresponding sewn edges"),
]
NAMES = {key for key, *_ in KINDS}


def distances(neighbors, initial):
    distance = np.full(len(neighbors), np.inf)
    source = np.full(len(neighbors), -1, np.int32)
    queue = []
    for i in initial:
        distance[i] = 0.
        source[i] = i
        heapq.heappush(queue, (0., i))
    while queue:
        value, i = heapq.heappop(queue)
        if value > distance[i]:
            continue
        for other, cost in neighbors[i]:
            d = value + cost
            if d < distance[other]:
                distance[other], source[other] = d, source[i]
                heapq.heappush(queue, (d, other))
    return distance, source


def values(obj, data):
    from .garment import topology
    mesh = obj.data
    n = len(mesh.vertices)
    offsets = list(obj.get('_panel_offsets', ()))
    if not offsets or offsets[0] != 0 or offsets[-1] >= n or obj.get('_fitting_topology') != repr(topology(obj)):
        raise ValueError("Restore the fitted garment topology or refit the panels")
    panel = np.searchsorted(offsets, np.arange(n), side='right')
    if data['kind'] == 'PANEL' and data['panel'] > panel.max():
        raise ValueError(f"Choose a panel ID from 1 to {panel.max()}")
    fields = np.zeros((n, 5), np.float32)
    fields[:, 0] = panel
    if data['kind'] == 'PANEL':
        return fields
    uv = mesh.uv_layers.get("Pattern")
    if not uv:
        raise ValueError("Restore the garment's Pattern UVs")
    for loop in mesh.loops:
        fields[loop.vertex_index, 3:] = uv.uv[loop.index].vector
    if data['kind'] == 'GRAIN':
        return fields
    seam = mesh.attributes.get('garment_seam')
    rest = mesh.attributes.get('garment_rest')
    if not seam or seam.domain != 'EDGE' or not rest or rest.domain != 'POINT':
        raise ValueError("Refit with stitching enabled to restore garment_seam and garment_rest")
    coords = np.empty((n, 3), np.float32)
    rest.data.foreach_get('vector', coords.ravel())
    neighbors = [[] for _ in range(n)]
    runs = [[] for _ in range(n)]
    used = set()
    for edge in mesh.edges:
        i, j = edge.vertices
        if edge.is_loose:
            # A sewing spring has zero length for the stitch phase, even before draping.
            runs[i].append((j, 0.))
            runs[j].append((i, 0.))
            continue
        cost = float(np.linalg.norm(coords[i]-coords[j]))
        neighbors[i].append((j, cost))
        neighbors[j].append((i, cost))
        if seam.data[edge.index].value:
            used.update((i, j))
            runs[i].append((j, cost))
            runs[j].append((i, cost))
    if not used:
        raise ValueError("Pair garment edges and enable stitching before linking the seam")
    d, closest = distances(neighbors, used)
    phase = np.zeros(n)
    remaining = set(used)
    while remaining:
        start = min(remaining, key=lambda i: (sum(cost > 0 for _, cost in runs[i]), i))
        arc, _ = distances(runs, [start])
        active = np.isfinite(arc)
        phase[active] = arc[active]
        remaining.difference_update(np.flatnonzero(active))
    fields[:, 1] = np.where(closest >= 0, d, 1.e8)
    fields[:, 2] = phase[np.maximum(closest, 0)]
    return fields


def mask(data, fields):
    panel, distance, arc, u, v = fields.T
    mode = data['kind']
    if mode == 'PANEL':
        return (np.rint(panel) == data['panel']).astype(np.float32)
    if mode == 'GRAIN':
        t = u*math.cos(data['angle']) + v*math.sin(data['angle'])
        return .5 + .5*np.cos(math.tau*t/data['pitch'])
    signal = np.clip(1.-distance/data['trim_width'], 0., 1.)
    if mode == 'STITCH':
        signal *= np.clip((.37-np.abs((arc/data['pitch']+.5) % 1.-.5))*16., 0., 1.)
    return signal
