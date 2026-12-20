# SPDX-License-Identifier: GPL-2.0-or-later

"""Flat XZ pattern geometry. Shared mesh data also owns shared design marks."""

import json
from collections import Counter, defaultdict, deque
from math import cos, sin, tau

from mathutils import Vector

from . import garment


MARKS = "_blendphys_pattern_design"


def marks(mesh):
    return json.loads(mesh.get(MARKS, "[]"))


def store(mesh, items):
    mesh[MARKS] = json.dumps(items, separators=(',', ':'))
    mesh.update()


def validate(obj, items):
    if not items:
        return
    signature = list(garment.topology(obj))
    for item in items:
        if item["topology"] != signature or any(not 0 <= i < signature[0] for i in item['path']):
            raise ValueError("Topology changed. Clear the pattern guides and redraw them")


def edge_counts(mesh):
    return Counter(edge for p in mesh.polygons for edge in p.edge_keys)


def graph(mesh, boundary=None):
    neighbors = defaultdict(list)
    for (i, j), count in edge_counts(mesh).items():
        if boundary is None or count == (1 if boundary else 2):
            neighbors[i].append(j)
            neighbors[j].append(i)
    return neighbors


def path_between(mesh, start, end, boundary):
    adj = graph(mesh, boundary)
    parent = {start: None}
    queue = deque([start])
    while queue:
        i = queue.popleft()
        if i == end:
            break
        for j in adj[i]:
            if j not in parent:
                parent[j] = i
                queue.append(j)
    if start == end or end not in parent:
        raise ValueError("Pick two distinct points on the same connected edge path")
    path = [end]
    while path[-1] != start:
        path.append(parent[path[-1]])
    return path[::-1]


def bounds(obj):
    if not obj.data.vertices:
        raise ValueError("Empty pattern")
    x, z = zip(*((v.co.x, v.co.z) for v in obj.data.vertices))
    return min(x), min(z), max(x), max(z)


def dimensions(obj):
    x, z, right, top = bounds(obj)
    return (right - x) * abs(obj.scale.x), (top - z) * abs(obj.scale.z)


def resize(obj, width, length):
    w, h = dimensions(obj)
    if min(w, h, width, length) <= 0:
        raise ValueError("Both dimensions must be positive")
    data = marks(obj.data)
    validate(obj, data)
    sx, sz = width / w, length / h
    for v in obj.data.vertices:
        v.co.x *= sx
        v.co.z *= sz
    for mark in data:
        for point in mark.get('handles', []):
            point[0] *= sx
            point[2] *= sz
    store(obj.data, data)


def seam_lengths(seam):
    garment.check_seam(seam)
    lengths = []
    for obj, run in zip((seam.first, seam.second), json.loads(seam.runs)):
        points = [obj.matrix_world @ obj.data.vertices[i].co for i in run]
        lengths.append(sum((a - b).length for a, b in zip(points, points[1:])))
    return lengths


def mirror(context, settings, pattern):
    source = pattern.obj
    obj = source.copy()
    context.scene.collection.objects.link(obj)
    obj.name = source.name + " Mirror"
    obj.scale.x *= -1
    obj.location.x += dimensions(source)[0] * 1.15
    other = settings.patterns.add()
    other.obj, other.side = obj, pattern.side
    garment.make_active(context, obj)
    return obj


def deform(mesh, targets):
    """Diffuse boundary displacements into the grid, pinning other boundaries."""
    adj = graph(mesh)
    free = adj.keys() - graph(mesh, True).keys() - targets.keys()
    delta = [Vector() for v in mesh.vertices]
    for i, point in targets.items():
        delta[i] = point - mesh.vertices[i].co
    for _ in range(20):
        for i in free:
            delta[i] = sum((delta[j] for j in adj[i]), Vector()) / len(adj[i])
    for v, d in zip(mesh.vertices, delta):
        v.co += d
    mesh.update()


