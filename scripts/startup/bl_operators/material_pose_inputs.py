# SPDX-License-Identifier: GPL-2.0-or-later
"""Pose masks from edge length changes relative to a captured rest pose."""

import bpy
import numpy as np

from .material_wear_inputs import topology


# UV layouts can be shared across layers. Limit the retained triangle and weight maps to 64 MiB.
layouts = {}
_LAYOUT_BYTES = 64 << 20


KINDS = [
    ('POSE_FOLD', "Pose Wrinkles", "Highlight compression relative to a rest pose"),
    ('POSE_STRETCH', "Pose Stretch", "Highlight extension relative to a rest pose"),
]
NAMES = {kind for kind, *_ in KINDS}


def project(mesh, slots, size, tile, layout, values, rgba):
    """Reuse triangle ownership and barycentric coordinates on a stable UV layout."""
    from . import paint_maps
    from .material_integrations import read
    required = size*size*12
    if required > _LAYOUT_BYTES:
        return None
    key = layout, tile
    if key not in layouts:
        resident = sum(entry[0].size*12 for entry in layouts.values())
        while layouts and resident+required > _LAYOUT_BYTES:
            resident -= layouts.pop(next(iter(layouts)))[0].size*12
        owner = np.full((size, size), -1, np.int32)
        coords = np.zeros((size, size, 2), np.float32)
        for y, x, tri, weights in paint_maps.fragments(mesh, slots, size, tile):
            owner[y, x] = tri.index
            coords[y, x] = weights[:, 1:]
        layouts[key] = owner, coords
    owner, coords = layouts[key]
    indices = read(mesh.loop_triangles, 'vertices', 3, np.int32)
    count = 0
    for start in range(0, size, 64):
        rows = slice(start, start+64)
        valid = owner[rows] >= 0
        count += int(valid.sum())
        a, b, c = values[indices[owner[rows][valid]]].T
        u, v = coords[rows][valid].T
        rgba[rows][valid, :3] = 1.
        rgba[rows][valid, 3] = a + u*(b-a) + v*(c-a)
    return count


def evaluated(obj, graph=None):
    if graph is None:
        graph = bpy.context.view_layer.depsgraph
    mesh = obj.evaluated_get(graph).data
    if not mesh or topology(obj.data) != topology(mesh):
        raise ValueError("Keep the original vertex and edge order for pose inputs")
    return mesh


def lengths(mesh):
    from .material_integrations import read
    points = read(mesh.vertices, 'co', 3)
    edges = read(mesh.edges, 'vertices', 2, np.int32)
    values = np.linalg.norm(points[edges[:, 1]]-points[edges[:, 0]], axis=1)
    if not np.isfinite(values).all():
        raise ValueError("Use finite pose coordinates")
    return edges, values


def capture(obj, data):
    mesh = evaluated(obj)
    if data['reference'] == 'MESH':
        mesh = obj.data
    _, rest = lengths(mesh)
    if not (rest > 1e-8).any():
        raise ValueError("Start from a rest pose with nonzero edge lengths")
    data['frame'] = bpy.context.scene.frame_current
    data['topology'] = topology(mesh)
    return rest


def values(obj, layer, data, graph):
    mesh = evaluated(obj, graph)
    if data['topology'] != topology(mesh) or 'gu_rest_length' not in layer:
        raise ValueError("Restore the topology used for the rest pose")
    edges, current = lengths(mesh)
    rest = np.asarray(layer['gu_rest_length'], np.float32)
    if current.shape != rest.shape:
        raise ValueError("Restore the pose's rest lengths")
    delta = np.divide(current-rest, rest, out=np.zeros_like(current), where=rest > 1e-8)
    if data['kind'] == 'POSE_FOLD':
        delta *= -1.
    # Peak local change keeps narrow folds. A rigid transform leaves all lengths unchanged.
    result = np.zeros(len(mesh.vertices), np.float32)
    np.maximum.at(result, edges[:, 0], delta)
    np.maximum.at(result, edges[:, 1], delta)
    return result * (100./data['full_strain'])
