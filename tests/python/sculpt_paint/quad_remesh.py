# SPDX-License-Identifier: GPL-2.0-or-later
"""Generated Quad Copy fixtures. Run with factory startup and -- [case ...]."""

from collections import Counter, defaultdict
from math import cos, sin, tau
from pathlib import Path
import sys
import tempfile

import bpy
import numpy as np
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).parent))
from native_sculpt import clay_compare, line, positions, set_view3d_context_override


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.ed.undo_push()


def component_count(graph):
    unseen = set(graph)
    count = 0
    while unseen:
        count += 1
        pending = [unseen.pop()]
        while pending:
            for vertex in graph[pending.pop()]:
                if vertex in unseen:
                    unseen.remove(vertex)
                    pending.append(vertex)
    return count


def check_quads(mesh, *, loops=0, parts=1):
    xyz = positions(mesh)
    assert np.isfinite(xyz).all() and len(mesh.polygons)
    faces = [tuple(face.vertices) for face in mesh.polygons]
    assert all(len(f) == len(set(f)) == 4 for f in faces)
    edges = Counter((a, b) for f in faces for a, b in zip(f, f[1:] + f[:1]))
    assert max(edges.values()) == 1, "Duplicate directed edge or inconsistent winding"
    graph, rim = defaultdict(set), defaultdict(set)
    for a, b in edges:
        graph[a].add(b)
        graph[b].add(a)
        if (b, a) not in edges:
            rim[a].add(b)
            rim[b].add(a)
    assert len(graph) == len(xyz), "Loose vertices"
    assert component_count(graph) == parts, "Disconnected pieces changed"
    assert all(len(n) == 2 for n in rim.values()) and component_count(rim) == loops, "Broken rim"
    corners = xyz[np.asarray(faces)].astype(np.float64)
    sides = np.roll(corners, -1, axis=1) - corners
    normals = np.cross(sides, np.roll(sides, -1, axis=1))
    assert np.all(np.einsum("ijk,ik->ij", normals, normals.sum(axis=1)) > 0), "Folded quad"
    tree = BVHTree.FromPolygons(xyz.tolist(), faces)
    overlaps = [(i, j) for i, j in tree.overlap(tree)
                if i < j and set(faces[i]).isdisjoint(faces[j])]
    assert not overlaps, overlaps[:5]
    return xyz


def copy_surface(*, loops=0, parts=1, **options):
    source = bpy.context.object
    bpy.context.view_layer.update()
    matrix = source.matrix_world.copy()
    mesh = source.data
    original = positions(mesh)
    layers = mesh["_bp_sculpt_layers"].to_dict() if "_bp_sculpt_layers" in mesh else None
    existing = set(bpy.data.objects.keys())
    settings = dict(target_faces=500, symmetry='NONE', adaptivity=.5, guide_strength=.75)
    settings.update(options)
    assert bpy.ops.object.quad_copy('EXEC_DEFAULT', **settings) == {'FINISHED'}
    bpy.context.view_layer.update()
    assert bpy.context.object == source and source.data == mesh
    np.testing.assert_array_equal(original, positions(mesh))
    if layers is not None:
        assert mesh["_bp_sculpt_layers"].to_dict() == layers, "Changed source sculpt layers"
    created, = set(bpy.data.objects.keys()) - existing
    result = bpy.data.objects[created]
    assert created.startswith("Quad Copy") and result.data != mesh and not result.modifiers
    assert "_bp_sculpt_layers" not in result.data
    np.testing.assert_allclose(result.matrix_world, matrix, atol=1e-5)
    if settings.get("strict"):
        assert len(result.data.polygons) <= settings["target_faces"]
    xyz = check_quads(result.data, loops=loops, parts=parts)
    print("Quad Copy", created, len(result.data.polygons), "quads", flush=True)
    return result, xyz