def apply_curve(mesh, mark):
    path = mark['path']
    a, d = (mesh.vertices[i].co for i in (path[0], path[-1]))
    b, c = map(Vector, mark['handles'])
    targets = {}
    for k, i in enumerate(path[1:-1], 1):
        t = k / (len(path) - 1)
        u = 1 - t
        targets[i] = a * u**3 + b * (3 * t * u**2) + c * (3 * t**2 * u) + d * t**3
    deform(mesh, targets)


def dart_intake(index, count):
    return .33 * sin(tau * .5 * index / (count - 1))


def dart_pairs(mesh, path):
    adj = graph(mesh, False)
    edges = edge_counts(mesh)
    pairs = []
    for i, j, k in zip(path, path[1:], path[2:]):
        across = [n for n in adj[j] if n not in (i, k)]
        if len(across) != 2 or tuple(sorted(across)) in edges:
            raise ValueError("Draw the dart along an interior quad strip")
        a, b = across
        coords = mesh.vertices
        tangent = (coords[k].co - coords[i].co).normalized()
        cross = (coords[b].co - coords[a].co).normalized()
        if abs(tangent.dot(cross)) > .5:
            raise ValueError("Keep the dart on one continuous row")
        pairs.append((a, b))
    return pairs


def add_mark(obj, kind, start, end, depth=.012, handles=None):
    mesh = obj.data
    data = marks(mesh)
    validate(obj, data)
    path = path_between(mesh, start, end, kind == 'CURVE')
    if len(path) < 3:
        raise ValueError("Choose points at least two edges apart")
    if any(set(m['path'][1:-1]).intersection(path[1:-1]) for m in data):
        raise ValueError("Avoid overlapping pattern guides")
    mark = dict(kind=kind, path=path, topology=list(garment.topology(obj)))
    if kind == 'CURVE':
        a, d = mesh.vertices[start].co, mesh.vertices[end].co
        # Interpolate two interior samples so adding handles to a curved
        # edge starts close to its existing profile.
        if not handles:
            def sample(t):
                x = t * (len(path) - 1)
                i = int(x)
                return mesh.vertices[path[i]].co.lerp(mesh.vertices[path[i + 1]].co, x - i)
            u = 27 * sample(1 / 3) - 8 * a - d
            v = 27 * sample(2 / 3) - a - 8 * d
            handles = [list((2 * u - v) / 18), list((2 * v - u) / 18)]
        mark['handles'] = handles
        apply_curve(mesh, mark)
    elif kind == 'DART':
        dart_pairs(mesh, path)
    elif kind == 'FOLD':
        mark['depth'] = depth
    data.append(mark)
    store(mesh, data)
    return mark


def split_cuts(mesh, cuts, coords, faces):
    """Split only the drape copy. Keep original indices for outer seam endpoints."""
    import bmesh
    if not cuts:
        return
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        bm.verts.ensure_lookup_table()
        edges = [bm.edges.get((bm.verts[a], bm.verts[b])) for path in cuts for a, b in zip(path, path[1:])]
        if any(not e or not e.is_manifold for e in edges):
            raise ValueError("Cut must follow internal edges")
        original = bm.verts.layers.int.new('pattern_source')
        for v in bm.verts:
            v[original] = v.index
        bmesh.ops.split_edges(bm, edges=edges)
        bm.verts.index_update()
        for v in bm.verts:
            if v.index >= len(mesh.vertices):
                coords.append(coords[v[original]].copy())
        faces[:] = [tuple(v.index for v in f.verts) for f in bm.faces]
    finally:
        bm.free()


def shape_panel(obj):
    mesh = obj.data
    data = marks(mesh)
    validate(obj, data)
    coords = [v.co.copy() for v in mesh.vertices]
    faces = [tuple(p.vertices) for p in mesh.polygons]
    stitches = []
    for item in data:
        path = item['path']
        if item['kind'] == 'DART':
            pairs = dart_pairs(mesh, path)
            stitches.extend(pairs)
            # Narrow the intake toward both tips to avoid overlapping folds.
            for j, (i, (a, b)) in enumerate(zip(path[1:-1], pairs), 1):
                intake = dart_intake(j, len(path))
                for k in (a, b):
                    coords[k] = coords[i].lerp(coords[k], intake)
                coords[i].y -= mesh.vertices[i].normal.y * .002
        elif item['kind'] == 'FOLD':
            # Pre-form a ridge in the solver rest shape, tapering at the ends.
            for j, i in enumerate(path[1:-1], 1):
                coords[i].y += mesh.vertices[i].normal.y * item['depth'] * sin(tau * .5 * j / (len(path) - 1))
    split_cuts(mesh, [m['path'] for m in data if m['kind'] == 'CUT'], coords, faces)
    if obj.matrix_world.to_3x3().determinant() < 0:
        faces = [f[::-1] for f in faces]
    return coords, faces, stitches


