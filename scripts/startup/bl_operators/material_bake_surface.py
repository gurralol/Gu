# SPDX-License-Identifier: GPL-2.0-or-later
"""Project low-UV fragments against paired geometry with Blender's BVH and tangent frame."""
from contextlib import ExitStack
from dataclasses import dataclass

import numpy as np
from mathutils.bvhtree import BVHTree

from . import paint_maps


def unit(vectors):
    return vectors / np.maximum(np.linalg.norm(vectors, axis=-1, keepdims=True), 1e-12)


def vectors(collection, key):
    array = np.empty((len(collection), 3), np.float32)
    collection.foreach_get(key, array.ravel())
    return array


class Surface:
    def __init__(self, source, mesh):
        self.obj = source.obj
        self.mesh = mesh
        matrix = np.asarray(source.matrix, np.float64)
        self.linear = matrix[:3, :3]
        if abs(np.linalg.det(self.linear)) < 1e-14:
            raise ValueError(f"{source.label}: restore a nonzero object scale")
        self.translation = matrix[:3, 3]
        self.world = vectors(mesh.vertices, "co") @ self.linear.T + self.translation
        self.normals = unit(vectors(mesh.corner_normals, "vector") @ np.linalg.inv(self.linear))
        self.verts = np.array([t.vertices[:] for t in mesh.loop_triangles])
        self.loops = np.array([t.loops[:] for t in mesh.loop_triangles])

    def tangent_frame(self, uv):
        self.mesh.calc_tangents(uvmap=uv)
        self.tangent = vectors(self.mesh.loops, 'tangent') @ self.linear.T
        self.bitangent = vectors(self.mesh.loops, 'bitangent') @ self.linear.T


class Tree:
    def __init__(self, surfaces):
        self.surfaces = surfaces
        self.offsets = np.cumsum([0] + [len(s.verts) for s in surfaces])
        faces = []
        start = 0
        for surface in surfaces:
            faces.extend((surface.verts + start).tolist())
            start += len(surface.world)
        vertices = np.concatenate([s.world for s in surfaces])
        self.bvh = BVHTree.FromPolygons(vertices.tolist(), faces, all_triangles=True)


def barycentric(points, triangles):
    a, b, c = triangles.transpose(1, 0, 2)
    u, v, p = b-a, c-a, points-a
    cross = np.cross(u, v)
    factor = cross / np.maximum(np.sum(cross**2, axis=1, keepdims=True), 1e-30)
    second = np.sum(np.cross(p, v) * factor, axis=1)
    third = np.sum(np.cross(u, p) * factor, axis=1)
    return np.column_stack((1-second-third, second, third))


@dataclass
class Hits:
    source: Surface
    faces: np.ndarray
    weights: np.ndarray
    position: np.ndarray
    normal: np.ndarray
    base: np.ndarray
    axis: np.ndarray
    pixels: tuple
    low_weights: np.ndarray

    def interpolate(self, values, domain='POINT'):
        if domain == 'FACE':
            return values[[self.source.mesh.loop_triangles[i].polygon_index for i in self.faces]]
        index = self.source.loops if domain == 'CORNER' else self.source.verts
        return np.einsum('ij,ijk->ik', self.weights, values[index[self.faces]])


def project(low, high, cage, options, overlay, tri, weights, y, x):
    base = weights @ low.world[list(tri.vertices)]
    axis = unit(weights @ low.normals[list(tri.loops)])
    if not high:
        yield Hits(low, np.full(len(y), tri.index), weights, base, axis, base, axis, (y, x), weights)
        return
    if cage:
        origin = weights @ cage.world[list(tri.vertices)]
        direction = unit(base-origin)
        limits = np.linalg.norm(base-origin, axis=1) + options.rear
    else:
        origin = base + (options.front + options.extrusion) * axis
        direction = -axis
        limits = np.full(len(y), options.front + options.extrusion + options.rear)
    faces = np.full(len(y), -1)
    location = np.empty_like(base)
    for i, (start, ray, limit) in enumerate(zip(origin, direction, limits)):
        point, _, face, _ = high.bvh.ray_cast(start, ray, limit)
        if face is not None:
            location[i] = point
            faces[i] = face
    overlay[y, x] = (0, 0, 0, 1)
    missing = faces < 0
    overlay[y[missing], x[missing], 0] = 1
    for i, source in enumerate(high.surfaces):
        indices = np.flatnonzero((faces >= high.offsets[i]) & (faces < high.offsets[i+1]))
        if not len(indices):
            continue
        face_ids = faces[indices] - high.offsets[i]
        position = location[indices]
        bary = barycentric(position, source.world[source.verts[face_ids]])
        normal = unit(np.einsum('ij,ijk->ik', bary, source.normals[source.loops[face_ids]]))
        wrong = np.sum(normal * axis[indices], axis=1) <= 0
        bad = indices[wrong]
        overlay[y[bad], x[bad], 1] = 1
        yield Hits(source, face_ids, bary, position, normal, base[indices], axis[indices],
                   (y[indices], x[indices]), weights[indices])


def shade(hits, low, tri, role, options, stack):
    if role == 'TANGENT_NORMAL':
        loops = list(tri.loops)
        n = hits.axis
        t = hits.low_weights @ low.tangent[loops]
        t = unit(t - (np.sum(t*n, axis=1, keepdims=True)*n))
        b = np.cross(n, t)
        b *= np.sign(np.sum(b * (hits.low_weights @ low.bitangent[loops]), axis=1, keepdims=True))
        if stack.normal_convention == 'DIRECTX':
            b *= -1
        normal = np.column_stack([np.sum(axis * hits.normal, axis=1) for axis in (t, b, n)])
        return unit(normal) * .5 + .5
    raise ValueError("Unsupported mesh map: " + role)


def render(context, target, options, selected, tile=1001):
    from .material_bake import Source, evaluated, sources
    size = target.size
    with ExitStack() as cleanup:
        def surface(source, uv=None):
            mesh = cleanup.enter_context(evaluated(context, source.obj, uv))
            return Surface(source, mesh)

        def own(obj):
            return Source(obj, obj.matrix_world, obj.name)

        low = surface(own(target.obj), target.uv)
        pairs = sources(target, options)
        high = Tree([surface(source) for source in pairs]) if pairs else None
        cage = surface(own(options.cage)) if options.cage else None
        if 'TANGENT_NORMAL' in selected:
            low.tangent_frame(target.uv)
        outputs = {}
        for role in selected:
            if role == 'TANGENT_NORMAL':
                outputs[role] = np.zeros((size, size, 4), np.float32)
            else:
                outputs[role] = paint_maps.rasterize(low.mesh, target.slots, size, role)
        overlay = np.zeros((size, size, 4), np.float32) if high else None
        for y, x, tri, weights in paint_maps.fragments(low.mesh, target.slots, size, tile):
            for hits in project(low, high, cage, options, overlay, tri, weights, y, x):
                for role in selected:
                    if role == 'TANGENT_NORMAL':
                        outputs[role][hits.pixels[0], hits.pixels[1], :3] = shade(
                            hits, low, tri, role, options, target.mat.paint_stack)
                        outputs[role][hits.pixels[0], hits.pixels[1], 3] = 1
        if high:
            outputs['RAY_ERRORS'] = overlay
        return outputs, paint_maps.fingerprint(low.mesh, target.slots, size)
