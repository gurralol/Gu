# SPDX-License-Identifier: GPL-2.0-or-later

"""Tailoring operations applied to the generated garment, leaving source meshes intact."""

import json
from mathutils import Vector

from . import garment, pattern_design as design


# Base preset and relative density, stretch stiffness and bend stiffness.
FABRICS = {
    'LINEN': ('Cotton', 1.15, 1.45, 2.5),
    'JERSEY': ('Cotton', 1.2, .38, .32),
    'WOOL': ('Cotton', 1.85, .85, 3.8),
    'CANVAS': ('Denim', .88, 1.15, 1.25),
}


def configure(cloth, g, bands):
    _, density, tension, bending = FABRICS.get(g.fabric, (None, 1, 1, 1))
    s = cloth.settings
    s.density *= density * g.weight_scale
    for name in ('tension_stiffness', 'weft_stiffness', 'shear_stiffness', 'compression_stiffness'):
        setattr(s, name, getattr(s, name) * tension * g.stiffness)
    s.bending_stiffness *= bending * g.bend
    s.weft_bending *= bending * g.bend
    s.fabric_layer = g.layer
    if bands:
        group = cloth.id_data.vertex_groups.new(name="Elastic")
        for weight, indices in bands.items():
            group.add(indices, weight / 80, 'REPLACE')
        s.vertex_group_shrink = group.name
        s.fit_amount = 80


def elastic(pattern, offset, bands):
    if not pattern.elastic:
        return
    obj = pattern.obj
    left, low, right, high = design.bounds(obj)
    axis, edge = {'TOP': (2, high), 'BOTTOM': (2, low), 'LEFT': (0, left), 'RIGHT': (0, right)}[pattern.band]
    indices = [offset + v.index for v in obj.data.vertices
               if abs((v.co[axis] - edge) * obj.scale[axis]) <= pattern.band_width]
    bands.setdefault(pattern.elastic, []).extend(indices)


def pairs(seam, state=None):
    a, b = json.loads(seam.runs)
    if min(len(a), len(b)) < 2:
        raise ValueError("Invalid seam runs")
    if seam.reverse:
        b.reverse()
    total = max(len(a), len(b))
    amount = seam.closed if state is None else state
    for i in range(total):
        if seam.closure == 'ZIP' and i >= round(total * amount):
            continue
        if seam.closure in {'BUTTONS', 'SNAPS'}:
            if i % seam.spacing or i >= round(total * amount):
                continue
        yield a[round(i * (len(a) - 1) / (total - 1))], b[round(i * (len(b) - 1) / (total - 1))]


def allowance_points(obj, run, width):
    """Offset a cut edge away from its adjacent faces. Keep the seam on the original boundary."""
    mesh = obj.data
    edge_faces = {key: f for f in mesh.polygons for key in f.edge_keys}
    normals = []
    for i, j in zip(run, run[1:]):
        f = edge_faces.get(tuple(sorted((i, j))))
        if not f:
            raise ValueError("Restore the missing seam edge")
        a, b = mesh.vertices[i].co, mesh.vertices[j].co
        n = Vector((a.z - b.z, 0, b.x - a.x))
        if n.dot(f.center - a) > 0:
            n.negate()
        normals.append(n.normalized())
    for i, v in enumerate(run):
        n = (normals[max(0, i - 1)] + normals[min(i, len(normals) - 1)]).normalized()
        scale = (obj.matrix_world.to_3x3() @ n).length
        yield mesh.vertices[v].co + n * (width / max(scale, 1e-8))


def allowances(g, obj, coords, faces):
    for seam in g.seams:
        if not seam.allowance or obj not in (seam.first, seam.second):
            continue
        garment.check_seam(seam)
        for owner, run in zip((seam.first, seam.second), json.loads(seam.runs)):
            if owner != obj:
                continue
            start = len(coords)
            coords.extend(allowance_points(obj, run, seam.allowance))
            oriented = {(a, b) for f in faces for a, b in zip(f, f[1:] + f[:1])}
            for k, (a, b) in enumerate(zip(run, run[1:])):
                quad = (b, a, start + k, start + k + 1)
                faces.append(quad if (a, b) in oriented else quad[::-1])


