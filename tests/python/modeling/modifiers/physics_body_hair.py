# SPDX-FileCopyrightText: 2026 Blender Authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Hair: a Curves object with the Strand modifier. Its guides swing with a moving head, settle,
and rest on the shoulders and on cloth. Pass -- CUDA to compare the groom on both devices."""

import math
import os
import sys
import tempfile
from time import perf_counter

import bpy
import numpy as np


def curve_points(obj, frame):
    bpy.context.scene.frame_set(frame)
    curves = obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
    out = np.empty((len(curves.points), 3))
    curves.points.foreach_get("position", out.ravel())
    matrix = np.array(obj.matrix_world)
    return out @ matrix[:3, :3].T + matrix[:3, 3]


def mesh_points(obj, frame=None):
    if frame is not None:
        bpy.context.scene.frame_set(frame)
    mesh = obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
    out = np.empty((len(mesh.vertices), 3))
    mesh.vertices.foreach_get("co", out.ravel())
    matrix = np.array(obj.matrix_world)
    return out @ matrix[:3, :3].T + matrix[:3, 3]


def play(last):
    for frame in range(1, last):
        bpy.context.scene.frame_set(frame)


def hair(name, roots, length=0.15, count=16, direction=(1.0, 0.0, 0.0)):
    """Straight guides from each root, sticking out sideways."""
    curves = bpy.data.hair_curves.new(name)
    curves.add_curves([count] * len(roots))
    direction = np.array(direction)
    positions = []
    for root in roots:
        for i in range(count):
            positions.append(np.array(root) + direction * length * i / (count - 1))
    curves.points.foreach_set("position", np.array(positions).ravel())
    obj = bpy.data.objects.new(name, curves)
    bpy.context.collection.objects.link(obj)
    return obj, count


def head_and_shoulders():
    """A head (a Collision sphere) above shoulders (a Collision plane)."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.1, location=(0, 0, 0.5))
    head = bpy.context.object
    head.modifiers.new("Collision", 'COLLISION')
    # A thin margin, since the roots sit on the scalp.
    head.collision.thickness_outer = 0.001
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0, 0, 0.3))
    shoulders = bpy.context.object
    shoulders.modifiers.new("Collision", 'COLLISION')
    return head, shoulders


def head_scene():
    """Unbound guides growing sideways from the top of the head."""
    head, shoulders = head_and_shoulders()
    guides, count = hair("Hair", [(0.0, -0.02, 0.6), (0.0, 0.02, 0.6)])
    strand = guides.modifiers.new("Strand", 'STRAND')
    # Hair bends far more easily than a cord, and air stops it quickly.
    strand.bending_compliance = 100000.0
    strand.damping = 5.0
    return head, shoulders, guides, strand, count


def check_supported():
    """Curves objects accept the Strand modifier."""
    _, _, guides, strand, _ = head_scene()
    assert strand is not None and strand.type == 'STRAND'


def check_settle():
    """Guides growing sideways from the top of the head fall, drape over it and settle, while
    their roots stay put."""
    head, _, guides, strand, count = head_scene()
    rest = curve_points(guides, 1)
    play(46)
    before = curve_points(guides, 46)
    final = curve_points(guides, 48)
    roots = [0, count]
    np.testing.assert_allclose(final[roots], rest[roots], atol=1e-6)
    # A 15 cm guide draped over a 10 cm head drops a few centimeters, not its whole length.
    tips = [count - 1, 2 * count - 1]
    assert (final[tips, 2] < 0.6 - 0.04).all(), final[tips]
    assert np.abs(final - before).max() < 0.002, np.abs(final - before).max()
    lengths = np.linalg.norm(np.diff(final[:count], axis=0), axis=1).sum()
    assert abs(lengths - 0.15) < 0.005, lengths
    # The guides lie on the head instead of passing through it.
    distance = np.linalg.norm(final - [0, 0, 0.5], axis=1)
    assert distance.min() > 0.1, distance.min()


def check_follow_head():
    """Moving the head and its hair together carries the roots along, and the guides swing."""
    head, _, guides, strand, count = head_scene()
    for obj in (head, guides):
        obj.keyframe_insert("location", frame=1)
        obj.location.x += 0.1
        obj.keyframe_insert("location", frame=12)
    play(12)
    moved = curve_points(guides, 12)
    roots = [0, count]
    np.testing.assert_allclose(moved[roots, 0], [0.1, 0.1], atol=1e-6)
    # The tips lag behind the roots while the head moves.
    tips = [count - 1, 2 * count - 1]
    assert (moved[tips, 0] < 0.1 + 0.1).all()


def check_rest_on_cloth():
    """A long guide growing sideways from the head falls onto a cloth sheet held above the
    shoulders and rests on it."""
    head, shoulders, guides, strand, count = head_scene()
    bpy.data.objects.remove(guides)
    guides, count = hair("Long", [(0.05, 0.0, 0.40)], length=0.2, direction=(1, 0, 0))
    guides.modifiers.new("Strand", 'STRAND').bending_compliance = 100000.0
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=9, y_subdivisions=9, size=0.4,
                                    location=(0.15, 0, 0.35))
    sheet = bpy.context.object
    group = sheet.vertex_groups.new(name="Edges")
    group.add([v.index for v in sheet.data.vertices
               if max(abs(v.co.x), abs(v.co.y)) > 0.199], 1.0, 'REPLACE')
    cloth = sheet.modifiers.new("Cloth", 'CLOTH')
    cloth.settings.vertex_group_mass = "Edges"
    play(40)
    strands = curve_points(guides, 40)
    cloth_points = mesh_points(sheet, 40)
    near = np.linalg.norm(cloth_points[:, :2] - [0.15, 0.0], axis=1) < 0.05
    assert strands[:, 2].min() > cloth_points[near, 2].min() - 0.002, (
        strands[:, 2].min(), cloth_points[near, 2].min())


def check_tip_attachment(mask):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    obj, count = hair("Guides", [(0, -0.02, 0), (0, 0.02, 0)])
    strand = obj.modifiers.new("Strand", 'STRAND')
    strand.use_collision = False
    strand.bending_compliance = 100000.0
    bpy.ops.mesh.primitive_plane_add(size=0.1, location=(0.15, 0, 0),
                                     rotation=(0, math.pi / 2, 0))
    target = bpy.context.object
    target.modifiers.new("Anchor", 'COLLISION')
    target.keyframe_insert("location", frame=1)
    target.location.z = 0.025
    target.keyframe_insert("location", frame=12)
    attachment = strand.attachments.new()
    attachment.target = target
    attachment.max_distance = 0.002
    if mask:
        attr = obj.data.attributes.new("Tips", mask, 'POINT')
        attr.data[count - 1].value = True if mask == 'BOOLEAN' else 0.25
        attachment.point_attribute = attr.name
    play(12)
    heights = curve_points(obj, 12)[[count - 1, 2 * count - 1], 2]
    assert abs(heights[0] - 0.025) < 0.0001, heights
    if mask:
        assert heights[1] < -0.01, heights
    else:
        assert abs(heights[1] - 0.025) < 0.0001, heights


