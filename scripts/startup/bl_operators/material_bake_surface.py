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
        local = vectors(mesh.vertices, "co")
        self.inverse = np.linalg.inv(self.linear)
        self.world = local @ self.linear.T + self.translation
        self.normals = unit(vectors(mesh.corner_normals, "vector") @ self.inverse)
        self.verts = np.array([t.vertices[:] for t in mesh.loop_triangles])
        self.loops = np.array([t.loops[:] for t in mesh.loop_triangles])
        self.attrs = {}
        self.material_ids = np.array([
            slot.material.pass_index if slot.material else 0 for slot in source.obj.material_slots] or [0])
        self.face_ids = np.array([t.material_index for t in mesh.loop_triangles])
        self.bounds = (local.min(axis=0), np.maximum(np.ptp(local, axis=0), 1e-10))

    def attribute(self, name):
        if name in self.attrs:
            return self.attrs[name]
        attr = self.mesh.attributes.get(name)
        if not attr or attr.domain not in {'POINT', 'CORNER', 'FACE'} or attr.data_type not in {
                'FLOAT', 'BOOLEAN', 'INT', 'FLOAT_VECTOR', 'FLOAT_COLOR', 'BYTE_COLOR'}:
            raise ValueError(f"{self.obj.name}: choose a point, corner or face attribute ({name or 'none'})")
        discrete = attr.data_type in {'INT', 'BOOLEAN'}
        if attr.data_type in {'FLOAT_COLOR', 'BYTE_COLOR'}:
            data = np.array([v.color[:3] for v in attr.data], np.float32)
        elif attr.data_type == 'FLOAT_VECTOR':
            data = vectors(attr.data, 'vector')
        else:
            data = np.array([v.value for v in attr.data], np.float32)[:, None]
        self.attrs[name] = (attr.domain, data, discrete)
        return self.attrs[name]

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

    def interpolate(self, values, domain='POINT', discrete=False):
        if domain == 'FACE':
            return values[[self.source.mesh.loop_triangles[i].polygon_index for i in self.faces]]
        index = self.source.loops if domain == 'CORNER' else self.source.verts
        if discrete:
            return values[index[self.faces, self.weights.argmax(axis=1)]]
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


def sculpt_values(source, role, options):
    """Read mesh-layer controls without mutating or applying the original sculpt stack."""
    if role == 'SCULPT_COLOR':
        name = options.color or source.obj.data.color_attributes.active_color_name
        if not name or name not in source.mesh.color_attributes:
            raise ValueError(f"{source.obj.name}: choose a sculpt color attribute")
        return source.attribute(name)
    if role in source.attrs:
        return source.attrs[role]
    original = source.obj.data
    stack = original.get("_bp_sculpt_layers", {})
    basis = stack.get("basis", ())
    mesh = source.mesh
    if (stack.get('grid_area') or len(basis) != len(mesh.vertices)*3 or
            len(mesh.loops) != len(original.loops) or
            any(a.vertex_index != b.vertex_index for a, b in zip(mesh.loops, original.loops))):
        raise ValueError(f"{source.obj.name}: restore a matching Mesh sculpt stack before baking")
    if role == 'SCULPT_RELIEF':
        offsets = vectors(mesh.vertices, "co") - np.asarray(basis, np.float32).reshape(-1, 3)
        values = np.sum(offsets * vectors(mesh.vertices, "normal"), axis=1)
    else:
        ids = stack.get("order", ()) if options.sculpt_layer else (stack.get("active"),)
        layers = [stack.get(f"layer_{uid}", {}) for uid in ids]
        if options.sculpt_layer:
            layers = [layer for layer in layers if layer.get('name') == options.sculpt_layer]
        if len(layers) != 1 or len(layers[0].get('mask', ())) != len(mesh.vertices):
            raise ValueError(f"{source.obj.name}: select one sculpt layer with a stored mask")
        values = np.asarray(layers[0]["mask"], np.float32)
    source.attrs[role] = 'POINT', values[:, None], False
    return source.attrs[role]