def inner_row(obj, run):
    mesh = obj.data
    adj = design.graph(mesh)
    path = set(run)
    inner = []
    for i in run:
        others = [j for j in adj[i] if j not in path]
        if not others:
            raise ValueError("Double stitching needs a straight quad strip")
        candidates = [j for j in others if not inner or j in adj[inner[-1]]]
        if not candidates:
            raise ValueError("Double stitching needs a straight quad strip")
        inner.append(max(candidates, key=lambda j: len(adj[j])))
    return dict(zip(run, inner))


def stitches(g, offsets, override=None):
    result = set()
    for index, seam in enumerate(g.seams):
        garment.check_seam(seam)
        if seam.first not in offsets or seam.second not in offsets:
            raise ValueError(f"{seam.name}: restore both patterns")
        if seam.style == 'DOUBLE':
            rows = [inner_row(obj, run) for obj, run in zip((seam.first, seam.second), json.loads(seam.runs))]
        for a, b in pairs(seam, (override or {}).get(index)):
            if not (0 <= a < len(seam.first.data.vertices) and 0 <= b < len(seam.second.data.vertices)):
                raise ValueError("Invalid stitch. Remove and pair the seam again")
            result.add(tuple(sorted((offsets[seam.first] + a, offsets[seam.second] + b))))
            if seam.style == 'DOUBLE':
                result.add(tuple(sorted((offsets[seam.first] + rows[0][a], offsets[seam.second] + rows[1][b]))))
    return result


def jacket(context, tool):
    """Split the front grid at center and remap the paired armholes, shoulders and sides."""
    g = tool.garment
    design.add_sleeves(context, tool)
    front = g.patterns[0].obj
    nx, nz = g.columns, g.rows
    mid = nx // 2
    halves = []
    for side, lo, hi in (("Left", 0, mid), ("Right", mid, nx)):
        ids = [j * (nx + 1) + i for j in range(nz + 1) for i in range(lo, hi + 1)]
        remap = {i: k for k, i in enumerate(ids)}
        coords = [front.data.vertices[i].co.copy() for i in ids]
        for v in coords:
            v.x += (-1 if not lo else 1) * (.012 + .022 * max(0, 1 - abs(v.x) / (g.width * .32)))
        faces = [tuple(remap[i] for i in f.vertices) for f in front.data.polygons
                 if all(i in remap for i in f.vertices)]
        obj = garment.new_mesh(context, tool.name + " " + side, coords, [], faces)
        obj.location = front.location
        for seam in g.seams:
            if seam.first != front:
                continue
            first, second = json.loads(seam.runs)
            if all(i in remap for i in first):
                seam.first = obj
                seam.runs = json.dumps([[remap[i] for i in first], second])
                seam.topology = garment.seam_key(obj, seam.second)
        halves.append((obj, [remap[j * (nx + 1) + mid] for j in range(nz + 1)]))
    g.patterns[0].obj = halves[0][0]
    g.patterns.add().obj = halves[1][0]
    g.patterns.move(len(g.patterns) - 1, 1)
    garment.remove_mesh_object(front)
    seam = garment.pair_edges(g, "Center front", halves[0][0], halves[1][0], halves[0][1], halves[1][1])
    seam.closure = 'ZIP'
    g.wrap_torso = True
    g.layer = 2
    g.show_fasteners = True
    g.show_stitches = False
    garment.make_active(context, halves[0][0])


