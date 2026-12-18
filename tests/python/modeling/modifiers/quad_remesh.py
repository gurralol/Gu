# SPDX-FileCopyrightText: 2026 Blender Authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""On-demand Quad Remesh, stack evaluation and persistence of the last successful update."""

import tempfile
from pathlib import Path

import bpy


def evaluated(obj):
    return obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).data


def geometry(mesh):
    # Keep values, never references to evaluated data across a dependency graph update.
    return (tuple(tuple(v.co) for v in mesh.vertices), tuple(tuple(p.vertices) for p in mesh.polygons))


def check_quads(mesh, count, center):
    assert len(mesh.polygons) == count > 0
    assert len(mesh.vertices) - len(mesh.edges) + count == 2, "Expected a closed ellipsoid"
    directed = set()
    for face in mesh.polygons:
        corners = tuple(face.vertices)
        assert len(corners) == len(set(corners)) == 4 and face.area > 0
        directed.update(zip(corners, corners[1:] + corners[:1]))
    assert len(directed) == 4 * count
    assert all((b, a) in directed for a, b in directed), "Open edge or inconsistent winding"
    z = [v.co.z - center for v in mesh.vertices]
    assert -1.7 < min(z) < -1.3 and 1.3 < max(z) < 1.7, (center, min(z), max(z))


def displace(obj, name, offset):
    modifier = obj.modifiers.new(name, 'DISPLACE')
    modifier.direction = 'Z'
    modifier.mid_level = 0.0
    modifier.strength = offset
    return modifier


def update(obj, modifier):
    bpy.context.view_layer.objects.active = obj
    objects = set(bpy.data.objects.keys())
    data = obj.data
    source = geometry(data)
    assert bpy.ops.object.quad_remesh_update('EXEC_DEFAULT', modifier=modifier.name) == {'FINISHED'}
    bpy.context.view_layer.update()
    assert bpy.context.object == obj and set(bpy.data.objects.keys()) == objects
    assert obj.data == data and geometry(data) == source, "Update replaced the base mesh"
    assert modifier.quad_count > 0
    if modifier.strict:
        assert modifier.quad_count <= modifier.target_faces


def invalid_update(obj, modifier, previous):
    # Collapse an edge on the source. Reading the previous result as solver input would
    # hide this defect and incorrectly report success.
    a, b = obj.data.edges[0].vertices
    saved = obj.data.vertices[b].co.copy()
    obj.data.vertices[b].co = obj.data.vertices[a].co
    obj.data.update()
    broken = geometry(obj.data)
    assert geometry(evaluated(obj)) == previous
    try:
        status = bpy.ops.object.quad_remesh_update('EXEC_DEFAULT', modifier=modifier.name)
    except RuntimeError as error:
        assert "zero-area" in str(error).lower(), error
    else:
        assert status == {'CANCELLED'}, status
    assert geometry(obj.data) == broken, "Failed update modified the input"
    assert geometry(evaluated(obj)) == previous, "Failed update discarded the last result"
    assert modifier.quad_count == len(previous[1])
    obj.data.vertices[b].co = saved
    obj.data.update()