def rod_guides(compliance):
    """Two clumps of tapered guides follow their roots without linking across groups."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    roots = [(0, y, 0) for y in (0, 0.04, 0.12, 0.16)]
    obj, count = hair("Clumps", roots, count=9)
    strand = obj.modifiers.new("Strand", 'STRAND')
    strand.use_rods = True
    strand.use_collision = False
    strand.clump_size = 2
    strand.clump_strength = 0.8
    strand.tip_radius_ratio = 0.4
    strand.damping = 8
    strand.bending_compliance = compliance
    rest = curve_points(obj, 1)
    play(25)
    final = curve_points(obj, 25)
    np.testing.assert_allclose(final[::count], rest[::count], atol=1e-6)
    tips = final[count - 1::count]
    np.testing.assert_allclose(final[1::count], rest[1::count], atol=1e-6)
    assert (np.linalg.norm(tips[::2] - tips[1::2], axis=1) < 0.02).all(), tips
    np.testing.assert_allclose(tips[2:] - tips[:2], [[0, 0.12, 0]] * 2, atol=1e-4)
    return -tips[:, 2]


def check_rod_guides():
    stiff = rod_guides(5000)
    soft = rod_guides(100000)
    assert (stiff > 0).all() and (soft > 2 * stiff).all(), (stiff, soft)
    assert (soft > 0.02).all(), soft


def bind_to_scalp(guides, head, uvs):
    """Use the native surface deformation node before Strand, without an asset library."""
    head.add_rest_position_attribute = True
    guides.parent = head
    curves = guides.data
    curves.surface = head
    curves.surface_uv_map = head.data.uv_layers.active.name
    attr = curves.attributes.new("surface_uv_coordinate", 'FLOAT2', 'CURVE')
    attr.data.foreach_set("vector", np.array(uvs).ravel())

    tree = bpy.data.node_groups.new("Deform Curves on Surface", 'GeometryNodeTree')
    for direction in ('INPUT', 'OUTPUT'):
        tree.interface.new_socket(name="Curves", in_out=direction, socket_type='NodeSocketGeometry')
    deform = tree.nodes.new("GeometryNodeDeformCurvesOnSurface")
    tree.links.new(tree.nodes.new("NodeGroupInput").outputs[0], deform.inputs[0])
    tree.links.new(deform.outputs[0], tree.nodes.new("NodeGroupOutput").inputs[0])
    guides.modifiers.new(tree.name, 'NODES').node_group = tree


def groom_scene():
    """A curved lock above an ear. One guide is excluded from sculpt strokes."""
    head, _ = head_and_shoulders()
    head.scale.y = 0.85
    # Move the scalp independently of the parent transform to exercise UV binding.
    head.shape_key_add(name="Basis")
    lift = head.shape_key_add(name="Lift")
    for point in lift.data:
        point.co.z += 0.005
    lift.value = 0
    lift.keyframe_insert("value", frame=1)
    lift.value = 1
    lift.keyframe_insert("value", frame=12)

    # Sample actual triangle interiors on opposite sides of the XZ plane.
    mesh = head.data
    uv = mesh.uv_layers.active.uv
    roots, uvs, triangles = [], [], []
    for y in (-0.008, 0.008):
        target = np.array([0.071, y, 0.071])
        tri = min(mesh.loop_triangles, key=lambda t: np.linalg.norm(target - t.center))
        triangles.append(tuple(tri.vertices))
        roots.append(tuple(tri.center))
        uvs.append(np.mean([uv[i].vector for i in tri.loops], axis=0))

    guides, count = hair("Lock", roots)
    angle = np.linspace(0, math.pi / 2, count)
    offsets = np.column_stack((0.055 * np.sin(angle), np.zeros(count), 0.045 * (np.cos(angle) - 1)))
    positions = np.array(roots)[:, None, :] + offsets
    guides.data.points.foreach_set("position", positions.ravel())
    selection = guides.data.attributes.new(".selection", 'BOOLEAN', 'CURVE')
    selection.data.foreach_set("value", [True, False])
    bind_to_scalp(guides, head, uvs)
    strand = guides.modifiers.new("Strand", 'STRAND')
    strand.use_rods = True
    strand.bending_compliance = 100000
    strand.damping = 5

    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.02, location=(0.119, 0, 0.498))
    ear = bpy.context.object
    ear.name = "Ear"
    ear.modifiers.new("Collision", 'COLLISION')
    ear.collision.thickness_outer = 0.001
    for obj in (head, ear):
        obj.keyframe_insert("location", frame=1)
        obj.location.x += 0.03
        obj.keyframe_insert("location", frame=12)
    return guides, count, ear, triangles


def check_groom_scene(device):
    guides, count, ear, triangles = groom_scene()
    bpy.context.scene.physics_device = device
    states, roots, centers, timings = [], [], [], []
    for frame in range(1, 25):
        start = perf_counter()
        states.append(curve_points(guides, frame).reshape(-1, count, 3))
        timings.append((perf_counter() - start) * 1000)
        # Measure against the evaluated scalp, independently of the guide transform.
        roots.append(mesh_points(guides.parent)[triangles].mean(axis=1))
        centers.append(tuple(ear.location))

    group = bpy.context.evaluated_depsgraph_get().scene_eval.physics_groups[0]
    assert group.active_device == device, group.active_device
    points = np.array(states)
    drift = np.linalg.norm(points[:, :, 0] - roots, axis=-1).max()
    segments = np.diff(points, axis=2)
    lengths = np.linalg.norm(segments, axis=-1).sum(axis=2)
    # Closest point on every segment to the spherical ear, including between samples.
    starts = points[:, :, :-1] - np.array(centers)[:, None, None, :]
    t = -(starts * segments).sum(axis=-1) / (segments * segments).sum(axis=-1)
    closest = starts + np.clip(t, 0, 1)[..., None] * segments
    clearance = np.linalg.norm(closest, axis=-1).min(axis=(0, 2)) - 0.02

    frames = [1, 6, 12, 24]
    replay = [curve_points(guides, frame).reshape(-1, count, 3) for frame in frames]
    error = np.linalg.norm(points[np.array(frames) - 1] - replay, axis=-1).max()
    median, p95 = np.percentile(timings[1:], [50, 95])
    print(f"Groom {device} ({median:.2f} ms median, {p95:.2f} ms p95): "
          f"lengths {lengths.min():.8f}..{lengths.max():.8f} m, "
          f"root drift {drift:.3g}, ear clearance {clearance}, replay error {error:.3g}")
    np.testing.assert_allclose(roots[-1][0] - roots[0][0], [0.03, 0, 0.005], atol=1e-6)
    assert drift < 1e-6, drift
    np.testing.assert_allclose(lengths, 0.0787, atol=0.0005)
    assert ((clearance >= 0) & (clearance < 0.006)).all(), clearance
    assert error < 1e-6, error
    assert [v.value for v in guides.data.attributes[".selection"].data] == [True, False]
    return points


def enter_curves_sculpt(obj):
    bpy.ops.object.select_all(action='DESELECT')
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    assert bpy.ops.object.mode_set(mode='SCULPT_CURVES') == {'FINISHED'}
    assert bpy.context.mode == 'SCULPT_CURVES'
    assert bpy.context.tool_settings.curves_sculpt.physical_groom_object_uid == 0


def check_groom_toggle(obj, *, error=None):
    """Neither entry nor rejection may edit the source or reorder the stack."""
    def snapshot():
        return ([tuple(p.position) for p in obj.data.points],
                [(m.name, m.show_viewport) for m in obj.modifiers])

    settings = bpy.context.tool_settings.curves_sculpt
    before = snapshot()
    active = settings.physical_groom_object_uid == obj.session_uid
    try:
        result = bpy.ops.sculpt_curves.physical_groom_toggle()
    except RuntimeError as exc:
        assert error and error in str(exc), exc
        assert settings.physical_groom_object_uid == 0
    else:
        assert error is None and result == {'FINISHED'}, (error, result)
        assert settings.physical_groom_object_uid == (0 if active else obj.session_uid)
    assert snapshot() == before


def check_groom_entry():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.physics_device = 'CPU'
    obj, _ = hair("Unbound", [(0, 0, 0)])
    other, _ = hair("Other", [(0, 1, 0)])
    assert not bpy.ops.sculpt_curves.physical_groom_toggle.poll()
    enter_curves_sculpt(obj)
    check_groom_toggle(obj, error="Add Strand")
    other.select_set(True)
    assert bpy.ops.object.modifier_add('EXEC_DEFAULT', type='STRAND') == {'FINISHED'}
    assert not other.modifiers
    strand = obj.modifiers[0]
    strand.name = "Guide Dynamics"
    strand.show_viewport = False
    check_groom_toggle(obj, error=strand.name)
    strand.show_viewport = True
    check_groom_toggle(obj)
    # A broken stack must never prevent exit.
    obj.modifiers.remove(strand)
    check_groom_toggle(obj)
    obj.modifiers.new("Strand", 'STRAND')
    check_groom_toggle(obj)
    bpy.ops.object.mode_set(mode='OBJECT')
    enter_curves_sculpt(obj)
    bpy.ops.object.mode_set(mode='OBJECT')
    obj.data.remove_curves()
    enter_curves_sculpt(obj)
    check_groom_toggle(obj, error="Add hair guides")
    bpy.ops.object.mode_set(mode='OBJECT')
    short, _ = hair("Short", [(0, 0, 0)], count=2)
    short.modifiers.new("Strand", 'STRAND')
    enter_curves_sculpt(short)
    check_groom_toggle(short, error="three points")


def check_groom_stack():
    guides, count, _, _ = groom_scene()
    bpy.context.scene.physics_device = 'CPU'
    deform, strand = guides.modifiers
    enter_curves_sculpt(guides)
    check_groom_toggle(guides)
    check_groom_toggle(guides)
    # The modifier's name must never be used to infer what its node tree does.
    deform.name = "Scalp Driver"
    guides.modifiers.move(0, 1)
    check_groom_toggle(guides, error=deform.name)
    guides.modifiers.move(1, 0)
    uv_name = guides.data.surface_uv_map
    guides.data.surface_uv_map = "Missing"
    check_groom_toggle(guides, error="Missing")
    guides.data.surface_uv_map = uv_name
    root = guides.data.attributes["surface_uv_coordinate"].data[0]
    original = root.vector[:]
    root.vector = (2, 2)
    check_groom_toggle(guides, error="Guide 1")
    root.vector = original
    check_groom_toggle(guides)
    root.vector = (2, 2)
    assert bpy.ops.sculpt_curves.physical_groom_step() == {'CANCELLED'}
    assert bpy.context.tool_settings.curves_sculpt.groom_state == 'OFF'
    root.vector = original

    children = guides.modifiers.new("Generated Children", 'NODES')
    children.node_group = tree = bpy.data.node_groups.new("Children", 'GeometryNodeTree')
    for direction in ('INPUT', 'OUTPUT'):
        tree.interface.new_socket(name="Curves", in_out=direction, socket_type='NodeSocketGeometry')
    source = tree.nodes.new("NodeGroupInput").outputs[0]
    output = tree.nodes.new("NodeGroupOutput").inputs[0]
    duplicate = tree.nodes.new("GeometryNodeDuplicateElements")
    duplicate.domain = 'SPLINE'
    duplicate.inputs["Amount"].default_value = 3
    tree.links.new(source, duplicate.inputs["Geometry"])
    tree.links.new(duplicate.outputs["Geometry"], output)
    assert len(curve_points(guides, 1)) == 6 * count
    check_groom_toggle(guides)
    preview_step()
    assert np.isfinite(preview_points(guides)).all()
    ops = bpy.ops.sculpt_curves
    ops.physical_groom_step(comb_start=(.15, 0, 0), comb_end=(.15, .001, 0), radius=.03)
    assert len(curve_points(guides, 1)) == 2 * count
    assert children.show_render and children.show_viewport
    ops.physical_groom_step(release=True)
    assert len(curve_points(guides, 1)) == 6 * count
    guides.modifiers.move(2, 1)
    assert bpy.ops.sculpt_curves.physical_groom_settle() == {'CANCELLED'}
    assert bpy.context.tool_settings.curves_sculpt.groom_state == 'OFF'
    check_groom_toggle(guides, error=children.name)
    children.show_viewport = False
    check_groom_toggle(guides)
    check_groom_toggle(guides)
    children.show_viewport = True
    # Reversing guides changes root identity even though the offsets are unchanged.
    reverse = tree.nodes.new("GeometryNodeReverseCurve")
    tree.links.new(source, reverse.inputs[0])
    tree.links.new(reverse.outputs[0], output)
    assert len(curve_points(guides, 1)) == 2 * count
    check_groom_toggle(guides, error=children.name)


def check_groom_session():
    """Setup belongs to a single live object and never travels with its guide data."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.physics_device = 'CPU'
    obj, _ = hair("Session", [(0, 0, 0)])
    obj.modifiers.new("Strand", 'STRAND')
    enter_curves_sculpt(obj)
    check_groom_toggle(obj)
    with tempfile.TemporaryDirectory() as directory:
        path = os.path.join(directory, "groom.blend")
        bpy.ops.wm.save_as_mainfile(filepath=path, copy=True)
        bpy.ops.wm.open_mainfile(filepath=path)
        assert bpy.context.tool_settings.curves_sculpt.physical_groom_object_uid == 0
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.context.scene.physics_device = 'CPU'
        with bpy.data.libraries.load(path, link=True) as (_, data):
            data.hair_curves = ["Session"]
        linked = bpy.data.objects.new("Read Only", data.hair_curves[0])
        bpy.context.collection.objects.link(linked)
        linked.modifiers.new("Strand", 'STRAND')
        enter_curves_sculpt(linked)
        check_groom_toggle(linked, error="editable")
        bpy.ops.wm.read_factory_settings(use_empty=True)