def trousers(context, tool):
    g = tool.garment
    if g.patterns:
        raise ValueError("Start trousers in an empty garment")
    # Two gridded panels. Split the center below the rise for separate legs.
    n, rows = g.columns // 2, g.rows
    rise = round(rows * .42)
    panels = []
    for side in ('FRONT', 'BACK'):
        coords, faces, ids = [], [], {}
        for j in range(rows + 1):
            t = j / rows
            for sign in (-1, 1):
                for i in range(n + 1):
                    if i == 0 and j >= rise and sign == 1:
                        ids[j, sign, i] = ids[j, -1, 0]
                        continue
                    u = i / n
                    inner = .045 * max(0, 1 - j / rise) ** .45
                    outer = .4 + .1 * min(1, j / rise) - .055 * max(0, (j - rise) / (rows - rise))
                    x = sign * g.width * (inner + (outer - inner) * u)
                    ids[j, sign, i] = len(coords)
                    coords.append((x, 0, (t - .5) * g.length))
                    if j and i:
                        corners = ((j - 1, i - 1), (j - 1, i), (j, i), (j, i - 1))
                        f = tuple(ids[y, sign, k] for y, k in corners)
                        faces.append(f if (sign == 1) == (side == 'FRONT') else f[::-1])
        obj = garment.new_mesh(context, tool.name + " " + side.title(), coords, [], faces)
        obj.location = context.scene.cursor.location + Vector((g.width * (len(panels) + 1.1), 0, 0))
        pattern = g.patterns.add()
        pattern.obj, pattern.side = obj, side
        pattern.elastic = 22
        pattern.pin_waist = True
        pattern.wrap_legs = True
        pattern.rise = rise / rows
        panels.append(obj)
    for sign, label in ((-1, "Left"), (1, "Right")):
        for i, end, part in ((n, rows, "side"), (0, rise, "inseam")):
            run = [ids[j, sign, i] for j in range(end + 1)]
            garment.pair_edges(g, label + " " + part, *panels, run, run)
    g.layer = 0
    g.shoulder_height = .58
    g.show_elastic = True
    g.show_stitches = False
    garment.make_active(context, panels[0])


def wrap_trousers(pattern, coords):
    """Start the two inseams between the legs instead of pulling them through the thighs."""
    from math import cos, sin, pi
    obj = pattern.obj
    xmin, low, xmax, high = design.bounds(obj)
    width = xmax - xmin
    sign = -1 if pattern.side == 'FRONT' else 1
    rise = pattern.rise
    for v in coords:
        t = (v.z - low) / (high - low)
        leg = -1 if v.x < 0 else 1
        u = abs(v.x) / width
        outer = .4 + .1 * min(1, t / rise) - .055 * max(0, (t - rise) / (1 - rise))
        inner = .045 * max(0, 1 - t / rise) ** .45
        angle = pi * (u - inner) / (outer - inner)
        radius = width * (outer - inner) / pi
        x = width * .17 - radius * cos(angle)
        depth = radius * sin(angle)
        blend = min(1, max(0, (t - rise) / .08))
        v.x = leg * (x * (1 - blend) + radius * (2.37 - .25 * max(0, (t - .77) / .23)) * sin(angle / 2) * blend)
        v.y += sign * ((1 - blend) * depth + blend * radius * (1.53 - .22 * max(0, (t - .77) / .23)) * cos(angle / 2)
                       + .003 - pattern.wrap_depth)


def refasten(context, g, index, amount):
    """Edit only generated loose stitches and replay the shared group."""
    import bmesh

    seam = g.seams[index]
    result = g.result
    if seam.closure == 'SEWN' or not result or not 0 <= amount <= 1:
        raise ValueError("Choose a fitted fastener")
    if context.screen and context.screen.is_animation_playing:
        raise ValueError("Stop playback before changing a closure")
    if result.data.users != 1 or result.data.shape_keys or not result.is_editable:
        raise ValueError("Use the original fitting mesh")
    group = next((item for item in context.scene.physics_groups if item.override_colliders and
                  item.colliders == g.colliders), None)
    if not group or not g.colliders:
        raise ValueError("Restore the fitting group")
    from .garment_finish import require_unbaked
    require_unbaked(group)
    info = {}
    coords, expected, _ = garment.cloth_geometry(garment.patterns(context, g), g, info)
    mesh = result.data
    existing = {tuple(sorted(e.vertices)) for e in mesh.edges if e.is_loose}
    if (len(mesh.vertices) != len(coords) or set(expected) != existing or
            result.get('_fitting_topology') != repr(garment.topology(result))):
        raise ValueError("Fitting changed. Return to patterns before changing fasteners")
    wanted = stitches(g, info['offsets'], {index: amount}) | info['darts']
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        bm.verts.ensure_lookup_table()
        for i, j in existing - wanted:
            bm.edges.remove(bm.edges.get((bm.verts[i], bm.verts[j])))
        for i, j in wanted - existing:
            bm.edges.new((bm.verts[i], bm.verts[j]))
        bm.to_mesh(mesh)
        mesh.update()
    finally:
        bm.free()
    result['_fitting_topology'] = repr(garment.topology(result))
    seam.closed = amount
    start = group.effective_frame_start
    garment.play_fit(context, start, min(group.effective_frame_end, start + g.frames))