def sleeve_position(obj, coords):
    # Wrap the flat sleeve once, from underarm to shoulder to underarm.
    _, low, _, high = bounds(obj)
    r = (high - low) / tau
    if not r:
        raise ValueError("Sleeve needs a nonzero circumference")
    for v in coords:
        angle = (v.z - (high + low) / 2) / r
        v.y, v.z = (r - v.y) * sin(angle), (r - v.y) * cos(angle)


def add_sleeves(context, tool):
    settings = tool.garment
    garment.shirt_panels(context, tool)
    front, back = (p.obj for p in settings.patterns)
    nx, nz = settings.columns, settings.rows
    stride = nx + 1
    start = round(.6 * nz)
    n = nz - start
    # Fit cubic guides through the starter neckline and armholes.
    for obj in (front, back):
        for side in (0, nx):
            a, b = start * stride + side, nz * stride + side
            p, q = (obj.data.vertices[i].co.copy() for i in (a, b))
            add_mark(obj, 'CURVE', a, b, handles=[
                [q.x, 0, p.z + (q.z - p.z) / 3], [q.x, 0, q.z - (q.z - p.z) / 3]])
        a, b = nz * stride + nx // 4, nz * stride + nx - nx // 4
        p, q = (obj.data.vertices[i].co.copy() for i in (a, b))
        drop = settings.length * (.20 if obj == front else .07)
        add_mark(obj, 'CURVE', a, b, handles=[
            [p.x * .65, 0, p.z - drop], [q.x * .65, 0, q.z - drop]])
    # Copy the armhole coordinates onto the cap for exact edge length matching.
    cap = [front.data.vertices[j * stride + nx].co.copy() for j in range(start, nz + 1)]
    span = cap[-1].z - cap[0].z
    cols = max(4, nx // 3)
    width = settings.width * .32
    coords, faces = [], []
    for j in range(2 * n + 1):
        v = cap[n - abs(n - j)]
        z = (v.z - cap[-1].z) * (1 if j <= n else -1)
        for i in range(cols + 1):
            t = i / cols
            coords.append(((v.x - cap[-1].x) * (1 - t) + width * t, 0, z))
            if i and j:
                k = len(coords) - 1
                faces.append((k - cols - 2, k - cols - 1, k, k - 1))
    right = garment.new_mesh(context, tool.name + " Sleeve R", coords, [], faces)
    right.location = front.location + Vector((0, 0, -settings.length - span))
    pattern = settings.patterns.add()
    pattern.obj, pattern.side = right, 'SLEEVE'
    left = mirror(context, settings, pattern)
    left.name = tool.name + " Sleeve L"
    for label, sleeve, x in (("Right", right, nx), ("Left", left, 0)):
        for obj, part, direction in ((front, "front", 1), (back, "back", -1)):
            run = [j * stride + x for j in range(start, nz + 1)]
            cap_run = [(n + direction * (j - n)) * (cols + 1) for j in range(n + 1)]
            garment.pair_edges(settings, label + " " + part, obj, sleeve, run, cap_run)
        hem = list(range(cols + 1))
        garment.pair_edges(settings, label + " underarm", sleeve, sleeve, hem,
                           [i + 2 * n * (cols + 1) for i in hem])
    for x in (nx // 3, nx - nx // 3):
        add_mark(front, 'DART', stride * 2 + x, stride * (start - 1) + x)
    settings.show_stitches = False
    garment.make_active(context, front)