def preview_points(obj):
    settings = bpy.context.tool_settings.curves_sculpt
    assert settings.physical_groom_object_uid == obj.session_uid
    return np.array([settings.groom_point(i) for i in range(len(obj.data.points))])


def preview_step(seconds=1 / 60):
    assert bpy.ops.sculpt_curves.physical_groom_step(seconds=seconds) == {'FINISHED'}


def check_preview_clock():
    """A stalled redraw drops excess time. Smaller callbacks accumulate the same fixed ticks."""
    guides, count, ear, _ = groom_scene()
    scene = bpy.context.scene
    scene.physics_device = 'CPU'
    enter_curves_sculpt(guides)
    scene.frame_set(1)
    source = [p.position[:] for p in guides.data.points]
    check_groom_toggle(guides)
    start = preview_points(guides)
    preview_step(0)
    preview_step(1 / 120)
    np.testing.assert_array_equal(preview_points(guides), start)
    for _ in range(7):
        preview_step(1 / 120)
    reference = preview_points(guides)
    assert np.linalg.norm(reference - start, axis=1).max() > 0.001
    check_groom_toggle(guides)
    check_groom_toggle(guides)
    np.testing.assert_array_equal(preview_points(guides), start)
    preview_step(5)
    np.testing.assert_array_equal(preview_points(guides), reference)
    preview_step(0)
    np.testing.assert_array_equal(preview_points(guides), reference)
    for _ in range(26):
        preview_step()
    final = preview_points(guides)
    for i in (0, 1, count, count + 1):
        np.testing.assert_array_equal(final[i], start[i])
    distance = np.linalg.norm(final - ear.location, axis=1).min()
    assert 0.02 < distance < 0.027, distance
    # Comb the bound lock away from the ear in world space under a scaled parent.
    tip = final[count - 1]
    assert bpy.ops.sculpt_curves.physical_groom_step(
        seconds=1 / 15, comb_start=tip, comb_end=tip - (0, 0.015, 0), radius=0.03,
        release=True) == {'FINISHED'}
    combed = preview_points(guides)
    np.testing.assert_array_equal(combed[[0, 1, count, count + 1]], start[[0, 1, count, count + 1]])
    assert combed[count - 1, 1] < tip[1] - 0.001
    assert scene.frame_current_final == 1
    assert [p.position[:] for p in guides.data.points] == source
    check_groom_toggle(guides)
    assert bpy.ops.sculpt_curves.physical_groom_step() == {'CANCELLED'}


