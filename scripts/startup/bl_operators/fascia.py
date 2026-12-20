# SPDX-FileCopyrightText: 2026 Blender Authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Build a closed fascia and a conforming fat volume from rest-pose meshes."""

from contextlib import contextmanager

import bpy
from bpy.props import BoolProperty, FloatProperty, PointerProperty
from bpy.types import Operator


def read_surface(obj, depsgraph):
    import numpy as np

    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.data
    mesh.calc_loop_triangles()
    faces = np.array([face.vertices[:] for face in mesh.loop_triangles], dtype=np.uint32)
    if not len(faces):
        raise ValueError(f"{obj.name} has no surface")
    # Tetrahedral bodies also contain interior vertices and loose edges.
    used, remap = np.unique(faces, return_inverse=True)
    points = np.array([evaluated.matrix_world @ mesh.vertices[int(i)].co for i in used], dtype=np.float32)
    faces = remap.reshape(faces.shape).astype(np.uint32)
    return points, faces, used


def surface(obj, depsgraph):
    import numpy as np

    points, faces, _ = read_surface(obj, depsgraph)
    edges = np.sort(np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]]), axis=1)
    if not np.all(np.unique(edges, axis=0, return_counts=True)[1] == 2):
        raise ValueError(f"{obj.name} needs a closed manifold surface")
    return points, faces


def components(faces, count):
    """Vertex indices of connected surface islands, in source order."""
    import numpy as np

    labels = np.arange(count)
    while True:
        roots = labels[faces].min(axis=1)
        previous = labels.copy()
        for column in faces.T:
            np.minimum.at(labels, column, roots)
        labels = labels[labels]
        if np.array_equal(previous, labels):
            break
    order = labels.argsort(kind='stable')
    return np.split(order, np.flatnonzero(np.diff(labels[order])) + 1)


def inside_body(tree, co, winding=1):
    # A nearest triangle can end at a concave edge. Vote across non-axis-aligned
    # rays so a ray through an edge or a nearly tangent face isn't decisive.
    exits = 0
    for direction in ((.73, .41, .55), (-.37, .82, .43), (.51, -.32, .80)):
        _, n, face, _ = tree.ray_cast(co, direction)
        exits += face is not None and winding * n.dot(direction) > 0
    return exits >= 2


def select_wall(name, points, faces, anatomy):
    """Keep the one wall surrounding the anatomy, before estimating any lengths."""
    import numpy as np
    from mathutils.bvhtree import BVHTree

    # Split normals or imported seams can give adjacent faces distinct vertex IDs.
    # Group exact duplicates for connectivity only, retaining the display indices.
    _, welded = np.unique(points, axis=0, return_inverse=True)
    welded = welded.ravel()
    islands = components(welded[faces], int(welded.max()) + 1)
    if len(islands) == 1:
        return np.arange(len(points)), faces
    samples = np.concatenate([p for p, _ in anatomy])
    candidates = []
    for island in islands:
        ids = np.flatnonzero(np.isin(welded, island))
        wall = points[ids]
        if np.any(wall.min(0) > samples.min(0)) or np.any(wall.max(0) < samples.max(0)):
            continue
        remap = np.full(len(points), -1)
        remap[ids] = np.arange(len(ids))
        tris = remap[faces[remap[faces[:, 0]] >= 0]].astype(np.uint32)
        candidates.append((ids, tris))
    if len(candidates) > 1:
        def contains(ids, tris):
            tree = BVHTree.FromPolygons(points[ids], tris, all_triangles=True)
            return any(all(inside_body(tree, p, sign) for p in samples) for sign in (1, -1))
        candidates = [pair for pair in candidates if contains(*pair)]
    if len(candidates) != 1:
        raise ValueError(f"{name}: cannot identify a unique body island enclosing the selected anatomy")
    return candidates[0]


def apply_modifier(context, obj, mod):
    with context.temp_override(object=obj, active_object=obj):
        if bpy.ops.object.modifier_apply(modifier=mod.name) != {'FINISHED'}:
            raise ValueError(f"{obj.name}: could not apply {mod.name}")


def regularize(context, obj, length):
    remesh = obj.modifiers.new("Regularize triangles", 'REMESH')
    remesh.mode = 'UNIFORM_TRIANGLES'
    remesh.target_edge_length = length
    apply_modifier(context, obj, remesh)


def intersections(points, faces):
    from mathutils.bvhtree import BVHTree

    tree = BVHTree.FromPolygons(points, faces, all_triangles=True)
    return {i for a, b in tree.overlap(tree) if a < b and set(faces[a]).isdisjoint(faces[b])
            for tri in (faces[a], faces[b]) for i in tri}


def prepare_surface(context, collection, obj, notes, anatomy=None):
    """Repair a world-space triangle copy. Never apply modifiers to a physics source."""
    import bmesh
    import numpy as np

    points, faces, used = read_surface(obj, context.evaluated_depsgraph_get())
    keep = None
    if anatomy is not None:
        ids, faces = select_wall(obj.name, points, faces, anatomy)
        keep = set(map(int, used[ids]))
        if len(ids) != len(points):
            notes.append(f"{obj.name}: excluded {len(points) - len(ids)} unrelated vertices")
        points = points[ids]
    span = float(np.ptp(points, axis=0).max())
    if not np.isfinite(points).all() or not span:
        raise ValueError(f"{obj.name}: invalid surface coordinates")
    work = new_surface(collection, "Prepare - " + obj.name, points, faces.tolist())
    try:
        cleaned = work.data.validate()
        bm = bmesh.new()
        try:
            bm.from_mesh(work.data)
            bmesh.ops.remove_doubles(bm, verts=list(bm.verts), dist=span * 1e-7)
            bmesh.ops.dissolve_degenerate(bm, edges=list(bm.edges), dist=span * 1e-7)
            loose = [v for v in bm.verts if not v.link_faces]
            bmesh.ops.delete(bm, geom=loose, context='VERTS')
            if not bm.faces:
                raise ValueError(f"{obj.name}: cleanup left no surface")
            bm.normal_update()
            normals = [f.normal.copy() for f in bm.faces]
            bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
            bm.normal_update()
            if cleaned or len(bm.verts) != len(points) or len(bm.faces) != len(faces) or any(
                    f.normal.dot(n) < 0 for f, n in zip(bm.faces, normals)):
                notes.append(f"{obj.name}: cleaned topology and normals")
            holes = any(e.is_boundary for e in bm.edges)
            bm.to_mesh(work.data)
        finally:
            bm.free()
        if holes:
            fill = work.modifiers.new("Close holes", 'POLYFILL')
            fill.fill_mode = 'TRIANGLES'
            apply_modifier(context, work, fill)
            notes.append(f"{obj.name}: filled open boundaries")
        for attempt in range(2):
            try:
                bm = bmesh.new()
                try:
                    bm.from_mesh(work.data)
                    if any(not v.is_manifold for v in bm.verts) or any(not e.is_contiguous for e in bm.edges):
                        raise ValueError("non-manifold or inconsistently wound surface")
                finally:
                    bm.free()
                result = surface(work, context.evaluated_depsgraph_get())
                if intersections(*result):
                    raise ValueError("self-intersecting triangles")
                if anatomy is not None and len(components(result[1], len(result[0]))) != 1:
                    raise ValueError("disconnected body wall")
                return result, keep
            except ValueError as exc:
                if attempt:
                    raise ValueError(f"{obj.name}: surface repair failed ({exc})") from exc
                remesh = work.modifiers.new("Repair surface", 'REMESH')
                remesh.mode = 'VOXEL'
                remesh.voxel_size = span / 192
                apply_modifier(context, work, remesh)
                regularize(context, work, span / 96)
                prepare_sheet(work)
                notes.append(f"{obj.name}: voxel repaired surface")
    finally:
        delete_object(work)


def delete_object(obj):
    mesh = obj.data
    walls = obj.get("fascia_rest_walls")
    bpy.data.objects.remove(obj, do_unlink=True)
    if walls and not walls.users:
        bpy.data.meshes.remove(walls)
    if not mesh.users:
        bpy.data.meshes.remove(mesh)


def envelope(parts, voxel, radius):
    import numpy as np
    import openvdb as vdb

    xform = vdb.createLinearTransform(voxel)
    width = radius / voxel + 4
    union = None
    for points, faces in parts:
        field = vdb.FloatGrid.createLevelSetFromPolygons(points, triangles=faces, transform=xform, halfWidth=width)
        if union is None:
            union = field
        else:
            union.combine(field, min)
    # Close grooves by expanding the union, rebuilding its distance field and
    # stepping back inward. Retain half a voxel of clearance above the anatomy.
    points, quads = union.convertToQuads(radius)
    if not len(quads):
        raise ValueError("The anatomy is too thin for this voxel size")
    field = vdb.FloatGrid.createLevelSetFromPolygons(points, quads=quads, transform=xform, halfWidth=width)
    # Keep enough surface samples across a muscle boundary for sliding attachments.
    points, tris, quads = field.convertToPolygons(0.5 * voxel - radius, 0.10)
    if not len(points):
        raise ValueError("The anatomy is too thin for this voxel size")
    return points, [*tris.tolist(), *quads.tolist()]