def shade(hits, low, tri, role, options, stack):
    source = hits.source
    if role.startswith('SCULPT_'):
        domain, values, discrete = sculpt_values(source, role, options)
        return hits.interpolate(values, domain, discrete)
    if role in {'HEIGHT', 'DISPLACEMENT'}:
        delta = (hits.position - hits.base) @ low.inverse.T
        if role == 'DISPLACEMENT':
            return delta
        return np.sum(delta * unit(hits.axis @ low.linear), axis=1, keepdims=True)
    if role == 'OBJECT_ID':
        return source.obj.pass_index
    if role == 'MATERIAL_ID':
        slots = source.face_ids[hits.faces]
        return source.material_ids[np.minimum(slots, len(source.material_ids)-1), None]
    if role == 'ATTRIBUTE':
        domain, values, discrete = source.attribute(options.attribute)
        return hits.interpolate(values, domain, discrete)
    if role == 'NORMAL':
        return unit(hits.normal @ low.linear) * .5 + .5
    if role == 'WORLD_NORMAL':
        return hits.normal * .5 + .5
    if role == 'POSITION':
        local = (hits.position - low.translation) @ low.inverse.T
        return np.clip((local - low.bounds[0]) / low.bounds[1], 0, 1)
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


def directions(samples):
    """Fixed low-discrepancy cosine-weighted hemisphere, independent of thread and tile order."""
    i = np.arange(samples)
    radius = np.sqrt((i+.5) / samples)
    angle = i * np.pi * (3 - np.sqrt(5))
    return np.column_stack((radius*np.cos(angle), radius*np.sin(angle), np.sqrt(1-radius**2)))


def visibility(hits, tree, options, low):
    """Fraction of visible rays and mean unblocked direction in the low object's space."""
    normals = hits.normal
    axis = np.zeros_like(normals)
    axis[:, 2] = 1
    axis[np.abs(normals[:, 2]) > .95] = (1, 0, 0)
    tangent = unit(np.cross(axis, normals))
    bitangent = np.cross(normals, tangent)
    offset = min(1e-5, options.distance*.0001)
    origins = hits.position + normals*offset
    ao = np.zeros(len(normals))
    bent = np.zeros_like(normals)
    for x, y, z in directions(options.samples):
        direction = x*tangent + y*bitangent + z*normals
        visible = np.fromiter((tree is None or tree.bvh.ray_cast(p, d, options.distance)[0] is None
                               for p, d in zip(origins, direction)), bool, count=len(normals))
        ao += visible
        bent[visible] += direction[visible]
    use_normal = (ao == 0) | (ao == options.samples)
    bent[use_normal] = normals[use_normal]
    return (ao/options.samples)[:, None], unit(bent @ low.linear)*.5 + .5


def thickness(hits, tree, limit):
    """First opposite crossing along the inward normal, measured in scene units. Miss = 0."""
    bias = min(1e-5, limit*.0001)
    origins = hits.position - hits.normal*bias
    values = np.zeros(len(hits.position))
    for i, (start, direction) in enumerate(zip(origins, -hits.normal)):
        distance = tree.bvh.ray_cast(start, direction, limit-bias)[3]
        if distance is not None:
            values[i] = distance + bias
    return values[:, None]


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


def texel_size(low, tri, size):
    uv = low.mesh.uv_layers.active
    a, b, c = (uv.uv[i].vector for i in tri.loops)
    area = abs((b-a).cross(c-a))*.5
    return np.sqrt(tri.area/max(area, 1e-12)) / size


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