def check_preview_material():
    """A material edit takes effect on the next snapshot, never mid-step."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.physics_device = 'CPU'
    guides, _ = hair("Flexible", [(0, 0, 0)], count=9)
    strand = guides.modifiers.new("Strand", 'STRAND')
    strand.use_collision = False
    strand.use_rods = True
    strand.bending_compliance = 5000
    enter_curves_sculpt(guides)

    def simulate():
        for _ in range(24):
            preview_step()
        result = preview_points(guides)
        check_groom_toggle(guides)
        return result

    check_groom_toggle(guides)
    stiff = simulate()
    check_groom_toggle(guides)
    strand.bending_compliance = 100000
    bpy.context.view_layer.update()
    np.testing.assert_array_equal(simulate(), stiff)
    check_groom_toggle(guides)
    soft = simulate()
    assert soft[-1, 2] < stiff[-1, 2] - 0.01, (stiff[-1], soft[-1])


def check_preview_bake():
    """Start from the paused pose, preserving the entire playback bake and root transform."""
    guides, count, _, _ = groom_scene()
    scene = bpy.context.scene
    scene.physics_device = 'CPU'
    scene.physics_frame_end = 12
    play(6)
    live = curve_points(guides, 6)
    enter_curves_sculpt(guides)
    check_groom_toggle(guides)
    np.testing.assert_allclose(preview_points(guides), live, atol=1e-6)
    preview_step()
    np.testing.assert_array_equal(curve_points(guides, 6), live)
    bpy.ops.object.mode_set(mode='OBJECT')
    scene.frame_set(1)
    cache = scene.physics_groups[0].point_cache
    with bpy.context.temp_override(point_cache=cache):
        assert bpy.ops.ptcache.bake(bake=True) == {'FINISHED'}
    assert cache.is_baked
    frames = (1, 4, 12, 6)
    baked = [curve_points(guides, frame) for frame in frames]
    enter_curves_sculpt(guides)
    check_groom_toggle(guides)
    initial = preview_points(guides)
    np.testing.assert_allclose(initial, baked[-1], atol=1e-6)
    reject_apply(guides, "Protected cache")
    for _ in range(12):
        preview_step()
    after = preview_points(guides)
    np.testing.assert_allclose(after[::count], initial[::count], atol=1e-7)
    assert np.abs(after - initial).max() > 1e-5
    assert scene.frame_current_final == 6 and cache.is_baked
    # The evaluated modifier still publishes the original baked frame during preview.
    np.testing.assert_array_equal(curve_points(guides, 6), baked[-1])
    assert bpy.ops.sculpt_curves.physical_groom_reset() == {'FINISHED'}
    np.testing.assert_array_equal(preview_points(guides), initial)
    assert bpy.ops.sculpt_curves.physical_groom_settle() == {'FINISHED'}
    for _ in range(12):
        preview_step()
    np.testing.assert_array_equal(preview_points(guides), after)
    assert bpy.ops.sculpt_curves.physical_groom_cancel() == {'FINISHED'}
    bpy.ops.object.mode_set(mode='OBJECT')
    assert cache.is_baked
    for frame, expected in zip(frames, baked):
        np.testing.assert_array_equal(curve_points(guides, frame), expected)


def check_preview_frozen_cloth():
    """The cloth is a frozen contact surface. It cannot fall or follow edits during preview."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.physics_device = 'CPU'
    guides, _ = hair("Lock", [(0, 0, 0)], length=0.2)
    strand = guides.modifiers.new("Strand", 'STRAND')
    strand.bending_compliance = 100000
    strand.damping = 8
    bpy.ops.mesh.primitive_plane_add(size=0.8, location=(0, 0, -0.07))
    sheet = bpy.context.object
    sheet.modifiers.new("Cloth", 'CLOTH')
    enter_curves_sculpt(guides)
    scene.frame_set(1)
    check_groom_toggle(guides)
    sheet.location.z = -0.4
    bpy.context.view_layer.update()
    frozen = mesh_points(sheet)
    for _ in range(45):
        preview_step()
    low = preview_points(guides)[:, 2].min()
    assert -0.07 < low < -0.04, low
    np.testing.assert_array_equal(mesh_points(sheet), frozen)
    check_groom_toggle(guides)
    check_groom_toggle(guides)
    for _ in range(45):
        preview_step()
    assert preview_points(guides)[:, 2].min() < -0.1
    scene.frame_set(2)
    assert bpy.ops.sculpt_curves.physical_groom_step() == {'CANCELLED'}
    assert bpy.context.tool_settings.curves_sculpt.physical_groom_object_uid == 0