def draw_closures(context, g):
    """Overlay fasteners at evaluated stitch positions without adding simulation vertices."""
    import gpu
    from gpu_extras.batch import batch_for_shader
    from math import tau, cos, sin

    obj = g.result
    offsets = obj.get("_panel_offsets")
    if not offsets or len(offsets) != len(g.patterns) or not obj.visible_get():
        return
    anchors = {p.obj: offset for p, offset in zip(g.patterns, offsets) if p.obj}
    evaluated = obj.evaluated_get(context.evaluated_depsgraph_get())
    mesh = evaluated.data
    if len(mesh.vertices) < len(obj.data.vertices):
        return
    matrix = evaluated.matrix_world
    triangles, lines = [], []
    for seam in g.seams:
        if seam.closure == 'SEWN' or seam.first not in anchors or seam.second not in anchors:
            continue
        try:
            garment.check_seam(seam)
        except ValueError:
            continue
        closed = set(pairs(seam))
        previous = None
        for a, b in pairs(seam, 1):
            i, j = anchors[seam.first] + a, anchors[seam.second] + b
            if not (0 <= i < len(mesh.vertices) and 0 <= j < len(mesh.vertices)):
                continue
            v, w = mesh.vertices[i], mesh.vertices[j]
            p, q = v.co + .003 * v.normal, w.co + .003 * w.normal
            if seam.closure == 'ZIP':
                if previous:
                    lines.extend((previous[0], matrix @ p, previous[1], matrix @ q))
                previous = matrix @ p, matrix @ q
                if (a, b) not in closed:
                    continue
            axis = v.normal.orthogonal().normalized()
            other = v.normal.cross(axis)
            radius = {'ZIP': .0025, 'BUTTONS': .009, 'SNAPS': .005}[seam.closure]
            center = matrix @ p
            edge = [matrix @ (p + radius * (cos(k * tau / 12) * axis + sin(k * tau / 12) * other))
                    for k in range(12)]
            for k in range(12):
                triangles.extend((center, edge[k-1], edge[k]))
    depth = gpu.state.depth_test_get()
    try:
        gpu.state.depth_test_set('LESS_EQUAL')
        shader = gpu.shader.from_builtin('UNIFORM_COLOR')
        for kind, coords in (('TRIS', triangles), ('LINES', lines)):
            if coords:
                batch = batch_for_shader(shader, kind, {"pos": coords})
                shader.bind()
                shader.uniform_float("color", (.96, .64, .22, 1))
                batch.draw(shader)
    finally:
        gpu.state.depth_test_set(depth)


def wrap_torso(pattern, coords, width):
    """Round the sides before sewing so inner and outer seams start nested."""
    from math import pi, cos, sin
    _, low, _, high = design.bounds(pattern.obj)
    sign = -1 if pattern.side == 'FRONT' else 1
    half = width / 2
    radius = min(pattern.wrap_depth - .003, width * .246)
    if radius <= 0 or high <= low:
        return
    straight = half - radius * pi / 2
    for v in coords:
        t = (v.z - low) / (high - low)
        weight = min(1, max(0, (.92 - t) / .32))
        x = abs(v.x)
        angle = min(pi / 2, max(0, (x - straight) / radius))
        arc = min(x, straight) + radius * sin(angle) + max(0, x - half)
        v.x = (1 if v.x >= 0 else -1) * (x + weight * (arc - x))
        depth = .003 + radius * cos(angle)
        v.y += sign * ((depth - pattern.wrap_depth) * weight)