def geometry_bend(hits, low, tri, options, size):
    source = hits.source
    if not hasattr(source, 'creases'):
        source.creases = Creases(source.mesh, (source.world-low.translation) @ low.inverse.T, source.verts)
    creases = source.creases
    radius = options.radius
    if options.radius_space == 'TEXEL':
        if not hasattr(low, 'texel_sizes'):
            low.texel_sizes = _geometry_texel_sizes(low.mesh, size // int(options.supersample))
        radius *= low.texel_sizes[tri.polygon_index]
    points = (hits.position-low.translation) @ low.inverse.T
    if source is low:
        return creases.sample(creases.region[tri.index], points, radius)
    # A single block of projected samples can land on several high-mesh regions.
    regions = creases.region[hits.faces]
    order = np.argsort(regions)
    result = np.empty((len(points), 2))
    for group in np.split(order, np.flatnonzero(np.diff(regions[order])) + 1):
        result[group] = creases.sample(regions[group[0]], points[group], radius)
    return result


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


def normal_bend(normals, position, step, options, *, inward=False):
    """Follow changes of surface orientation. Ignore borders and distant UV neighbors."""
    size = len(normals)
    field = np.zeros((size, size), np.float32)
    for dy, dx in ((0, 1), (1, 0)):
        a = np.s_[:size-dy, :size-dx]
        b = np.s_[dy:, dx:]
        spacing = (step[a] + step[b])*.5
        delta = position[b]-position[a]
        distance = np.linalg.norm(delta, axis=2)
        change = normals[b][..., :3] - normals[a][..., :3]
        valid = (normals[a][..., 3] > 0) & (normals[b][..., 3] > 0) & (distance < 4*spacing)
        bend = np.sum(change * unit(delta), axis=2) * valid
        if inward:
            np.minimum(bend, 0, out=bend)
        for region in (a, b):
            np.copyto(field[region], bend, where=np.abs(bend) > np.abs(field[region]))
    radius = (options.radius*int(options.supersample) if options.radius_space == 'TEXEL' else
              options.radius / np.maximum(step, 1e-8))
    # Spread the strongest local response inside valid UV coverage only.
    for i in range(1, min(64, int(np.max(np.where(step > 0, radius, 0))))):
        expanded = field.copy()
        for dy, dx in ((0, 1), (1, 0)):
            a = np.s_[:size-dy, :size-dx]
            b = np.s_[dy:, dx:]
            for dst, src in ((a, b), (b, a)):
                reach = (step[dst] > 0) & (normals[dst][..., 3] > 0)
                if options.radius_space == 'OBJECT':
                    reach &= radius[dst] > i
                np.copyto(expanded[dst], field[src], where=reach & (np.abs(field[src]) > np.abs(expanded[dst])))
        field = expanded
    return np.clip(field, -1, 1)


def render(context, target, options, selected, tile=1001):
    from time import perf_counter
    from .material_bake import Source, evaluated, instances, sources
    factor = int(options.supersample)
    size = target.size*factor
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
        bends = set(selected) & {'CURVATURE', 'CAVITY'}
        from_normals = bool(bends and options.curvature_source == 'NORMAL')
        if from_normals:
            position = np.zeros((size, size, 3), np.float32)
            step = np.zeros((size, size), np.float32)
        casts = bool({'AO', 'BENT_NORMAL'}.intersection(selected))
        scene = high or (Tree([low]) if casts or 'THICKNESS' in selected else None)
        ao_tree = scene if options.self_occlusion else None
        if casts and options.occluders:
            extra = [surface(source) for source in instances(options.occluders)]
            if extra:
                ao_tree = Tree((ao_tree.surfaces if ao_tree else []) + extra)
        for role in selected:
            outputs[role] = np.zeros((size, size, 4), np.float32)
        overlay = np.zeros((size, size, 4), np.float32) if high else None
        begin = perf_counter()
        covered = 0
        rows = max(1, min(64, 32768 // (size * (options.samples if casts else 1))))
        for y, x, tri, weights in paint_maps.fragments(low.mesh, target.slots, size, tile, rows=rows):
            covered += len(y)
            if perf_counter()-begin > .06:
                yield min(1., covered / size**2)
                begin = perf_counter()
            if 'COVERAGE' in outputs:
                outputs['COVERAGE'][y, x] = 1
            for hits in project(low, high, cage, options, overlay, tri, weights, y, x):
                if casts:
                    ao, bent = visibility(hits, ao_tree, options, low)
                if from_normals:
                    position[hits.pixels] = (hits.base - low.translation) @ low.inverse.T
                    step[hits.pixels] = texel_size(low, tri, size)
                elif bends:
                    bend = geometry_bend(hits, low, tri, options, size)
                for role in selected:
                    if role != 'COVERAGE' and not (from_normals and role in bends):
                        valid = 1
                        if role == 'THICKNESS':
                            data = thickness(hits, scene, options.distance)
                            valid = data[:, 0] > 0
                        elif role in {'AO', 'BENT_NORMAL'}:
                            data = ao if role == 'AO' else bent
                        elif role in bends:
                            data = .5 + .5*bend[:, :1] if role == 'CURVATURE' else bend[:, 1:]
                        else:
                            data = shade(hits, low, tri, role, options, target.mat.paint_stack)
                        py, px = hits.pixels
                        outputs[role][py, px, :3] = data
                        outputs[role][py, px, 3] = valid
        if from_normals:
            normals = outputs.get('NORMAL')
            if normals is None:
                normals = paint_maps.map_values(target.mat.paint_stack, 'NORMAL', tile)
                if factor != 1:
                    normals = np.repeat(np.repeat(normals, factor, axis=0), factor, axis=1)
            for role in bends:
                bend = normal_bend(normals, position, step, options, inward=role == 'CAVITY')
                outputs[role][..., :3] = (.5 + .5*bend if role == 'CURVATURE' else np.maximum(-bend, 0))[..., None]
                outputs[role][..., 3] = (step > 0)*normals[..., 3]
        if high:
            outputs['RAY_ERRORS'] = overlay
        return outputs