def guide_positions(obj):
    return np.array([p.position[:] for p in obj.data.points])


def comb_lock(obj, count):
    tip = preview_points(obj)[count - 1]
    delta = np.array((0, -0.002, 0))
    for i in range(8):
        assert bpy.ops.sculpt_curves.physical_groom_step(
            comb_start=tip + i * delta, comb_end=tip + (i + 1) * delta,
            radius=0.035, release=i == 7) == {'FINISHED'}
    return preview_points(obj)


def reject_apply(obj, reason):
    before = guide_positions(obj)
    preview = preview_points(obj)
    try:
        bpy.ops.sculpt_curves.physical_groom_apply()
    except RuntimeError as exc:
        assert reason in str(exc), exc
    else:
        raise AssertionError("Expected Apply Style to reject " + reason)
    np.testing.assert_array_equal(guide_positions(obj), before)
    np.testing.assert_array_equal(preview_points(obj), preview)
    assert ".groom_base_position" not in obj.data.attributes


def check_apply_style():
    """Commit through a scaled scalp, replay and restore the first groom after two applications."""
    guides, count, _, _ = groom_scene()
    scene = bpy.context.scene
    scene.physics_device = 'CPU'
    scene.use_gravity = False
    ops = bpy.ops.sculpt_curves
    original = guide_positions(guides)
    # Fill live cache frames before replacing the rest geometry.
    play(6)
    old = curve_points(guides, 6)
    enter_curves_sculpt(guides)
    check_groom_toggle(guides)
    reject_apply(guides, "rest frame")
    check_groom_toggle(guides)
    initial = curve_points(guides, 1)
    check_groom_toggle(guides)
    reject_apply(guides, "Comb a guide")
    before = preview_points(guides)
    first = comb_lock(guides, count)
    second = comb_lock(guides, count)
    for redo, pose in ((False, first), (False, before), (True, first), (True, second)):
        assert ops.physical_groom_history(redo=redo) == {'FINISHED'}
        np.testing.assert_array_equal(preview_points(guides), pose)
    ops.physical_groom_settle()
    for _ in range(180):
        preview_step()
    ops.physical_groom_cancel()
    np.testing.assert_array_equal(guide_positions(guides), original)
    check_groom_toggle(guides)
    moved = comb_lock(guides, count)
    assert ops.physical_groom_settle() == {'FINISHED'}
    reject_apply(guides, "settle")
    for _ in range(180):
        preview_step()
    assert ops.physical_groom_apply() == {'FINISHED'}
    assert bpy.context.tool_settings.curves_sculpt.groom_state == 'OFF'
    styled = guide_positions(guides)
    np.testing.assert_array_equal(styled[:2], original[:2])
    np.testing.assert_array_equal(styled[count:], original[count:])
    assert styled[count - 1, 1] < original[count - 1, 1] - 0.005
    after = curve_points(guides, 1)
    np.testing.assert_allclose(after[:count], moved[:count], atol=5e-6)
    np.testing.assert_allclose(np.linalg.norm(np.diff(after[:count], axis=0), axis=1),
                               np.linalg.norm(np.diff(initial[:count], axis=0), axis=1), atol=1e-6)
    play(6)
    new = curve_points(guides, 6)
    np.testing.assert_allclose(new[:2], old[:2], atol=1e-6)
    assert np.abs(old - new).max() > 0.001
    scene.frame_set(1)
    check_groom_toggle(guides)
    comb_lock(guides, count)
    assert ops.physical_groom_apply() == {'FINISHED'}
    reapplied = guide_positions(guides)
    head = guides.parent
    head.keyframe_insert("rotation_euler", frame=1)
    head.rotation_euler.z = 0.6
    head.keyframe_insert("rotation_euler", frame=24)
    saved = curve_points(guides, 1)
    assert np.abs(reapplied - styled).max() > 0.001
    bpy.ops.object.mode_set(mode='OBJECT')
    with tempfile.TemporaryDirectory() as directory:
        path = os.path.join(directory, "style.blend")
        bpy.ops.wm.save_as_mainfile(filepath=path, copy=True)
        bpy.ops.wm.open_mainfile(filepath=path)
        guides = bpy.data.objects["Lock"]
        np.testing.assert_array_equal(guide_positions(guides), reapplied)
        np.testing.assert_allclose(curve_points(guides, 1), saved, atol=1e-6)
        for frame in range(2, 25):
            pose = curve_points(guides, frame)
            root = np.array(guides.matrix_world) @ np.append(reapplied[0] + (0, 0, 0.005), 1)
            if frame >= 12:
                np.testing.assert_allclose(pose[0], root[:3], atol=2e-6)
            if frame == 2:
                assert np.linalg.norm(pose - saved, axis=1).max() < 0.005
        bpy.context.scene.frame_set(1)
        base = guides.data.attributes[".groom_base_position"]
        np.testing.assert_array_equal([p.vector[:] for p in base.data], original)
        enter_curves_sculpt(guides)
        check_groom_toggle(guides)
        assert ops.physical_groom_restore() == {'FINISHED'}
        np.testing.assert_array_equal(guide_positions(guides), original)


def check_apply_mapping():
    """Use actual scalp rotations, and reject a non-invertible graph even at equal point count."""
    from mathutils import Matrix

    guides, count, _, _ = groom_scene()
    scene = bpy.context.scene
    scene.physics_device = 'CPU'
    scene.use_gravity = False
    keys = guides.parent.data.shape_keys
    keys.animation_data_clear()
    lift = keys.key_blocks["Lift"]
    for point in lift.data:
        point.co = Matrix.Rotation(0.25, 3, 'Z') @ point.co
    lift.value = 1
    scene.frame_set(1)
    enter_curves_sculpt(guides)
    check_groom_toggle(guides)
    moved = comb_lock(guides, count)
    assert bpy.ops.sculpt_curves.physical_groom_apply() == {'FINISHED'}
    np.testing.assert_allclose(curve_points(guides, 1)[:count], moved[:count], atol=5e-6)

    guides, count, _, _ = groom_scene()
    bpy.context.scene.physics_device = 'CPU'
    deform = guides.modifiers[0]
    tree = deform.node_group
    output = next(n for n in tree.nodes if n.type == 'GROUP_OUTPUT').inputs[0]
    edit = tree.nodes.new("GeometryNodeSetPosition")
    tree.links.new(output.links[0].from_socket, edit.inputs["Geometry"])
    tree.links.new(edit.outputs["Geometry"], output)
    enter_curves_sculpt(guides)
    check_groom_toggle(guides)
    comb_lock(guides, count)
    reject_apply(guides, deform.name)
    check_groom_toggle(guides)