def new_surface(collection, name, points, faces):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(points, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    return obj


def prepare_sheet(obj):
    import bmesh

    bm = bmesh.new()
    try:
        bm.from_mesh(obj.data)
        bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
        bmesh.ops.triangulate(bm, faces=list(bm.faces))
        if any(not v.is_manifold for v in bm.verts) or any(not e.is_contiguous for e in bm.edges):
            raise ValueError(f"{obj.name}: non-manifold surface after regularization")
        bm.verts.index_update()
        unseen = set(bm.verts)
        islands = []
        while unseen:
            stack = [unseen.pop()]
            ids = []
            while stack:
                v = stack.pop()
                ids.append(v.index)
                for edge in v.link_edges:
                    other = edge.other_vert(v)
                    if other in unseen:
                        unseen.remove(other)
                        stack.append(other)
            islands.append(ids)
        bm.to_mesh(obj.data)
        return sorted(islands, key=len, reverse=True)
    finally:
        bm.free()


CLEARANCE_ISSUE = "Insufficient room for fat; inspect the Envelope Issues group"


def issues(sheet, islands, outer, voxel, preview, tolerance, *, adjust=True):
    from mathutils.bvhtree import BVHTree

    mesh = sheet.data
    tree = BVHTree.FromPolygons(*outer, all_triangles=True)
    coords = [v.co for v in mesh.vertices]
    faces = [p.vertices[:] for p in mesh.polygons]
    own = BVHTree.FromPolygons(coords, faces, all_triangles=True)
    bad = {i for a, _ in own.overlap(tree) for i in faces[a]}
    # Signed volume supplies the winding sign for mirrored or inward-wound bodies.
    import numpy as np
    points, tris = outer
    a, b, c = (points - points[0])[tris].transpose(1, 0, 2)
    winding = 1 if np.einsum("ij,ij->", a, np.cross(b, c)) > 0 else -1

    def classify(crossings):
        if crossings:
            return [inside_body(tree, co, winding) for co in coords]
        # With no crossing, containment is constant on each connected wall.
        result = [False] * len(coords)
        for island in islands:
            inside = inside_body(tree, coords[island[0]], winding)
            for i in island:
                result[i] = inside
        return result

    contained = classify(bad)
    minimum = voxel * (0.1 if tolerance else 0.5)
    if adjust and tolerance and len(islands) == 1:
        # Spend a bounded displacement budget on the generated wall only. A
        # true gap smaller than the old half-voxel cutoff is already usable.
        original = [co.copy() for co in coords]
        original_normals = [p.normal.copy() for p in mesh.polygons]
        moved = set()
        for _ in range(5):
            changed = False
            for i, co in enumerate(coords):
                near, normal, _, dist = tree.find_nearest(co)
                inside = contained[i]
                if inside and dist >= minimum and i not in bad:
                    continue
                # When a face bridges a concavity its corners may all be
                # inside. Nudge its corners inward and retest actual triangles.
                depth = max(minimum * 1.2, dist + minimum if inside and i in bad else 0)
                inward = (co - near) * (1 if inside else -1)
                candidate = near + (inward.normalized() if dist > voxel * 1e-6 else -normal * winding) * depth
                delta = candidate - original[i]
                budget = tolerance * voxel
                if delta.length > budget:
                    candidate = original[i] + delta.normalized() * budget
                if (candidate - co).length <= voxel * 1e-6:
                    continue
                mesh.vertices[i].co = candidate
                moved.add(i)
                changed = True
            if not changed:
                break
            mesh.update()
            coords = [v.co for v in mesh.vertices]
            own = BVHTree.FromPolygons(coords, faces, all_triangles=True)
            bad = {i for a, _ in own.overlap(tree) for i in faces[a]}
            contained = classify(bad)
        if moved:
            sheet.vertex_groups.new(name="Adjusted Clearance").add(sorted(moved), 1.0, 'REPLACE')
            for p, normal in zip(mesh.polygons, original_normals):
                if p.normal.dot(normal) <= 0:
                    bad.update(p.vertices)
    for a, b in own.overlap(own):
        if a < b and set(faces[a]).isdisjoint(faces[b]):
            bad.update(faces[a])
            bad.update(faces[b])
    for face in mesh.polygons:
        if not face.area:
            bad.update(face.vertices)
    for i, co in enumerate(coords):
        near, normal, _, dist = tree.find_nearest(co)
        if dist < minimum or not contained[i]:
            bad.add(i)
    for extra in islands[1:]:
        bad.update(extra)
    if bad and not adjust:
        return "Insufficient clearance after regularization"
    if bad:
        mark_issues(sheet, bad, voxel, preview, "Envelope Issues")
        return ("Disconnected envelope; increase Bridge Distance" if len(islands) != 1 else
                CLEARANCE_ISSUE)
    return None


def mark_issues(sheet, bad, voxel, preview, name):
    mesh = sheet.data
    coords = [v.co for v in mesh.vertices]
    group = sheet.vertex_groups.new(name=name)
    group.add(list(bad), 1.0, 'REPLACE')
    for face in mesh.polygons:
        face.select = any(i in bad for i in face.vertices)
    if preview:
        # Crosses stay visible on top of the original sculpt. Only add
        # this loose geometry to the disposable wire preview.
        import bmesh
        from mathutils import Vector
        bm = bmesh.new()
        try:
            bm.from_mesh(mesh)
            for i in sorted(bad)[::max(1, len(bad) // 160)]:
                for axis in range(3):
                    offset = Vector((0, 0, 0))
                    offset[axis] = voxel * 0.6
                    bm.edges.new((bm.verts.new(coords[i] - offset), bm.verts.new(coords[i] + offset)))
            bm.to_mesh(mesh)
        finally:
            bm.free()


def mark_thin_regions(sheet, outer, voxel):
    """Show the thinnest wall regions when Conform has no offending face IDs."""
    from mathutils.bvhtree import BVHTree

    tree = BVHTree.FromPolygons(*outer, all_triangles=True)
    distances = [(tree.find_nearest(v.co)[3], v.index) for v in sheet.data.vertices]
    limit = min(distances)[0] + .25 * voxel
    ids = {i for distance, i in distances if distance <= limit}
    mark_issues(sheet, ids, voxel, True, "Thinnest Regions")


def candidates(span, voxel_size, bridge_distance, auto):
    """Coarsest first. Explicit lengths stay fixed across all attempts."""
    divisions = (48, 72, 96, 144, 192) if auto and not voxel_size else (48,)
    widths = (4, 5, 6) if auto and not bridge_distance else (4,)
    for resolution in divisions:
        voxel = voxel_size or span / resolution
        for width in widths:
            radius = bridge_distance / 2 or voxel * width / 2
            if voxel >= span / 512 and radius <= 24 * voxel:
                yield voxel, radius


def make_sheet(context, collection, body, geom, outer, voxel, radius, options):
    points, faces = envelope(geom.values(), voxel, radius)
    sheet = new_surface(collection, "Fascia - " + body.name, points, faces)
    try:
        regularize(context, sheet, 1.8 * voxel)
        islands = prepare_sheet(sheet)
        if not islands:
            raise ValueError("Empty envelope after regularization")
        problem = issues(sheet, islands, outer, voxel, options.preview, options.clearance_tolerance)
        return sheet, problem
    except Exception:
        delete_object(sheet)
        raise


def delete_collection(collection, *, preview_only=False):
    for obj in list(collection.objects):
        if preview_only and obj != collection.get("fascia_preview_mesh"):
            continue
        if preview_only and len(obj.users_collection) > 1:
            collection.objects.unlink(obj)
            continue
        delete_object(obj)
    if not collection.objects and not collection.children:
        bpy.data.collections.remove(collection)
    elif preview_only:
        del collection["fascia_preview_body"]
        del collection["fascia_preview_mesh"]


def make_active(context, obj):
    for selected in context.selected_objects:
        selected.select_set(False)
    obj.select_set(True)
    context.view_layer.objects.active = obj


def validate_volume(fat, auto):
    import numpy as np

    mesh = fat.data
    boundary = fat.vertex_groups.get("Inner Shell")
    ab = mesh.attributes.get(".blendphys_tet_ab")
    cd = mesh.attributes.get(".blendphys_tet_cd")
    if boundary is None or "Outer Shell" not in fat.vertex_groups or ab is None or cd is None:
        raise ValueError("Conform could not mesh the fat between these walls")
    ids = [v.index for v in mesh.vertices if any(g.group == boundary.index and g.weight > 0 for g in v.groups)]
    if not ids:
        raise ValueError("Conform produced an empty inner shell")
    cells = np.array([(*a.value, *b.value) for a, b in zip(ab.data, cd.data) if a.value[0] >= 0])
    if not cells.size or cells.min() < 0 or cells.max() >= len(mesh.vertices):
        raise ValueError("Conform produced invalid cell indices")
    points = np.array([v.co[:] for v in mesh.vertices])
    a, b, c, d = points[cells].transpose(1, 0, 2)
    volumes = np.einsum("ij,ij->i", b - a, np.cross(c - a, d - a))
    if not np.all(np.isfinite(volumes) & (volumes > 0)):
        raise ValueError("Conform produced collapsed or inverted cells")
    # Cells many orders smaller than the typical cell invert under sliding
    # even with positive rest determinants. Use a scale-independent cutoff.
    if auto and volumes.min() < 1e-7 * np.median(volumes):
        raise ValueError("Conform produced extremely small cells near the boundary")
    # Sliding across a flat cell can pull its inner corner through the opposite
    # face. On reconstructed walls, tether those corners to their bind spots.
    held = []
    if auto:
        longest = np.maximum.reduce([np.linalg.norm(edge, axis=1)
                                     for edge in (a - b, a - c, a - d, b - c, b - d, c - d)])
        flat = volumes < 0.1 * longest ** 3
        held = np.intersect1d(ids, cells[flat]).tolist()
    return ids, held


def fat_modifier(obj, size):
    tet = obj.modifiers.new("Fat volume", 'TETRAHEDRALIZE')
    tet.method = 'CONFORM'
    tet.allow_surface_modifications = True
    tet.target_size = size
    return tet


def conform(context, collection, sheet, body, outer, options):
    import numpy as np

    points, faces = outer
    inner = [v.co[:] for v in sheet.data.vertices]
    walls = [*faces.tolist(), *[[len(points) + i for i in reversed(p.vertices[:])] for p in sheet.data.polygons]]
    fat = new_surface(collection, "Fat - " + body.name, np.concatenate((points, inner)), walls)
    try:
        # Validate and anchor the two walls independently of interior spacing.
        # Refinement can split cells that originally needed support.
        rest = fat.data.copy()
        fat["fascia_rest_walls"] = rest
        fat["fascia_tet_size"] = options.fat_tet_size
        apply_modifier(context, fat, fat_modifier(fat, 0))
        binding = validate_volume(fat, options.auto_prepare)
        if options.fat_tet_size:
            from mathutils.kdtree import KDTree

            inner_ids, held = binding
            tree = KDTree(len(inner_ids))
            for i in inner_ids:
                tree.insert(fat.data.vertices[i].co, i)
            tree.balance()
            old = fat.data
            fat.data = rest.copy()
            bpy.data.meshes.remove(old)
            apply_modifier(context, fat, fat_modifier(fat, options.fat_tet_size))
            refined, _ = validate_volume(fat, options.auto_prepare)
            supported = set(held)
            binding = refined, [i for i in refined if tree.find(fat.data.vertices[i].co)[1] in supported]
        return fat, binding
    except Exception:
        delete_object(fat)
        raise


def regularized_wall(context, collection, outer, voxel):
    points, faces = outer
    work = new_surface(collection, "Regularize outer wall", points, faces.tolist())
    try:
        regularize(context, work, 1.8 * voxel)
        if len(prepare_sheet(work)) != 1:
            raise ValueError("Regularization disconnected the outer wall")
        result = surface(work, context.evaluated_depsgraph_get())
        if intersections(*result):
            raise ValueError("Regularized outer wall intersects itself")
        return result
    finally:
        delete_object(work)


def inset_envelope(context, collection, body, sheet, outer, voxel, options, *, inset=1.0):
    """Intersect the generated fascia with an inset body, even if muscles cross that wall."""
    import numpy as np
    import openvdb as vdb

    xform = vdb.createLinearTransform(voxel)
    points = np.array([v.co[:] for v in sheet.data.vertices], dtype=np.float32)
    faces = np.array([p.vertices[:] for p in sheet.data.polygons], dtype=np.uint32)
    field = vdb.FloatGrid.createLevelSetFromPolygons(points, triangles=faces, transform=xform)
    wall = vdb.FloatGrid.createLevelSetFromPolygons(outer[0], triangles=outer[1], transform=xform)
    # Negative distances are inside. Leave space for a regularized triangle at the boundary.
    field.combine(wall, lambda fascia, body: max(fascia, body + inset * voxel))
    points, tris, quads = field.convertToPolygons(0, .1)
    if not len(points):
        raise ValueError("No room for an inset fascia at this voxel size")
    fitted = new_surface(collection, sheet.name, points, [*tris.tolist(), *quads.tolist()])
    try:
        regularize(context, fitted, 1.8 * voxel)
        islands = prepare_sheet(fitted)
        if len(islands) != 1:
            raise ValueError(f"Fitting split the fascia into {len(islands)} pieces")
        if issues(fitted, islands, outer, voxel, False, options.clearance_tolerance):
            raise ValueError("The fitted fascia still intersects the sculpt or has too little clearance")
        fat, binding = conform(context, collection, fitted, body, outer, options)
        fitted["fascia_voxel_size"] = voxel
        fitted["fascia_bridge_distance"] = sheet["fascia_bridge_distance"]
        return fitted, fat, binding
    except Exception:
        delete_object(fitted)
        raise


def fit_volume(context, collection, body, sheet, outer, voxel, options):
    try:
        return inset_envelope(context, collection, body, sheet, outer, voxel, options)
    except (ValueError, RuntimeError) as original:
        if not options.auto_prepare:
            raise
        # Give triangles bridging folds extra room on a regularized copy of the physics wall.
        try:
            wall = regularized_wall(context, collection, outer, voxel)
            fitted, fat, binding = inset_envelope(context, collection, body, sheet, wall, voxel, options, inset=1.4)
        except (ValueError, RuntimeError) as retry:
            if str(original) == str(retry):
                raise
            raise ValueError(f"{original}. Outer wall retry: {retry}") from retry
    fitted["fascia_regularized_wall"] = True
    return fitted, fat, binding


def find_volume(context, collection, body, geom, outer, settings, options, notes):
    # Keep previews diagnostic. Only full builds may fit the fascia inside protruding anatomy.
    sheet = None
    error = "No usable envelope"
    retry_outer = None
    fallback = None
    tried_fit = None
    for voxel, radius in settings:
        try:
            candidate, problem = make_sheet(context, collection, body, geom, outer, voxel, radius, options)
        except (ValueError, RuntimeError) as exc:
            if sheet is None:
                error = str(exc)
            continue
        if sheet and sheet != fallback:
            delete_object(sheet)
        sheet = candidate
        sheet["fascia_voxel_size"] = voxel
        sheet["fascia_bridge_distance"] = radius * 2
        if problem == CLEARANCE_ISSUE and not options.preview and tried_fit != voxel:
            # Try to fit at this spacing before multiplying the number of surface samples.
            tried_fit = voxel
            try:
                fitted, fat, binding = fit_volume(context, collection, body, sheet, outer, voxel, options)
            except (ValueError, RuntimeError) as exc:
                if fallback is None:
                    fallback = sheet
                    fallback["fascia_fit_failure"] = str(exc)
            else:
                name = sheet.name
                delete_object(sheet)
                if fallback:
                    delete_object(fallback)
                fitted.name = name
                notes.append("fit fascia inside the sculpt")
                return fitted, fat, binding, None
        if problem:
            error = problem
            continue
        if options.preview and not options.auto_prepare:
            return sheet, None, None, None
        try:
            fat, binding = conform(context, collection, sheet, body, outer, options)
            if fallback:
                delete_object(fallback)
            return sheet, fat, binding, None
        except (ValueError, RuntimeError) as exc:
            error = str(exc)
        if not options.auto_prepare or retry_outer == voxel:
            continue
        # One regularized wall attempt per resolution. Recheck clearance without
        # moving the already fitted sheet a second time.
        retry_outer = voxel
        try:
            wall = regularized_wall(context, collection, outer, voxel)
            if issues(sheet, [range(len(sheet.data.vertices))], wall, voxel, False,
                      options.clearance_tolerance, adjust=False):
                continue
            fat, binding = conform(context, collection, sheet, body, wall, options)
            sheet["fascia_regularized_wall"] = True
            notes.append(f"{body.name}: regularized the outer physics wall")
            if fallback:
                delete_object(fallback)
            return sheet, fat, binding, None
        except (ValueError, RuntimeError) as exc:
            error = str(exc)
    if sheet is None:
        raise ValueError(f"{body.name}: envelope generation failed: {error}")
    if fallback:
        if sheet != fallback:
            delete_object(sheet)
        return fallback, None, None, CLEARANCE_ISSUE
    if "Envelope Issues" not in sheet.vertex_groups:
        error = "Fat volume: " + error
        if options.preview:
            mark_thin_regions(sheet, outer, sheet["fascia_voxel_size"])
            error += ". Crosses show the thinnest regions"
    else:
        error = "Envelope: " + error
    return sheet, None, None, f"{body.name}: {error}"


def create_slide_weights(fat, binding, sheet):
    inner, held = binding
    slide = fat.vertex_groups.new(name="Slide Freedom")
    slide.add(inner, 1, 'REPLACE')
    if sheet.get("fascia_regularized_wall") and 0 < len(held) < len(inner):
        slide.add(held, 0, 'REPLACE')
    return slide


def bind_skin(deform):
    bpy.ops.object.deform_points_bind(modifier=deform.name)


def build_rig(context, collection, sheet, body, fat, binding, bones, voxel, keep):
    from mathutils.bvhtree import BVHTree

    evaluated = body.evaluated_get(context.evaluated_depsgraph_get())
    mesh = bpy.data.meshes.new_from_object(evaluated, preserve_all_data_layers=True,
                                           depsgraph=context.evaluated_depsgraph_get())
    if keep is not None and len(keep) != len(mesh.vertices):
        import bmesh
        bm = bmesh.new()
        try:
            bm.from_mesh(mesh)
            bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.index not in keep], context='VERTS')
            bm.to_mesh(mesh)
        finally:
            bm.free()
    skin = bpy.data.objects.new("Skin - " + body.name, mesh)
    collection.objects.link(skin)
    skin.matrix_world = evaluated.matrix_world.copy()
    for src, dst in zip(body.material_slots, skin.material_slots):
        if src.link == 'OBJECT':
            dst.link = 'OBJECT'
            dst.material = src.material
    skin.color = body.color
    make_active(context, skin)
    deform = skin.modifiers.new("Follow Fat", 'DEFORM_POINTS')
    deform.target = fat
    bind_skin(deform)
    if not deform.is_bound:
        raise ValueError("Could not bind the display skin to the generated volume")

    cloth = sheet.modifiers.new("Fascia", 'CLOTH')
    cloth.collision_settings.distance_min = voxel * 0.25
    cloth.collision_settings.friction = 0.05
    # Assign a vertex to at most one patch where several bones meet.
    claimed = set()
    for bone, geom in bones:
        tree = BVHTree.FromPolygons(*geom, all_triangles=True)
        distances = [(tree.find_nearest(v.co)[3], v.index) for v in sheet.data.vertices if v.index not in claimed]
        if not distances:
            break
        closest = min(distances)[0]
        ids = [i for d, i in sorted(distances)[:max(3, len(distances) // 40)] if d < closest + voxel]
        patch = sheet.vertex_groups.new(name="Anchor - " + bone.name)
        patch.add(ids, 1, 'REPLACE')
        claimed.update(ids)
        link = cloth.attachments.new()
        link.target = bone
        link.vertex_group = patch.name
        link.max_distance = closest + 2 * voxel

    boundary = fat.vertex_groups["Inner Shell"]
    freedom = create_slide_weights(fat, binding, sheet)
    sim = fat.modifiers.new("Fat", 'TETRAHEDRAL_SOFT_BODY')
    sim.edge_compliance = 0.0002
    sim.volume_compliance = 0.000002
    sim.damping = 8
    # The cavity is already coupled to the sheet. Ordinary body collisions
    # also see the enclosed muscles and can push the shell a second time.
    sim.use_collision = False
    sim.distance_min = voxel * 0.25
    sim.use_floor = False
    link = sim.attachments.new()
    link.mode = 'SURFACE_SLIDE'
    link.vertex_group = boundary.name
    link.slide_group = freedom.name
    link.target = sheet
    link.max_distance = voxel
    link.return_time = 0.5
    link.surface_smoothing = voxel

    if link.target != sheet or not cloth.attachments:
        raise ValueError("Missing fascia attachments")
    return skin


def publish_rig(body, sheet, fat, group):
    group.assign(sheet)
    group.assign(fat)
    for obj in (sheet, fat):
        obj.display_type = 'WIRE'
        obj.hide_render = True
        obj.hide_set(True)
    body.hide_set(True)
    body.hide_render = True


def prepare_layers(context, collection, body, parts, options, notes):
    import numpy as np
    keep = None
    if options.auto_prepare:
        geom = {obj: prepare_surface(context, collection, obj, notes)[0] for obj in parts}
        outer, keep = prepare_surface(context, collection, body, notes, geom.values())
    else:
        graph = context.evaluated_depsgraph_get()
        outer = surface(body, graph)
        geom = {obj: surface(obj, graph) for obj in parts}
    span = float(np.ptp(outer[0], axis=0).max())
    if span == 0:
        raise ValueError("The outer body has zero size")

    settings = list(candidates(span, options.voxel_size, options.bridge_distance, options.auto_prepare))
    if not settings:
        raise ValueError("Choose a coarser voxel size or a smaller bridge distance")
    sheet, fat, binding, problem = find_volume(context, collection, body, geom, outer, settings, options, notes)
    voxel = sheet["fascia_voxel_size"]
    return geom, keep, sheet, fat, binding, problem, voxel


class GenerationSettings:
    fat_tet_size: FloatProperty(name="Fat Tet Size", subtype='DISTANCE', min=0, default=0, precision=5,
                                description="Interior tet spacing. Zero disables refinement and retains the walls")
    auto_prepare: BoolProperty(name="Auto Prepare", default=True,
                               description="Clean temporary physics surfaces and retry automatic meshing settings")
    bridge_distance: FloatProperty(name="Bridge Distance", subtype='DISTANCE', min=0, default=0,
                                   description="Gap width (zero starts at four voxels, Auto Prepare tries up to six)")
    voxel_size: FloatProperty(name="Voxel Size", subtype='DISTANCE', min=0, default=0,
                              description="Larger voxels give coarser fascia. Zero starts at 1/48 of the body and allows refinement")
    clearance_tolerance: FloatProperty(name="Clearance Tolerance (voxels)", min=0, max=3, default=0.75,
                                       description="Maximum local inward adjustment of the fascia in voxel widths; "
                                       "zero restores the strict half-voxel clearance check")


def mesh_object(self, obj):
    return (obj.type == 'MESH' and obj.is_editable and obj.name in self.objects
            and not any(m.type in {'COLLISION', 'CLOTH', 'TETRAHEDRAL_SOFT_BODY', 'DEFORM_POINTS'}
                        for m in obj.modifiers))


class BlendPhysCharacter(GenerationSettings, bpy.types.PropertyGroup):
    preview = False
    skeleton: PointerProperty(name="Skeleton", type=bpy.types.Collection)
    muscles: PointerProperty(name="Muscles", type=bpy.types.Collection)
    skin: PointerProperty(type=bpy.types.Object)
    fat: PointerProperty(type=bpy.types.Object)
    fascia: PointerProperty(type=bpy.types.Object)
    editing: BoolProperty(default=False)
    generated: BoolProperty(default=False)

    @classmethod
    def register(cls):
        bpy.types.Object.blendphys_setup = PointerProperty(type=cls)
        bpy.types.Scene.blendphys_character = PointerProperty(
            name="Character", type=bpy.types.Object, poll=mesh_object)

    @classmethod
    def unregister(cls):
        del bpy.types.Scene.blendphys_character
        del bpy.types.Object.blendphys_setup


def validate_anatomy(context, body, parts, preview=False):
    if not preview and not body.is_editable:
        raise ValueError("Use a local body object so its display copy can replace it in renders")
    if any(m.type in {'COLLISION', 'CLOTH', 'TETRAHEDRAL_SOFT_BODY'} for m in body.modifiers):
        raise ValueError("Use the outer sculpt before adding body physics")
    types = {obj: {m.type for m in obj.modifiers if m.show_viewport} for obj in parts}
    for obj, modifiers in types.items():
        if not modifiers.intersection({'COLLISION', 'TETRAHEDRAL_SOFT_BODY'}):
            raise ValueError(f"{obj.name} needs Collision or Tetrahedral Soft Body")
    bones = [obj for obj in parts if 'COLLISION' in types[obj] and 'TETRAHEDRAL_SOFT_BODY' not in types[obj]]
    if not bones:
        raise ValueError("Select at least one Collision bone mesh to anchor the sheet")
    groups = context.scene.physics_groups

    def membership(obj):
        return next((g for g in groups if any(m.object == obj for m in g.members)), groups[0])

    group = membership(next((o for o in parts if o not in bones), bones[0]))
    if any(membership(o) != group for o in parts if o not in bones):
        raise ValueError("Selected muscles must share a physics group")
    if (context.scene.frame_current_final != group.effective_frame_start or group.point_cache.is_baked
            or group.point_cache.is_baking or (context.screen and context.screen.is_animation_playing)):
        raise ValueError("Use the start frame of an unbaked physics group")
    if not group.enabled:
        raise ValueError("Enable the anatomy physics group before generating fascia")
    if any(not m.use_collision for o in parts for m in o.modifiers if m.type == 'TETRAHEDRAL_SOFT_BODY'):
        raise ValueError("Enable body collisions on the selected muscles")
    colliders = group.effective_colliders
    if colliders and any(o.name not in colliders.all_objects for o in bones):
        raise ValueError("Include each selected bone in the physics group's collider collection")
    return group, bones


def anatomy_parts(context, body, *, inputs=None):
    """Resolve eligible meshes for a saved rig or independent setup inputs."""
    setup = body.blendphys_setup
    if inputs is None:
        inputs = setup
    if not inputs.skeleton or not inputs.muscles:
        raise ValueError("Assign the Skeleton and Muscles collections")
    if body.name not in context.view_layer.objects:
        raise ValueError("Include the body sculpt in the current view layer")
    parts = set()
    for collection, role in ((inputs.skeleton, 'COLLISION'), (inputs.muscles, 'TETRAHEDRAL_SOFT_BODY')):
        for obj in collection.all_objects:
            if obj.type != 'MESH' or obj in (body, setup.skin, setup.fat, setup.fascia):
                continue
            types = {m.type for m in obj.modifiers if m.show_viewport}
            if role not in types or (role == 'COLLISION' and 'TETRAHEDRAL_SOFT_BODY' in types):
                continue
            if obj.name not in context.view_layer.objects:
                raise ValueError(f"Include {obj.name} in the current view layer")
            parts.add(obj)
    return sorted(parts, key=lambda obj: obj.name)


class OBJECT_OT_generate_fascia_fat(GenerationSettings, Operator):
    """Wrap selected physics anatomy inside the active body mesh using temporary physics surfaces"""

    bl_idname = "object.generate_fascia_fat"
    bl_label = "Generate Fascia and Fat"
    bl_options = {'REGISTER', 'UNDO'}

    preview: BoolProperty(name="Preview Envelope Only", default=False,
                          description="Mark problems on a wire envelope. Auto Prepare checks the volume and discards it")

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT' and context.object and context.object.type == 'MESH'

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        body = context.object
        selected = list(context.selected_objects)
        parts = sorted((obj for obj in selected if obj != body), key=lambda o: o.name)
        if body not in selected:
            self.report({'ERROR'}, "Select the active body mesh")
            return {'CANCELLED'}
        return generate_body(context, body, parts, self, self.report, preview=self.preview)


def clear_envelopes(context, body, keep=None):
    for previous in list(context.scene.collection.children):
        if previous != keep and previous.get("fascia_preview_body") == body:
            delete_collection(previous, preview_only=True)


def report_missing_fat(body, sheet, report):
    reason = sheet["fascia_fit_failure"]
    body["fascia_fit_failure"] = reason
    result = "Kept existing rig" if body.blendphys_setup.generated else "Created fascia mesh only"
    report({'WARNING'}, f"{result}. No new fat volume: {reason}")


def show_envelope(context, collection, body, sheet):
    collection["fascia_preview_body"] = body
    collection["fascia_preview_mesh"] = sheet
    sheet.display_type = 'WIRE'
    sheet.show_in_front = True
    sheet.hide_render = True
    clear_envelopes(context, body, collection)


def generate_body(context, body, parts, options, report, *, preview=False, configured=False):
    selected = list(context.selected_objects)
    active = context.view_layer.objects.active
    collection = None
    stage = "Selection"
    try:
        if not parts or any(obj.type != 'MESH' for obj in parts):
            raise ValueError("Include at least one Collision bone mesh in the anatomy")
        group, bones = validate_anatomy(context, body, parts, preview)
        prefix = "Fascia preview - " if preview else "Fascia rig - "
        collection = bpy.data.collections.new(prefix + body.name)
        context.scene.collection.children.link(collection)
        stage = "Input preparation and volume"
        notes = []
        geom, keep, sheet, fat, binding, problem, voxel = prepare_layers(
            context, collection, body, parts, options, notes)
        if preview or problem == CLEARANCE_ISSUE:
            if fat:
                delete_object(fat)
            show_envelope(context, collection, body, sheet)
            if not preview:
                report_missing_fat(body, sheet, report)
                return {'FINISHED'}
            if problem:
                report({'WARNING'}, problem)
        else:
            if problem:
                raise ValueError(problem + ". Use Preview Envelope Only to locate the problem")
            stage = f"{body.name} rig binding"
            skin = build_rig(context, collection, sheet, body, fat, binding,
                             [(o, geom[o]) for o in bones], voxel, keep)
            publish_rig(body, sheet, fat, group)
            if configured:
                # Publish draft inputs only once the skin has bound successfully.
                setup = body.blendphys_setup
                if options != setup:
                    copy_character_inputs(options, setup)
                setup.skin, setup.fat, setup.fascia = skin, fat, sheet
                setup.generated = True
                remember_rest_meshes((skin, fat, sheet))
        if options.auto_prepare:
            bridge = sheet["fascia_bridge_distance"]
            if "Adjusted Clearance" in sheet.vertex_groups:
                notes.append("adjusted fascia clearance")
            if not preview and sheet.get("fascia_regularized_wall") and 0 < len(binding[1]) < len(binding[0]):
                notes.append(f"supported {len(binding[1])} of {len(binding[0])} inner vertices with Slide Freedom")
            summary = f"{body.name}: voxel size {voxel:.6g}, bridge distance {bridge:.6g}"
            if notes:
                summary += " (" + ", ".join(notes) + ")"
            report({'WARNING'} if problem or any("excluded" in n for n in notes) else {'INFO'}, summary)
        if not preview:
            body.pop("fascia_fit_failure", None)
            clear_envelopes(context, body)
        return {'FINISHED'}
    except (ValueError, RuntimeError, ImportError, TypeError) as exc:
        if collection:
            delete_collection(collection)
        for obj in selected:
            obj.select_set(True)
        context.view_layer.objects.active = active
        report({'ERROR'}, f"{stage}: {exc}")
        return {'CANCELLED'}


def copy_character_inputs(source, target):
    for name in ("skeleton", "muscles", *GenerationSettings.__annotations__):
        setattr(target, name, getattr(source, name))


def character_body(context):
    # Buttons supply their own card. Preserve the existing Python operator API.
    tool = getattr(context, "character_tool", None)
    if tool is not None:
        return tool.body
    return context.scene.blendphys_character


class OBJECT_OT_blendphys_generate(Operator):
    """Build fascia, fat and skin for this character"""

    bl_idname = "object.blendphys_generate"
    bl_label = "Generate Body"
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        body = character_body(context)
        return context.mode == 'OBJECT' and body is not None and not body.blendphys_setup.generated

    def execute(self, context):
        body = character_body(context)
        options = getattr(context, "character_tool", None) or body.blendphys_setup
        try:
            parts = anatomy_parts(context, body, inputs=options)
        except ValueError as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        return generate_body(context, body, parts, options, self.report, configured=True)


def rest_signature(obj):
    """Detect direct edits to the generated mesh, independent of evaluated simulation motion."""
    from hashlib import blake2b
    import numpy as np

    coords = np.empty(len(obj.data.vertices) * 3, dtype=np.float32)
    obj.data.vertices.foreach_get("co", coords)
    return blake2b(coords, digest_size=16).hexdigest()


def remember_rest_meshes(layers):
    for obj in layers:
        obj["fascia_rest_signature"] = rest_signature(obj)


def show_body(context, body, editing):
    setup = body.blendphys_setup
    for obj in (body, setup.skin, setup.fat, setup.fascia):
        if not obj or obj.name not in context.view_layer.objects:
            raise ValueError("Restore the character layers in this view layer")
    for obj in (setup.fat, setup.fascia):
        obj.hide_set(True)
    body.hide_set(not editing)
    setup.skin.hide_set(editing)
    make_active(context, body if editing else setup.skin)
    setup.editing = editing


class OBJECT_OT_edit_body_sculpt(Operator):
    """Switch between the source sculpt and the generated skin without rebuilding"""

    bl_idname = "object.edit_body_sculpt"
    bl_label = "Edit Body Sculpt"
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        body = character_body(context)
        return context.mode == 'OBJECT' and body is not None and body.blendphys_setup.generated

    def execute(self, context):
        body = character_body(context)
        try:
            show_body(context, body, not body.blendphys_setup.editing)
        except ValueError as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}


def regeneration_key(context, body, live, losses):
    """Reject acceptance of an earlier warning if the target or its inputs changed."""
    setup = body.blendphys_setup
    objects = (body, *live, *anatomy_parts(context, body))
    return (tuple((obj.session_uid, obj.data.session_uid, rest_signature(obj), obj.matrix_world.copy())
                  for obj in objects),
            tuple(getattr(setup, name) for name in GenerationSettings.__annotations__), tuple(losses))


class OBJECT_OT_regenerate_body(Operator):
    """Rebuild fascia, fat and skin using this character's current sculpt and collections"""

    bl_idname = "object.regenerate_body"
    bl_label = "Regenerate Body"
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        # Blender polls again when accepting a dialog, without the card context.
        if context.area and context.area.type == 'TOOLS' and not getattr(context, "character_tool", None):
            return context.mode == 'OBJECT' and any(
                item.character.body and item.character.body.blendphys_setup.generated
                for item in context.scene.blendphys_tools
            )
        return OBJECT_OT_edit_body_sculpt.poll(context)

    def invoke(self, context, event):
        return self.rebuild(context, interactive=True)

    def execute(self, context):
        return self.rebuild(context, interactive=False)

    def draw(self, context):
        from textwrap import wrap

        self.layout.label(text="These edits may be lost or need touch-ups", icon='ERROR')
        for loss in self.warning[-1]:
            for i, line in enumerate(wrap(loss, width=58)):
                self.layout.label(text=line, icon='DOT' if i == 0 else 'BLANK1', translate=False)

    def rebuild(self, context, interactive):
        body = character_body(context)
        # A confirmation popup may no longer have its originating layout context.
        if hasattr(self, "tool_body_uid"):
            body = next((obj for obj in context.scene.objects if obj.session_uid == self.tool_body_uid), None)
        elif context.area and context.area.type == 'TOOLS' and not getattr(context, "character_tool", None):
            body = None
        if not body or not body.blendphys_setup.generated or context.mode != 'OBJECT':
            self.report({'ERROR'}, "Choose a generated character and run Regenerate again")
            return {'CANCELLED'}
        try:
            with replacement_layers(context, body) as replacement:
                if isinstance(replacement, bpy.types.Object):
                    report_missing_fat(body, replacement, self.report)
                    return {'FINISHED'}
                live, layers, deform, losses = replacement
                for obj in live:
                    if obj.get("fascia_rest_signature", "") and obj["fascia_rest_signature"] != rest_signature(obj):
                        losses.append(f"{obj.name}: edits to generated geometry")
                key = regeneration_key(context, body, live, losses) if losses or hasattr(self, "warning") else None
                if interactive and losses:
                    # Discard the temporary build before showing the dialog. Cancel leaves no IDs.
                    self.warning = key
                    if getattr(context, "character_tool", None) is not None:
                        self.tool_body_uid = body.session_uid
                    return context.window_manager.invoke_props_dialog(
                        self, width=480, title=f"Regenerate Body?  ·  {body.name}", confirm_text="Regenerate Anyway")
                if getattr(self, "warning", key) != key:
                    raise ValueError("Character or warnings changed. Run Regenerate again")
                if losses and not hasattr(self, "warning"):
                    raise ValueError("Confirm in the Tools editor: " + ", ".join(losses))
                install_layers(context, live, layers, deform)
                remember_rest_meshes(live)
            body.pop("fascia_fit_failure", None)
            clear_envelopes(context, body)
            show_body(context, body, False)
        except (ValueError, RuntimeError, ImportError, TypeError) as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        self.report({'INFO'}, f"Regenerated {body.name}")
        return {'FINISHED'}


def fat_rig(skin):
    if not skin or skin.type != 'MESH':
        return None
    for deform in skin.modifiers:
        if deform.type != 'DEFORM_POINTS' or not deform.target or not deform.is_bound:
            continue
        fat = deform.target
        for sim in fat.modifiers:
            if sim.type != 'TETRAHEDRAL_SOFT_BODY':
                continue
            for link in sim.attachments:
                if (link.mode == 'SURFACE_SLIDE' and link.target and "fascia_voxel_size" in link.target
                        and link.vertex_group == "Inner Shell" and link.slide_group == "Slide Freedom"):
                    return deform, fat, link.target
    return None


@contextmanager
def replacement_layers(context, body):
    """Build and check disposable layers without publishing them to a physics group."""
    setup = body.blendphys_setup
    live = (setup.skin, setup.fat, setup.fascia)
    if not all(obj and obj.is_editable and obj.name in context.view_layer.objects for obj in live):
        raise ValueError("The character needs all three editable layers in this view layer")
    if len(set(live)) != 3 or body in live:
        raise ValueError("Invalid character layer references")
    for obj in bpy.data.objects:
        if obj != body and obj.get("blendphys_setup") and obj.blendphys_setup.skin == setup.skin:
            raise ValueError(f"{body.name} and {obj.name} share the same rig. Give each sculpt its own setup")
    if any(obj.get("fascia_resize_skin") == setup.skin for obj in bpy.data.objects):
        raise ValueError("Finish or cancel the Fat Tet Size preview first")
    deform, fat, sheet = check_resize(context, setup.skin, rebuilding=True)
    if (fat, sheet) != live[1:]:
        raise ValueError("The saved rig no longer matches the skin binding")
    parts = anatomy_parts(context, body)
    group, bones = validate_anatomy(context, body, parts)
    groups = context.scene.physics_groups
    for layer in (fat, sheet):
        if next((g for g in groups if any(m.object == layer for m in g.members)), groups[0]) != group:
            raise ValueError("Keep the fascia, fat and muscles in the same physics group")
    active = context.view_layer.objects.active
    selected = list(context.selected_objects)
    collection = bpy.data.collections.new("Temporary body layers")
    context.scene.collection.children.link(collection)
    try:
        geom, keep, candidate, volume, binding, problem, voxel = prepare_layers(
            context, collection, body, parts, setup, [])
        if problem == CLEARANCE_ISSUE:
            # Restore selection before replacing a previous wire mesh that may itself be selected.
            for obj in selected:
                obj.select_set(True)
            context.view_layer.objects.active = active
            show_envelope(context, collection, body, candidate)
            collection = None  # The editable wire mesh now belongs to the scene.
            yield candidate
            return
        if problem:
            raise ValueError(problem)
        skin = build_rig(context, collection, candidate, body, volume, binding,
                         [(o, geom[o]) for o in bones], voxel, keep)
        layers = (skin, volume, candidate)
        anchors = {link.vertex_group for link in cloth_modifier(sheet).attachments
                   if link.vertex_group.startswith("Anchor - ")}
        losses = transfer_layer(setup.skin, skin)
        losses.extend(transfer_layer(fat, volume, volume=True))
        losses.extend(transfer_layer(sheet, candidate, structural=anchors | {"Adjusted Clearance"}))
        new_targets = {a.target for a in cloth_modifier(candidate).attachments}
        for link in cloth_modifier(sheet).attachments:
            if link.vertex_group in anchors and link.target not in new_targets:
                losses.append(f"{sheet.name}: {link.vertex_group} attachment")
        yield live, layers, deform, losses
    finally:
        if collection:
            delete_collection(collection)
            for obj in selected:
                obj.select_set(True)
            context.view_layer.objects.active = active


def cloth_modifier(sheet):
    cloth = next((mod for mod in sheet.modifiers if mod.type == 'CLOTH'), None)
    if not cloth:
        raise ValueError("Missing fascia cloth modifier")
    return cloth


def sync_anchors(sheet, candidate):
    links = cloth_modifier(sheet).attachments
    existing = {link.target: link for link in links if link.vertex_group.startswith("Anchor - ")}
    added = []
    renamed = []
    try:
        for anchor in cloth_modifier(candidate).attachments:
            link = existing.pop(anchor.target, None)
            if link is None:
                link = links.new()
                added.append(link)
                link.target = anchor.target
                link.max_distance = anchor.max_distance
            else:
                renamed.append((link, link.vertex_group))
            link.vertex_group = anchor.vertex_group
    except Exception:
        for link in added:
            links.remove(link)
        for link, name in renamed:
            link.vertex_group = name
        raise
    for link in existing.values():
        links.remove(link)

@contextmanager
def backup_binding(skin, deform):
    """Keep a copy of the exact old binding in case even rebinding the old mesh fails."""
    name = deform.name
    index = skin.modifiers.find(name)
    active = skin.modifiers.active
    if bpy.ops.object.modifier_copy(modifier=name) != {'FINISHED'}:
        raise ValueError("Could not back up the display skin binding")
    backup = skin.modifiers[index + 1]
    enabled = backup.show_viewport
    backup.show_viewport = False
    try:
        if not backup.is_bound:
            raise ValueError("Could not preserve the original display skin binding")
        yield
    except Exception:
        if not deform.is_bound and backup.is_bound:
            # Keeping the original name also keeps animation paths pointing to the same slot.
            if active == deform:
                active = backup
            skin.modifiers.remove(deform)
            backup.name = name
            backup.show_viewport = enabled
            backup = None
        raise
    finally:
        if backup:
            skin.modifiers.remove(backup)
        if active:
            skin.modifiers.active = active


def install_layers(context, live, layers, deform):
    """Keep live object IDs and modifiers. Only dispose of old meshes after a successful bind."""
    skin, fat, sheet = live
    old = [(obj.data, obj.matrix_world.copy()) for obj in live]
    walls = fat.get("fascia_rest_walls")
    with context.temp_override(object=skin, active_object=skin), backup_binding(skin, deform):
        bind_skin(deform)
        if deform.is_bound:
            raise ValueError("Could not release the existing skin binding")
        try:
            for obj, new in zip(live, layers):
                obj.data = new.data
                obj.matrix_world = new.matrix_world
            context.view_layer.update()
            bind_skin(deform)
            if not deform.is_bound:
                raise ValueError("Could not rebind the display skin")
            sync_anchors(sheet, layers[2])
        except Exception:
            if deform.is_bound:
                bind_skin(deform)
            for obj, (mesh, matrix) in zip(live, old):
                obj.data = mesh
                obj.matrix_world = matrix
            context.view_layer.update()
            bpy.ops.object.deform_points_bind(modifier=deform.name)
            raise
    for obj, new in zip(live[1:], layers[1:]):
        for key in ("fascia_rest_walls", "fascia_tet_size", "fascia_voxel_size",
                    "fascia_bridge_distance", "fascia_regularized_wall"):
            if key in new:
                obj[key] = new[key]
            elif key in obj:
                del obj[key]
        obj.update_tag(refresh={'DATA'})
    for mesh in [walls, *(mesh for mesh, _ in old)]:
        if mesh and not mesh.users:
            bpy.data.meshes.remove(mesh)


def check_resize(context, skin, *, rebuilding=False):
    rig = fat_rig(skin)
    if not rig:
        raise ValueError("Select the bound display skin of a generated fascia rig")
    deform, fat, sheet = rig
    if not all(name in fat.vertex_groups for name in ("Inner Shell", "Outer Shell", "Slide Freedom")):
        raise ValueError("The fat layer is missing its generated shell or slide groups")
    groups = context.scene.physics_groups
    group = next((g for g in groups if any(m.object == fat for m in g.members)), groups[0])
    if (context.scene.frame_current_final != group.effective_frame_start or group.point_cache.is_baked
            or group.point_cache.is_baking or (context.screen and context.screen.is_animation_playing)):
        raise ValueError("Stop playback and return to the start frame of the unbaked fat group")
    if not skin.is_editable or not fat.is_editable or fat.data.users > 1:
        raise ValueError("Use a local rig with a single-user fat mesh")
    if fat.data.shape_keys and not rebuilding:
        raise ValueError("Resizing needs a fat mesh without shape keys")
    if any(m.type == 'DEFORM_POINTS' and m.target == fat and m != deform and m.is_bound
           for obj in bpy.data.objects for m in obj.modifiers):
        raise ValueError("Unbind additional Deform Points modifiers targeting the fat before resizing")
    return rig


def preview_modifier(obj):
    if obj and obj.get("fascia_resize_skin") and len(obj.modifiers) == 1:
        tet = obj.modifiers[0]
        if tet.type == 'TETRAHEDRALIZE' and tet.method == 'CONFORM':
            return tet
    return None


class OBJECT_OT_adjust_fat_tet_size(Operator):
    """Preview tetrahedron spacing on the original fat walls without changing the simulated rig"""

    bl_idname = "object.adjust_fat_tet_size"
    bl_label = "Adjust Fat Tet Size"
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT' and fat_rig(context.object) is not None

    def execute(self, context):
        skin = context.object
        try:
            _, fat, _ = check_resize(context, skin)
        except ValueError as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        for obj in context.view_layer.objects:
            if obj.get("fascia_resize_skin") == skin:
                make_active(context, obj)
                return {'FINISHED'}
        walls = fat.get("fascia_rest_walls")
        if walls:
            preview = bpy.data.objects.new("Fat sizing preview", walls.copy())
            context.scene.collection.objects.link(preview)
        else:
            # Older generated rigs only retained their applied mesh. Use the
            # two boundary surfaces, ignoring interior points and loose edges.
            mesh = fat.data
            used = sorted({i for p in mesh.polygons for i in p.vertices})
            remap = {i: j for j, i in enumerate(used)}
            preview = new_surface(context.scene.collection, "Fat sizing preview",
                                  [mesh.vertices[i].co[:] for i in used],
                                  [[remap[i] for i in p.vertices] for p in mesh.polygons])
        preview.matrix_world = fat.matrix_world.copy()
        preview.display_type = 'WIRE'
        preview.show_in_front = True
        preview.hide_render = True
        preview["fascia_resize_skin"] = skin
        preview["fascia_resize_fat"] = fat
        fat_modifier(preview, fat.get("fascia_tet_size", 0.0))
        make_active(context, preview)
        self.report({'INFO'}, "Adjust Fat Tet Size in the Item sidebar or Target Size in the modifier")
        return {'FINISHED'}


def same_topology(left, right):
    import numpy as np

    if (len(left.vertices), len(left.loops), len(left.polygons)) != (
            len(right.vertices), len(right.loops), len(right.polygons)):
        return False
    for attr, prop, width in (("loops", "vertex_index", 1), ("polygons", "loop_start", 1), ("edges", "vertices", 2)):
        values = [np.empty(len(getattr(mesh, attr)) * width, dtype=np.int32) for mesh in (left, right)]
        for mesh, array in zip((left, right), values):
            getattr(mesh, attr).foreach_get(prop, array)
        if not np.array_equal(*values):
            return False
    return True


def transfer_layer(old, new, *, volume=False, structural=()):
    """Transfer editable data in rest space. Never interpolate shell membership or bone anchors."""
    from mathutils.kdtree import KDTree

    losses = set()
    exact = same_topology(old.data, new.data)
    if volume:
        structural = {"Inner Shell", "Outer Shell"}
    groups = {}
    existing = set(new.vertex_groups.keys())
    for group in old.vertex_groups:
        if group.name in structural:
            continue
        target = new.vertex_groups.get(group.name) or new.vertex_groups.new(name=group.name)
        target.lock_weight = group.lock_weight
        groups[group.index] = target

    def region(obj, v):
        if volume:
            for g in v.groups:
                name = obj.vertex_groups[g.group].name
                if name in structural and g.weight > 0:
                    return name
        return None

    def weights(vertex, key):
        result = {g.group: g.weight for g in vertex.groups if g.group in groups}
        if volume and key == "Inner Shell":
            result.setdefault(old.vertex_groups["Slide Freedom"].index, 0)
        return result

    def is_slide(name):
        return volume and name == "Slide Freedom"

    sources = {}
    painted = set()
    for v in old.data.vertices:
        key = region(old, v)
        sources.setdefault(key, []).append(v)
        for index, value in weights(v, key).items():
            name = groups[index].name
            if value != (1 if is_slide(name) else 0):
                painted.add((key, name))
    trees = {}
    for key, vertices in sources.items():
        if exact and not volume:
            continue
        tree = KDTree(len(vertices))
        for v in vertices:
            tree.insert(old.matrix_world @ v.co, v.index)
        tree.balance()
        trees[key] = tree

    # Warn when the match lies farther away than the longest incident edge.
    spacing = {}
    if not exact:
        transform = old.matrix_world.to_3x3()
        for edge in old.data.edges:
            i, j = edge.vertices
            length = (transform @ (old.data.vertices[i].co - old.data.vertices[j].co)).length
            for index in (i, j):
                spacing[index] = max(spacing.get(index, 0), length)
    transferred = set()
    batches = {}
    for v in new.data.vertices:
        key = region(new, v)
        if exact and region(old, old.data.vertices[v.index]) == key:
            index, distance = v.index, 0
        elif key in trees:
            _, index, distance = trees[key].find(new.matrix_world @ v.co)
        else:
            continue
        for source, weight in weights(old.data.vertices[index], key).items():
            target = groups[source]
            if is_slide(target.name) and key != "Inner Shell":
                continue
            if weight != (1 if is_slide(target.name) else 0):
                transferred.add((key, target.name))
                if distance > spacing.get(index, 0):
                    losses.add(target.name)
            batches.setdefault((target.name, weight), []).append(v.index)
    for target in groups.values():
        if target.name in existing and not is_slide(target.name):
            target.remove(range(len(new.data.vertices)))
    for (name, weight), ids in batches.items():
        new.vertex_groups[name].add(ids, weight, 'REPLACE')
    losses.update(name for key, name in painted - transferred)

    transfer_materials_and_attributes(old, new, exact, losses)
    return [f"{old.name}: {name}" for name in sorted(losses)]


def transfer_materials_and_attributes(old, new, exact, losses):
    # Object-linked overrides remain on the live object when its mesh changes.
    indices = [p.material_index for p in old.data.polygons]
    new.data.materials.clear()
    for material in old.data.materials:
        new.data.materials.append(material)
    if exact:
        new.data.polygons.foreach_set("material_index", indices)
    elif any(indices):
        losses.add("face material assignments")
    if old.data.shape_keys:
        losses.add("shape keys")
    for attr in old.data.attributes:
        if attr.name.startswith(".") or attr.name in {"position", "material_index", "sharp_face", "sharp_edge"}:
            continue
        target = new.data.attributes.get(attr.name)
        if not exact:
            losses.add(attr.name)
            continue
        if not target:
            target = new.data.attributes.new(attr.name, attr.data_type, attr.domain)
        if (target.domain, target.data_type, len(target.data)) != (attr.domain, attr.data_type, len(attr.data)):
            losses.add(attr.name)
            continue
        if not attr.data:
            continue
        prop = next((name for name in ("value", "vector", "color") if hasattr(attr.data[0], name)), None)
        if not prop:
            losses.add(attr.name)
            continue
        for src, dst in zip(attr.data, target.data):
            setattr(dst, prop, getattr(src, prop))


def transfer_fat_groups(fat, candidate):
    """Keep generated labels exact and sample painted weights from the same wall."""
    from mathutils.kdtree import KDTree

    slide = candidate.vertex_groups.new(name="Slide Freedom")
    # Keep the original bind spots when inserting interior samples changes
    # cell quality. This includes both automatic tethers and hand-painted zeros.
    old_slide = fat.vertex_groups["Slide Freedom"].index
    slide_weights = {}

    for group in fat.vertex_groups:
        if group.name not in candidate.vertex_groups:
            candidate.vertex_groups.new(name=group.name)

    def partition(obj):
        shells = {obj.vertex_groups[name].index: name for name in ("Inner Shell", "Outer Shell")}
        regions = {"Inner Shell": [], "Outer Shell": [], None: []}
        for v in obj.data.vertices:
            region = next((shells[g.group] for g in v.groups if g.group in shells and g.weight > 0), None)
            regions[region].append(v)
        return regions

    sources = partition(fat)
    for region, vertices in partition(candidate).items():
        old = sources[region]
        if not old:
            continue
        tree = KDTree(len(old))
        for v in old:
            tree.insert(v.co, v.index)
        tree.balance()
        for v in vertices:
            _, index, _ = tree.find(v.co)
            weights = fat.data.vertices[index].groups
            if region == "Inner Shell":
                painted = next((g.weight for g in weights if g.group == old_slide), 0.0)
                slide_weights.setdefault(painted, []).append(v.index)
            for weight in weights:
                name = fat.vertex_groups[weight.group].name
                if name in {"Inner Shell", "Outer Shell", "Slide Freedom"}:
                    continue
                candidate.vertex_groups[name].add([v.index], weight.weight, 'REPLACE')
    for weight, ids in slide_weights.items():
        slide.add(ids, weight, 'REPLACE')


def apply_fat_preview(context, preview, skin, fat, deform):
    # Applying the modifier creates the inner and outer vertex groups that
    # are absent from the evaluated wire preview. Keep that preview editable.
    candidate = preview.copy()
    candidate.data = preview.data.copy()
    context.scene.collection.objects.link(candidate)
    try:
        apply_modifier(context, candidate, candidate.modifiers[0])
        mesh = candidate.data
        validate_volume(candidate, True)
        transfer_fat_groups(fat, candidate)
        old = fat.data
        with context.temp_override(object=skin, active_object=skin):
            bpy.ops.object.deform_points_bind(modifier=deform.name)
            try:
                fat.data = mesh
                context.view_layer.update()
                bpy.ops.object.deform_points_bind(modifier=deform.name)
                if not deform.is_bound:
                    raise ValueError("Could not rebind the display skin")
            except Exception:
                fat.data = old
                context.view_layer.update()
                if not deform.is_bound:
                    bpy.ops.object.deform_points_bind(modifier=deform.name)
                raise
        fat["fascia_tet_size"] = preview_modifier(preview).target_size
        for obj in context.scene.objects:
            if obj.get("blendphys_setup") and obj.blendphys_setup.fat == fat:
                obj.blendphys_setup.fat_tet_size = fat["fascia_tet_size"]
                remember_rest_meshes((fat,))
        if not fat.get("fascia_rest_walls"):
            fat["fascia_rest_walls"] = preview.data
        if not old.users:
            bpy.data.meshes.remove(old)
    finally:
        delete_object(candidate)


class OBJECT_OT_apply_fat_tet_size(Operator):
    """Validate the preview and rebind the display skin to the resized fat volume"""

    bl_idname = "object.apply_fat_tet_size"
    bl_label = "Apply Fat Tet Size"
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT' and preview_modifier(context.object) is not None

    def execute(self, context):
        preview = context.object
        skin = preview["fascia_resize_skin"]
        try:
            deform, fat, _ = check_resize(context, skin)
            if fat != preview.get("fascia_resize_fat") or fat.matrix_world != preview.matrix_world:
                raise ValueError("Rig or transform changed. Cancel and restart the sizing preview")
            apply_fat_preview(context, preview, skin, fat, deform)
        except (ValueError, RuntimeError) as exc:
            self.report({'ERROR'}, f"{exc}. Try a larger size or cancel the preview")
            return {'CANCELLED'}
        delete_object(preview)
        make_active(context, skin)
        return {'FINISHED'}


class OBJECT_OT_cancel_fat_tet_size(Operator):
    """Discard the wire preview and keep the original rig"""

    bl_idname = "object.cancel_fat_tet_size"
    bl_label = "Cancel Fat Tet Size"
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT' and context.object and "fascia_resize_skin" in context.object

    def execute(self, context):
        preview = context.object
        skin = preview.get("fascia_resize_skin")
        delete_object(preview)
        if skin and skin.name in context.view_layer.objects:
            make_active(context, skin)
        return {'FINISHED'}


def tet_count(mesh):
    import numpy as np

    cells = mesh.attributes.get(".blendphys_tet_ab")
    if cells is None:
        return 0
    pairs = np.empty(len(cells.data) * 2, dtype=np.int32)
    cells.data.foreach_get("value", pairs)
    return int(np.count_nonzero(pairs[::2] >= 0))


class VIEW3D_PT_fat_tet_size(bpy.types.Panel):
    bl_label = "Fat Volume"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Item"

    @classmethod
    def poll(cls, context):
        obj = context.object
        return obj and context.mode == 'OBJECT' and ("fascia_resize_skin" in obj or fat_rig(obj) is not None)

    def draw(self, context):
        layout = self.layout
        obj = context.object
        if "fascia_resize_skin" not in obj:
            _, fat, _ = fat_rig(obj)
            size = fat.get("fascia_tet_size", 0.0)
            layout.label(text=f"Fat Tet Size: {size:.5g}" if size else "Fat Tet Size: Auto")
            layout.label(text=f"{tet_count(fat.data):,} tetrahedra")
            layout.operator("object.adjust_fat_tet_size")
            return
        tet = preview_modifier(obj)
        if tet:
            layout.prop(tet, "target_size", text="Fat Tet Size")
            layout.label(text="Zero disables interior refinement")
            mesh = obj.evaluated_get(context.evaluated_depsgraph_get()).data
            count = tet_count(mesh)
            if count:
                layout.label(text=f"{count:,} tetrahedra")
                layout.operator("object.apply_fat_tet_size", text="Apply and Rebind", icon='CHECKMARK')
            else:
                layout.label(text="No volume. Try a larger size", icon='ERROR')
        layout.operator("object.cancel_fat_tet_size", text="Cancel", icon='X')


classes = (
    BlendPhysCharacter,
    OBJECT_OT_blendphys_generate,
    OBJECT_OT_edit_body_sculpt,
    OBJECT_OT_regenerate_body,
    OBJECT_OT_generate_fascia_fat,
    OBJECT_OT_adjust_fat_tet_size,
    OBJECT_OT_apply_fat_tet_size,
    OBJECT_OT_cancel_fat_tet_size,
    VIEW3D_PT_fat_tet_size,
)