def regular():
    reset()
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=4)
    source = bpy.context.object
    source.name = "Layer source"
    source.location = (1, -2, 3)
    source.rotation_euler = (.35, -.7, .15)
    source.scale = (1.2, 1, .9)
    mesh = source.data
    height = mesh.attributes.new("Height", 'FLOAT', 'POINT')
    height.data.foreach_set("value", np.ones(len(mesh.vertices), np.float32))
    sets = mesh.attributes.new(".sculpt_face_set", 'INT', 'FACE')
    labels = np.asarray([1 + (face.center.z > 0) for face in mesh.polygons], np.int32)
    sets.data.foreach_set("value", labels)
    bpy.ops.object.mode_set(mode='SCULPT')
    edit = bpy.ops.sculpt.layer_edit
    assert edit(action='HEIGHT', name="Form", attribute="Height", height_scale=.4) == {'FINISHED'}
    edit(action='EDIT', influence=.5)
    bpy.ops.paint.mask_flood_fill(mode='VALUE', value=.5)
    edit(action='MASK')
    bpy.ops.paint.mask_flood_fill(mode='VALUE', value=0.)
    edit(action='HEIGHT', name="Detail", attribute="Height", height_scale=.18)
    bpy.ops.paint.mask_flood_fill(mode='VALUE', value=.25)

    def verify_radius(expected, **options):
        np.testing.assert_allclose(np.mean(np.linalg.norm(positions(mesh), axis=1)), expected, atol=.005)
        ob, xyz = copy_surface(**options)
        np.testing.assert_allclose(np.mean(np.linalg.norm(xyz, axis=1)), expected, atol=.04)
        return ob.name, xyz

    name, saved = verify_radius(1.28, use_face_sets=True)
    edit(action='VISIBILITY')
    verify_radius(1.10)
    edit(action='VISIBILITY')
    edit(action='SOLO')
    verify_radius(1.18)
    edit(action='SOLO')
    actual = np.empty_like(labels)
    mesh.attributes[".sculpt_face_set"].data.foreach_get("value", actual)
    np.testing.assert_array_equal(labels, actual)
    mask = np.empty(len(mesh.vertices), np.float32)
    mesh.attributes[".sculpt_mask"].data.foreach_get("value", mask)
    np.testing.assert_allclose(mask, .25)
    np.testing.assert_array_equal(positions(bpy.data.objects[name].data), saved)
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / "quad_copy.blend")
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
        np.testing.assert_array_equal(positions(bpy.data.objects[name].data), saved)
        assert len(bpy.data.objects["Layer source"].data["_bp_sculpt_layers"]["order"]) == 2
    print("PASS regular layer mix, Face Sets, mask, placement and reload", flush=True)


def multires():
    mesh, _, brush, _ = clay_compare.setup("Clay", "flat", 17)
    bpy.ops.object.mode_set(mode='OBJECT')
    source = bpy.context.object
    modifier = source.modifiers.new("Multires", 'MULTIRES')
    for _ in range(3):
        bpy.ops.object.multires_subdivide(modifier=modifier.name)
    modifier.levels = 1
    modifier.sculpt_levels = 2
    modifier.render_levels = 3
    bpy.ops.object.mode_set(mode='SCULPT')
    context = bpy.context.copy()
    set_view3d_context_override(context)
    edit = bpy.ops.sculpt.layer_edit
    assert edit(action='ADD', name="Seam ridge") == {'FINISHED'}
    # A completed stroke across several coarse faces must already be visible.
    line(brush, context, scale=.48, y=.08)
    copy, ridge = copy_surface(loops=1, target_faces=800)
    assert ridge[:, 2].max() > .005, "Captured the undeformed cage instead of the live grids"
    np.testing.assert_array_equal(positions(mesh)[:, 2], 0.)
    assert (modifier.levels, modifier.sculpt_levels, modifier.render_levels) == (1, 2, 3)
    edit(action='VISIBILITY')
    _, hidden = copy_surface(loops=1, target_faces=800)
    assert np.max(np.abs(hidden[:, 2])) < .001, "Hidden layer still present"
    edit(action='VISIBILITY')
    modifier.sculpt_levels = 0
    bpy.context.view_layer.update()
    _, level_zero = copy_surface(loops=1)
    assert np.max(np.abs(level_zero[:, 2])) < .001
    np.testing.assert_array_equal(positions(copy.data), ridge)
    assert len(mesh["_bp_sculpt_layers"]["order"]) == 1
    print("PASS Multires live ridge, seam stitching, visibility, level zero and independent copy", flush=True)