def check_apply_gravity():
    """A falling, unbound guide keeps the lateral edit without storing the passive drop."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.physics_device = 'CPU'
    guides, count = hair("Free", [(0, 0, 0)], count=12)
    strand = guides.modifiers.new("Strand", 'STRAND')
    strand.use_rods = True
    strand.damping = 5
    strand.bending_compliance = 100000
    # The simulation group can have a different rest frame than the scene.
    group = scene.physics_groups[0]
    group.override_frame_range = True
    group.point_cache.frame_start = 4
    scene.frame_set(4)
    enter_curves_sculpt(guides)
    check_groom_toggle(guides)
    for _ in range(10):
        preview_step()
    moved = comb_lock(guides, count)
    shared = guides.copy()
    bpy.context.collection.objects.link(shared)
    reject_apply(guides, "single-user")
    bpy.data.objects.remove(shared, do_unlink=True)
    assert moved[-1, 2] < -0.08
    assert bpy.ops.sculpt_curves.physical_groom_apply() == {'FINISHED'}
    styled = guide_positions(guides)
    assert styled[-1, 1] < -0.001 and abs(styled[-1, 2]) < 0.01
    np.testing.assert_allclose(curve_points(guides, 4), styled, atol=1e-6)
    check_groom_toggle(guides)
    np.testing.assert_allclose(preview_points(guides), styled, atol=1e-6)
    check_groom_toggle(guides)


def check_preview_controls():
    """Settle runs on the private clock. Reset and Cancel never write a pose to the source."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.physics_device = 'CPU'
    scene.use_gravity = False
    guides, count = hair("Controls", [(0, 0, 0)], count=12)
    strand = guides.modifiers.new("Strand", 'STRAND')
    strand.use_rods = True
    strand.use_collision = False
    strand.bending_compliance = 100000
    strand.damping = 0
    enter_curves_sculpt(guides)
    settings = bpy.context.tool_settings.curves_sculpt
    ops = bpy.ops.sculpt_curves
    controls = (ops.physical_groom_settle, ops.physical_groom_reset, ops.physical_groom_cancel)
    assert settings.groom_state == 'OFF' and not any(op.poll() for op in controls)
    source = [p.position[:] for p in guides.data.points]
    check_groom_toggle(guides)
    assert settings.groom_state == 'LIVE' and all(op.poll() for op in controls)
    initial = preview_points(guides)
    assert ops.physical_groom_settle() == {'FINISHED'}
    for _ in range(5):
        preview_step()
        assert settings.groom_state == 'SETTLING'
    preview_step()
    assert settings.groom_state == 'HELD'

    def drag():
        assert ops.physical_groom_step(
            seconds=1 / 15, comb_start=(0.15, 0, 0), comb_end=(0.15, 0.04, 0),
            radius=0.07) == {'FINISHED'}
        assert settings.groom_state == 'LIVE'
        assert preview_points(guides)[count - 1, 1] > 0.001
        return preview_points(guides)

    moved = drag()
    assert ops.physical_groom_settle() == {'FINISHED'}
    preview_step()
    assert ops.physical_groom_reset() == {'FINISHED'}
    assert settings.groom_state == 'HELD'
    preview_step(5)
    np.testing.assert_array_equal(preview_points(guides), initial)
    np.testing.assert_array_equal(drag(), moved)
    assert ops.physical_groom_settle() == {'FINISHED'}
    # With no damping, this lock reaches the three-second time cap.
    for _ in range(179):
        preview_step()
    assert settings.groom_state == 'SETTLING'
    preview_step()
    assert settings.groom_state == 'HELD'
    held = preview_points(guides)
    preview_step(1)
    np.testing.assert_array_equal(preview_points(guides), held)
    assert ops.physical_groom_cancel() == {'FINISHED'}
    assert settings.groom_state == 'OFF' and not any(op.poll() for op in controls)
    assert scene.frame_current == 1 and [p.position[:] for p in guides.data.points] == source

    # Discard stale snapshots without overwriting an outside edit, even at unchanged point count.
    check_groom_toggle(guides)
    guides.data.points[-1].position.y = 0.125
    assert ops.physical_groom_reset() == {'CANCELLED'}
    assert settings.groom_state == 'OFF' and guides.data.points[-1].position.y == 0.125
    check_groom_toggle(guides)
    scene.frame_set(2)
    assert ops.physical_groom_step() == {'CANCELLED'}
    assert settings.groom_state == 'OFF'


