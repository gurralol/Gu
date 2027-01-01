# SPDX-License-Identifier: GPL-2.0-or-later
import numpy as np
from . import paint_maps


def unit(vectors):
    return vectors / np.maximum(np.linalg.norm(vectors, axis=-1, keepdims=True), 1e-12)


def vectors(collection, key):
    array = np.empty((len(collection), 3), np.float32)
    collection.foreach_get(key, array.ravel())
    return array

def _flat_regions(count, a, b):
    """Join coplanar edge neighbors, including the internal diagonals of n-gons."""
    roots = np.arange(count)
    while len(a):
        np.minimum.at(roots, np.maximum(a, b), np.minimum(a, b))
        while not np.array_equal(roots, roots[roots]):
            roots = roots[roots]
        a, b = roots[a], roots[b]
        different = a != b
        a, b = a[different], b[different]
    return roots


class Creases:
    """Signed dihedrals grouped by the connected faces on either side."""

    def __init__(self, mesh, local, triangles):
        # Find pairs of adjacent triangles. Open and non-manifold edges have no
        # unambiguous dihedral. UV seams do not affect geometric connectivity.
        start = triangles.ravel()
        end = np.roll(triangles, -1, axis=1).ravel()
        keys = np.minimum(start, end).astype(np.int64, copy=False) * len(local) + np.maximum(start, end)
        order = np.argsort(keys)
        runs = np.flatnonzero(np.r_[True, np.diff(keys[order]) != 0, True])
        pairs = runs[:-1][np.diff(runs) == 2]
        edge = order[pairs]
        a, b = edge // 3, order[pairs+1] // 3
        del keys, order, runs, pairs

        # A polygon's tessellation never introduces a real crease, even for
        # slightly non-planar quads. Join coplanar neighbors as well.
        polygons = np.empty(len(triangles), np.int32)
        mesh.loop_triangles.foreach_get('polygon_index', polygons)
        points = local[triangles]
        normal = unit(np.cross(points[:, 1]-points[:, 0], points[:, 2]-points[:, 0]))
        delta = normal[a]-normal[b]
        magnitude = .5*np.linalg.norm(delta, axis=1)
        flat = (polygons[a] == polygons[b]) | (magnitude <= 1e-6)
        self.region = _flat_regions(len(triangles), a[flat], b[flat])
        centers = points.mean(axis=1)
        del points, normal, polygons
        sign = np.sign(np.einsum('ij,ij->i', delta, centers[a]-centers[b]))
        keep = ~flat & (sign != 0)
        self.bend = (sign*magnitude)[keep]
        del centers, delta, magnitude, sign, flat
        edge = edge[keep]
        self.endpoints = np.column_stack((start[edge], end[edge]))
        self.origin = local[start[edge]]
        tip = local[end[edge]]
        self.delta = tip - self.origin
        self.inverse = 1 / np.maximum(np.einsum('ij,ij->i', self.delta, self.delta), 1e-30)
        self.lower, self.upper = np.minimum(self.origin, tip), np.maximum(self.origin, tip)

        # Each crease contributes to both sides, even across a UV cut.
        regions = self.region[np.column_stack((a[keep], b[keep])).ravel()]
        self.edges = np.argsort(regions, kind='stable') // 2
        self.offset = np.r_[0, np.cumsum(np.bincount(regions, minlength=len(triangles)))]

    def sample(self, region, points, radius):
        """Keep signed curvature and inward-only cavity independent at overlapping rims."""
        result = np.zeros((len(points), 2))
        edges = self.edges[self.offset[region]:self.offset[region+1]]
        if not len(edges) or radius <= 0:
            return result
        # Cull whole segments outside this raster block before computing distances.
        lo, hi = points.min(axis=0)-radius, points.max(axis=0)+radius
        near = np.all((self.lower[edges] <= hi) & (self.upper[edges] >= lo), axis=1)
        signed, cavity = result.T
        # Track the strongest outward and inward edges separately. At a shared
        # endpoint their footprints overlap on the wall. The outward rim should
        # stay continuous, while cavity still follows the entire inward crease.
        outward = np.full(len(points), -1, np.int32)
        inward = np.full(len(points), -1, np.int32)
        for i in edges[near]:
            delta = points - self.origin[i]
            t = np.clip((delta @ self.delta[i]) * self.inverse[i], 0, 1)
            delta -= t[:, None] * self.delta[i]
            distance = np.sqrt(np.einsum('ij,ij->i', delta, delta))
            value = self.bend[i] * np.maximum(1 - distance/radius, 0)
            if self.bend[i] < 0:
                inward[-value > cavity] = i
                np.maximum(cavity, -value, out=cavity)
            else:
                outward[value > signed] = i
                np.maximum(signed, value, out=signed)
        stronger = cavity > signed
        overlap = stronger & (outward >= 0)
        if overlap.any():
            a, b = self.endpoints[outward[overlap]], self.endpoints[inward[overlap]]
            stronger[overlap] = ~(a[:, :, None] == b[:, None, :]).any(axis=(1, 2))
        np.copyto(signed, -cavity, where=stronger)
        return result


def _geometry_texel_sizes(mesh, size):
    """Keep radius continuous across a polygon even if its UVs form a trapezoid."""
    uv = mesh.uv_layers.active
    if not uv:
        raise ValueError("The mesh needs an active UV map")
    coords = np.empty((len(mesh.loops), 2), np.float32)
    uv.uv.foreach_get('vector', coords.ravel())
    starts = np.empty(len(mesh.polygons), np.int32)
    areas = np.empty(len(starts), np.float32)
    mesh.polygons.foreach_get('loop_start', starts)
    mesh.polygons.foreach_get('area', areas)
    # Shoelace areas of the UV polygons. Close each ring at its first corner.
    x, y = coords.astype(np.float64).T
    previous = np.arange(len(coords)) - 1
    previous[starts] = np.roll(starts, -1) - 1
    uv_areas = .5 * np.abs(np.add.reduceat(x*y[previous] - y*x[previous], starts))
    return np.sqrt(areas / np.maximum(uv_areas, 1e-12)) / size


def geometry_map(mesh, slots, size, mode, radius=paint_maps.CREASE_RADIUS, tile=1001):
    """Rasterize the same edge field for a generator directly on the paint mesh."""
    if mode not in paint_maps.CREASE_ROLES:
        raise ValueError("Choose Curvature or Cavity")
    if not mesh.loop_triangles:
        raise ValueError("The mesh needs faces for a geometry mask")
    radii = _geometry_texel_sizes(mesh, size) * radius
    local = vectors(mesh.vertices, 'co').astype(np.float64)
    triangles = np.empty((len(mesh.loop_triangles), 3), np.int32)
    mesh.loop_triangles.foreach_get('vertices', triangles.ravel())
    creases = Creases(mesh, local, triangles)
    rgba = np.zeros((size, size, 4), np.float32)
    rows = max(1, min(64, 32768 // size))
    for y, x, tri, weights in paint_maps.fragments(mesh, slots, size, tile, rows=rows):
        points = weights @ local[triangles[tri.index]]
        bend = creases.sample(creases.region[tri.index], points, radii[tri.polygon_index])
        value = .5 + .5*bend[:, 0] if mode == 'CURVATURE' else bend[:, 1]
        rgba[y, x, :3] = value[:, None]
        rgba[y, x, 3] = 1
    if not rgba[..., 3].any():
        raise ValueError(f"No UV area for this material in tile {tile}")
    return rgba