def from_faces(points, faces):
    mesh = bpy.data.meshes.new("Fixture")
    mesh.from_pydata(points, [], faces)
    mesh.update()
    ob = bpy.data.objects.new("Source", mesh)
    bpy.context.collection.objects.link(ob)
    bpy.context.view_layer.objects.active = ob
    ob.select_set(True)
    return ob


def geometry():
    reset()
    # Open cuff with two rims. The odd strict maximum applies after mirroring.
    points, faces = [], []
    n = 48
    for j in range(17):
        for i in range(n):
            angle = tau*i/n
            r = 1 + .08*cos(4*angle) + .04*cos(angle)
            points.append((r*cos(angle), r*sin(angle), j/8 - 1))
            if j:
                a = j*n + i
                b = j*n + (i+1) % n
                faces.append((a-n, b-n, b, a))
    source = from_faces(points, faces)
    # This cuff differs by more than openclare's two percent tolerance.
    # Mirroring it silently would discard the artist's intentional asymmetry.
    rejected("not the same on both sides", target_faces=801, strict=True, symmetry='X')
    for k, vertex in enumerate(source.data.vertices):
        angle = tau * (k % n) / n
        r = 1 + .08*cos(4*angle)
        vertex.co.xy = (r*cos(angle), r*sin(angle))
    source.data.update()
    bpy.context.view_layer.update()
    result, xyz = copy_surface(loops=2, target_faces=801, strict=True, symmetry='X')
    assert len(result.data.polygons) % 2 == 0
    points = {tuple(p) for p in xyz}
    assert len(points) == len(xyz) and any(x == 0 for x, y, z in points)
    assert all((-x, y, z) in points for x, y, z in points), "Asymmetric result"
    reset()
    for x in (-1.05, 1.05):
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=3, location=(x, 0, 0))
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.object.join()
    copy_surface(parts=2, target_faces=801, strict=True)
    print("PASS welded X symmetry, two open rims, separate components and strict budget", flush=True)


def rejected(message="", **settings):
    before = set(bpy.data.objects.keys())
    try:
        result = bpy.ops.object.quad_copy('EXEC_DEFAULT', **settings)
    except RuntimeError as error:
        print("Rejected", str(error).strip(), flush=True)
        assert message in str(error) and "poll() failed" not in str(error), error
    else:
        assert not message and result == {'CANCELLED'}, result
    assert set(bpy.data.objects.keys()) == before


def invalid():
    for faces in [[(0, 1, 4)], [(0, 1, 2), (0, 1, 3)], [(0, 1, 2), (1, 0, 3), (0, 1, 5)]]:
        reset()
        ob = from_faces([(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, -1, 0), (2, 0, 0), (0, 0, 1)], faces)
        original = positions(ob.data)
        rejected(target_faces=100)
        np.testing.assert_array_equal(original, positions(ob.data))
    reset()
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=3)
    bpy.ops.object.mode_set(mode='SCULPT')
    bpy.ops.sculpt.dynamic_topology_toggle()
    assert bpy.context.object.use_dynamic_topology_sculpting
    rejected("Dyntopo", target_faces=500)
    assert bpy.context.object.use_dynamic_topology_sculpting
    bpy.ops.sculpt.dynamic_topology_toggle()
    print("PASS invalid topology and Dyntopo rejection", flush=True)


if __name__ == "__main__":
    cases = {test.__name__: test for test in (regular, multires, geometry, invalid)}
    requested = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    for case in requested or cases:
        cases[case]()