def check_physical_comb():
    """Replay the same world-space stroke at different tablet sampling rates."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.physics_device = 'CPU'
    scene.use_gravity = False
    guides, count = hair("Comb", [(0, 0, 0), (0, 0.001, 0)], length=0.2, count=11)
    guides.data.attributes.new(".selection", 'BOOLEAN', 'CURVE').data.foreach_set("value", [True, False])
    strand = guides.modifiers.new("Strand", 'STRAND')
    strand.use_collision = False
    strand.use_rods = True
    strand.damping = 6
    strand.bending_compliance = 100000
    enter_curves_sculpt(guides)
    source = [p.position[:] for p in guides.data.points]
    step = bpy.ops.sculpt_curves.physical_groom_step

    def stroke(rate, pressure=1, strength=1, x=0.18, radius=0.06):
        check_groom_toggle(guides)
        start = preview_points(guides)
        samples = rate // 5
        for i in range(samples):
            assert step(seconds=1 / rate, comb_start=(x, 0.03 * i / samples, 0),
                        comb_end=(x, 0.03 * (i + 1) / samples, 0), radius=radius,
                        strength=strength, pressure=pressure) == {'FINISHED'}
        result = preview_points(guides)
        lengths = np.linalg.norm(np.diff(result[:count], axis=0), axis=1)
        np.testing.assert_allclose(lengths, 0.02, atol=1e-6)
        np.testing.assert_array_equal(result[:2], start[:2])
        np.testing.assert_array_equal(result[count:], start[count:])
        assert step(seconds=0, release=True) == {'FINISHED'}
        np.testing.assert_array_equal(preview_points(guides), result)
        if rate == 60 and strength == pressure == 1 and radius == 0.06:
            preview_step()
            tip = result[count - 1, 1]
            assert abs(preview_points(guides)[count - 1, 1] - tip) < 0.003
            for _ in range(59):
                preview_step()
            assert abs(preview_points(guides)[count - 1, 1]) < tip / 2
        check_groom_toggle(guides)
        return result

    full = stroke(60)
    tip = count - 1
    assert full[tip, 1] > 0.02
    for rate in (15, 30, 120, 240):
        # Slow events span up to four physics ticks with a single contact sample.
        np.testing.assert_allclose(stroke(rate), full, atol=0.001 if rate < 60 else 0.00005)
    half = stroke(60, pressure=0.5)
    np.testing.assert_array_equal(half, stroke(60, strength=0.5))
    assert 0 < half[tip, 1] < full[tip, 1]
    assert stroke(60, pressure=0)[tip, 1] == 0
    # The brush crosses the last segment without touching either vertex.
    assert stroke(60, x=0.19, radius=0.007)[tip, 1] > 0.0005
    assert stroke(60, x=0.22, radius=0.007)[tip, 1] == 0
    assert scene.frame_current == 1
    assert source == [p.position[:] for p in guides.data.points]


def check_style_layers():
    from bl_operators.groom import read
    obj, n, _, _ = groom_scene()
    bpy.context.scene.physics_device = 'CPU'
    bpy.context.scene.use_gravity = False
    enter_curves_sculpt(obj)
    base = guide_positions(obj)
    check_groom_toggle(obj)
    comb_lock(obj, n)
    bpy.ops.sculpt_curves.physical_groom_apply()
    style = guide_positions(obj)
    edit = bpy.ops.sculpt_curves.groom_layer
    edit(action='CAPTURE')
    np.testing.assert_array_equal(read(obj.data, ".groom_id"), [1, 2])
    edit(action='EDIT', strength=0, name="Lock")
    np.testing.assert_array_equal(guide_positions(obj), base)
    edit(action='EDIT', strength=1)
    np.testing.assert_allclose(guide_positions(obj), style, atol=1e-5)
    edit(action='MASK')
    edit(action='DUPLICATE')
    edit(action='SOLO')
    edit(action='SOLO')
    edit(action='DOWN')
    edit(action='UP')
    mixed = guide_positions(obj)
    edit(action='MERGE')
    np.testing.assert_allclose(guide_positions(obj), mixed, atol=1e-6)
    for _ in range(10):
        edit(action='MUTE')
    np.testing.assert_array_equal(guide_positions(obj), mixed)


check_style_layers()

def check_groom_pins():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.physics_device = 'CPU'
    bpy.context.scene.use_gravity = False
    guides, n = hair("Ponytail", [(0, 0, 0), (0, 0.005, 0), (0, 0.3, 0)])
    strand = guides.modifiers.new("Strand", 'STRAND')
    strand.use_rods = True
    strand.damping = 6
    strand.bending_compliance = 100000
    enter_curves_sculpt(guides)
    check_groom_toggle(guides)
    ops = bpy.ops.sculpt_curves
    start = preview_points(guides)

    def stroke(tool, a, b):
        ops.groom_tool(tool=tool)
        for i in range(10):
            ops.physical_groom_step(comb_start=(0.15, a + (b-a)*i/10, 0),
                                    comb_end=(0.15, a + (b-a)*(i+1)/10, 0),
                                    radius=0.045, release=i == 9)

    stroke('GRAB', 0, 0.03)
    stroke('PIN', 0.024, 0.028)
    for _ in range(60):
        preview_step()
    held = preview_points(guides)
    assert min(held[n-1, 1], held[2*n-1, 1]) > 0.01
    stroke('RELEASE', 0.024, 0.028)
    stroke('RELAX', 0.024, 0.01)
    for _ in range(120):
        preview_step()
    after = preview_points(guides)
    assert abs(after[n-1, 1]) < held[n-1, 1]
    np.testing.assert_array_equal(after[2*n:], start[2*n:])
    ops.physical_groom_cancel()


check_groom_pins()

def check_sweep_tools():
    for curled in (False, True):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.context.scene.physics_device = 'CPU'
        bpy.context.scene.use_gravity = False
        bpy.ops.mesh.primitive_plane_add(size=1, location=(0, 0, -0.02))
        bpy.context.object.modifiers.new("Scalp", 'COLLISION')
        obj, n = hair("Part", [(0, -0.01, 0.01), (0, 0.01, 0.01)], count=25)
        if curled:
            for i, p in enumerate(obj.data.points):
                angle = (i % n) * math.pi / 3
                p.position.y += math.sin(angle) * 0.006
                p.position.z += math.cos(angle) * 0.006
        strand = obj.modifiers.new("Strand", 'STRAND')
        strand.use_rods = True
        strand.bending_compliance = 100000
        enter_curves_sculpt(obj)
        ops = bpy.ops.sculpt_curves
        for tool in ('PART', 'CLUMP', 'FLUFF', 'FLATTEN', 'SMOOTH'):
            check_groom_toggle(obj)
            start = preview_points(obj)
            ops.groom_tool(tool=tool)
            for i in range(12):
                ops.physical_groom_step(comb_start=(0.12+i*0.003, 0, 0),
                                        comb_end=(0.123+i*0.003, 0, 0), radius=0.055, release=i == 11)
            moved = preview_points(obj)
            assert moved[:, 2].min() > -0.02
            np.testing.assert_array_equal(moved[[0, n]], start[[0, n]])
            if tool == 'PART':
                assert moved[n-1, 1] < -0.01 and moved[-1, 1] > 0.01
            if not curled:
                if tool == 'FLATTEN':
                    assert moved[-1, 2] < 0.01
                if tool == 'FLUFF':
                    assert moved[-1, 1] > 0.01
                if tool == 'CLUMP':
                    assert moved[-1, 1] < 0.01 and strand.clump_strength == 0
            ops.physical_groom_cancel()


check_sweep_tools()

def check_groom_shape():
    from bl_operators.groom import read
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.physics_device = 'CPU'
    obj, n = hair("Ringlet", [(0, 0, 0)], count=41)
    strand = obj.modifiers.new("Strand", 'STRAND')
    strand.use_rods = True
    bpy.context.view_layer.objects.active = obj
    shape = bpy.ops.sculpt_curves.groom_shape
    start = guide_positions(obj)
    shape(tool='CURL')
    right = guide_positions(obj)
    assert np.abs(right - start).max() > 0.01
    shape(tool='STRAIGHTEN')
    np.testing.assert_allclose(guide_positions(obj), start, atol=1e-6)
    shape(tool='CURL', hand='LEFT')
    left = guide_positions(obj)
    np.testing.assert_allclose(left[:, 1], -right[:, 1], atol=1e-6)
    shape(tool='TWIST', pitch=0.1, retention=0.5)
    assert read(obj.data, ".groom_twist")[-1] > 4
    assert np.isfinite(curve_points(obj, 2)).all()
    shape(tool='STRAIGHTEN')
    assert not read(obj.data, ".groom_twist").any()
    short, _ = hair("Short", [(0, 0, 0)], count=3)
    bpy.context.view_layer.objects.active = short
    shape(tool='CURL')
    assert np.isfinite(guide_positions(short)).all()


check_groom_shape()

def check_groom_topology():
    from bl_operators.groom import read
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.physics_device = 'CPU'
    obj, n = hair("Density", [(0, 0, 0), (0, 1, 0)], count=12)
    bpy.context.view_layer.objects.active = obj
    obj.modifiers.new("Strand", 'STRAND')
    obj.data.attributes.new(".selection", 'BOOLEAN', 'CURVE').data.foreach_set("value", [True, False])
    obj.data.attributes.new(".groom_pin", 'FLOAT', 'POINT').data[n-1].value = 1
    edit = bpy.ops.sculpt_curves.groom_topology
    edit(action='GROW', count=4)
    assert obj.data.curves[0].points_length == 16 and read(obj.data, ".groom_pin")[15] == 1
    edit(action='CUT', count=5, backup=False)
    assert obj.data.curves[0].points_length == 11 and read(obj.data, ".groom_pin")[10] == 1
    edit(action='SPLIT', backup=False)
    np.testing.assert_array_equal(read(obj.data, ".groom_id"), [1, 2, 3])
    edit(action='DELETE', backup=False)
    np.testing.assert_array_equal(read(obj.data, ".groom_id"), [2])
    assert len(bpy.context.scene.objects) == 2


check_groom_topology()

def check_groom_materials():
    from bl_operators.groom import MATERIALS
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.physics_device = 'CPU'
    obj, _ = hair("Waves", [(0, 0, 0)], count=20)
    bpy.context.view_layer.objects.active = obj
    strand = obj.modifiers.new("Strand", 'STRAND')
    bpy.ops.sculpt_curves.groom_shape(tool='CURL')
    bpy.ops.sculpt_curves.groom_topology(action='CUT', backup=False)
    before = guide_positions(obj)
    for name in MATERIALS:
        bpy.ops.sculpt_curves.groom_material(preset=name)
        assert strand.use_rods and strand.damping == MATERIALS[name][2]
        np.testing.assert_array_equal(guide_positions(obj), before)


check_groom_materials()

def check_groom_cylinder():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    obj, _ = hair("Wrap", [(0, 0, 0)], count=61)
    bpy.context.view_layer.objects.active = obj
    before = guide_positions(obj)
    curl = bpy.ops.sculpt_curves.groom_cylinder
    curl(retention=0)
    np.testing.assert_array_equal(guide_positions(obj), before)
    curl(length=0.5, retention=1)
    after = guide_positions(obj)
    np.testing.assert_allclose(after[:30], before[:30], atol=1e-6)
    assert np.abs(after - before).max() > 0.01
    np.testing.assert_allclose(np.linalg.norm(np.diff(after, axis=0), axis=1), 0.0025, atol=1e-6)


check_groom_cylinder()

def check_groom_clip(bone):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    obj, n = hair("Clipped", [(0, 0, 0)])
    strand = obj.modifiers.new("Strand", 'STRAND')
    strand.use_collision = False
    strand.bending_compliance = 100000
    if bone:
        bpy.ops.object.armature_add()
        target = bpy.context.object
        driver = target.pose.bones[0]
    else:
        target = bpy.data.objects.new("Clip", None)
        bpy.context.collection.objects.link(target)
        driver = target
    enter_curves_sculpt(obj)
    check_groom_toggle(obj)
    ops = bpy.ops.sculpt_curves
    ops.groom_tool(tool='PIN')
    ops.physical_groom_step(comb_start=(.15, 0, 0), comb_end=(.15, .001, 0), radius=.009, release=True)
    assert ops.groom_clip(target=target.name, bone=driver.name if bone else '') == {'FINISHED'}
    ops.physical_groom_cancel()
    bpy.ops.object.mode_set(mode='OBJECT')
    link = strand.attachments[0]
    driver.keyframe_insert("location", frame=1)
    driver.location[1 if bone else 2] = .03
    driver.keyframe_insert("location", frame=12)
    link.keyframe_insert("strength", frame=8)
    link.strength = 0
    link.keyframe_insert("strength", frame=9)
    def sample():
        play(8)
        return np.array([curve_points(obj, f)[-1] for f in range(8, 15)])
    motion = sample()
    assert motion[0, 2] > .01 and motion[-1, 2] < 0 and np.linalg.norm(motion[1] - motion[0]) < .01, motion
    np.testing.assert_allclose(sample(), motion, atol=1e-5)
    bpy.data.objects.remove(link.target, do_unlink=True)
    play(8)
    assert curve_points(obj, 8)[-1, 2] < 0


check_groom_clip(False)
check_groom_clip(True)


def check_groom_tie():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    obj, n = hair("Tie", [(0, -.02, 0), (0, .02, 0)])
    bpy.context.view_layer.objects.active = obj
    mod = obj.modifiers.new("Strand", 'STRAND')
    mod.bending_compliance = 100000
    mod.use_collision = False
    bpy.context.scene.gravity = (0, 0, 0)
    tie = bpy.ops.sculpt_curves.groom_tie
    assert tie(along=1, radius=0) == {'CANCELLED'}
    assert tie(radius=.018, along=.5) == {'FINISHED'}
    marker = mod.attachments[0].target
    marker.keyframe_insert('["Radius"]', frame=1)
    marker.keyframe_insert("location", frame=1)
    marker.location.x = .105
    marker["Radius"] = .003
    marker.keyframe_insert('["Radius"]', frame=9)
    marker.keyframe_insert("location", frame=9)
    play(10)
    p = curve_points(obj, 10)
    for lock in (p[:n], p[n:]):
        assert np.min(np.linalg.norm(lock - np.array(marker.location), axis=1)) < .009, lock
    assert tie(action='REMOVE') == {'FINISHED'}
    assert not mod.attachments
    play(10)
    assert abs(curve_points(obj, 10)[10, 1] + .02) < .001


check_groom_tie()

def check_braid():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    obj, n = hair("Braid", [(0, y, 0) for y in (-.01, 0, .01)], count=40)
    bpy.context.view_layer.objects.active = obj
    mod = obj.modifiers.new("Strand", 'STRAND')
    mod.radius = .001
    dry = guide_positions(obj)
    ops = bpy.ops.sculpt_curves
    assert ops.groom_braid(pitch=.07) == {'FINISHED'}
    p = guide_positions(obj).reshape(3, n, 3)
    np.testing.assert_allclose(p[:, :2], dry.reshape(3, n, 3)[:, :2], atol=1e-7)
    np.testing.assert_allclose(np.linalg.norm(np.diff(p, axis=1), axis=2), .15/(n-1), atol=1e-6)
    assert np.ptp(p[1, :, 2]) > .003 and np.max(p[0, :, 1]) > 0
    assert ops.groom_tie(along=.85) == {'FINISHED'}
    marker = mod.attachments[0].target
    marker.keyframe_insert('["Grip"]', frame=2)
    marker["Grip"] = 0.
    marker.keyframe_insert('["Grip"]', frame=4)
    play(6)
    assert np.isfinite(curve_points(obj, 6)).all()
    np.testing.assert_array_equal(guide_positions(obj), p.reshape(-1, 3))


check_braid()

check_apply_mapping()
check_apply_style()
check_apply_gravity()
check_preview_controls()
check_physical_comb()
check_preview_clock()
check_preview_material()
check_preview_bake()
check_preview_frozen_cloth()
check_groom_session()
check_groom_entry()
check_groom_stack()
cpu_points = check_groom_scene('CPU')
if "--" in sys.argv and "CUDA" in sys.argv[sys.argv.index("--") + 1:]:
    cuda_points = check_groom_scene('CUDA')
    distance = np.linalg.norm(cpu_points - cuda_points, axis=-1).max()
    print("Groom CPU/CUDA maximum distance (m):", distance)
    assert distance < 1e-4, distance
check_rod_guides()
check_supported()
for point_mask in (None, 'BOOLEAN', 'FLOAT'):
    check_tip_attachment(point_mask)
check_settle()
check_follow_head()
check_rest_on_cloth()
print("Hair checks passed")