def test_quad_remesh():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=4)
    obj = bpy.context.object
    obj.name = "Ellipsoid"
    for vertex in obj.data.vertices:
        x, y, z = vertex.co
        vertex.co = (1.3 * x, 0.8 * y, 1.55 * z)
    obj.data.update()
    source = geometry(obj.data)
    upstream = displace(obj, "Before", 4.0)
    before = geometry(evaluated(obj))
    assert before != source

    remesh = obj.modifiers.new("Quad Remesh", 'QUAD_REMESH')
    quality = remesh.bl_rna.properties["quality"]
    assert quality.type == 'INT' and (quality.hard_min, quality.hard_max) == (1, 4)
    assert remesh.quality == 4
    remesh.target_faces = 500
    remesh.strict = True
    remesh.adaptivity = 0.5
    remesh.symmetry = 'NONE'
    remesh.use_face_sets = False
    remesh.guide_strength = 0.75
    assert remesh.bl_rna.properties["quad_count"].is_readonly
    assert remesh.quad_count == 0 and geometry(evaluated(obj)) == before

    # Both modifiers below Quad Remesh must run once, after the solve. The second offset
    # makes sampling the full evaluated stack distinguishable from sampling at the modifier.
    subdiv = obj.modifiers.new("After", 'SUBSURF')
    subdiv.subdivision_type = 'SIMPLE'
    subdiv.levels = 1
    downstream = displace(obj, "After subdivision", 9.0)
    update(obj, remesh)
    count = remesh.quad_count
    check_quads(evaluated(obj), 4 * count, 13.0)
    downstream.show_viewport = False
    subdiv.show_viewport = False
    check_quads(evaluated(obj), count, 4.0)
    first = geometry(evaluated(obj))
    obj.modifiers.remove(downstream)
    obj.modifiers.remove(subdiv)

    # A pending quality level must not replace the full-quality mesh on evaluation.
    remesh.quality = 2
    assert geometry(evaluated(obj)) == first and remesh.quad_count == count
    remesh.target_faces = 320
    remesh.strict = False
    remesh.adaptivity = 0.25
    remesh.symmetry = 'X'
    remesh.use_face_sets = True
    remesh.guide_strength = 0.25
    upstream.strength = -3.0
    bpy.context.scene.frame_set(12)
    assert geometry(evaluated(obj)) == first and remesh.quad_count == count
    remesh.show_viewport = False
    passthrough = geometry(evaluated(obj))
    assert passthrough[1] == source[1] and max(p[2] for p in passthrough[0]) < -1.0
    remesh.show_viewport = True
    assert geometry(evaluated(obj)) == first
    invalid_update(obj, remesh, first)
    assert geometry(obj.data) == source

    duplicate = obj.copy()
    duplicate.data = obj.data.copy()
    duplicate.name = "Independent"
    bpy.context.collection.objects.link(duplicate)
    duplicate.select_set(True)
    obj.select_set(False)
    other = duplicate.modifiers[remesh.name]
    assert geometry(evaluated(duplicate)) == first and other.quad_count == count
    assert other.quality == 2
    other.quality = 1
    other.symmetry = 'NONE'
    other.use_face_sets = False
    update(duplicate, other)
    assert other.quality == 1 and remesh.quality == 2
    check_quads(evaluated(duplicate), other.quad_count, -3.0)
    second = geometry(evaluated(duplicate))
    assert geometry(evaluated(obj)) == first and remesh.quad_count == count

    # Both objects have identical inputs but different committed geometry. Reloading must
    # restore both results, including the first object's deliberately outdated result.
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / "quad_remesh.blend")
        assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
        assert bpy.ops.wm.open_mainfile(filepath=path) == {'FINISHED'}
        obj = bpy.data.objects["Ellipsoid"]
        duplicate = bpy.data.objects["Independent"]
        remesh = obj.modifiers["Quad Remesh"]
        other = duplicate.modifiers["Quad Remesh"]
        assert remesh.quality == 2 and other.quality == 1
        assert remesh.symmetry == 'X' and remesh.use_face_sets and not remesh.strict
        assert remesh.target_faces == 320 and remesh.adaptivity == remesh.guide_strength == 0.25
        assert geometry(evaluated(obj)) == first and remesh.quad_count == count
        assert geometry(evaluated(duplicate)) == second and other.quad_count == len(second[1])
        assert geometry(obj.data) == geometry(duplicate.data) == source

        # Changing quality after reload and then applying must keep the level 1 result
        # until Update is explicitly requested, even when the upstream input also changes.
        other.quality = 3
        assert other.quality == 3 and remesh.quality == 2
        assert geometry(evaluated(duplicate)) == second and other.quad_count == len(second[1])
        bpy.context.view_layer.objects.active = duplicate
        duplicate.modifiers.remove(duplicate.modifiers["Before"])
        assert geometry(evaluated(duplicate)) == second
        assert bpy.ops.object.modifier_apply(modifier=other.name) == {'FINISHED'}
        assert not duplicate.modifiers and geometry(duplicate.data) == second
        assert geometry(obj.data) == source and geometry(evaluated(obj)) == first
        obj.modifiers.remove(remesh)
        assert geometry(evaluated(obj)) == passthrough

    print("PASS Quad Remesh modifier stack, explicit updates, failure retention, copy, reload and apply")


test_quad_remesh()
