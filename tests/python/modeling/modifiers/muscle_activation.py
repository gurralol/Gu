# SPDX-License-Identifier: GPL-2.0-or-later
"""Upper-arm reference shot. Pass -- PATH.blend to keep the editable example."""

from pathlib import Path
import sys
import tempfile
import time

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree


def ellipsoid(name, radii, y):
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2, location=(0, y, 0))
    obj = bpy.context.object
    obj.name = name
    for v in obj.data.vertices:
        v.co = [x * r for x, r in zip(v.co, radii)]
    obj.data.update()
    return obj


def build():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    ctx = bpy.context
    scene = ctx.scene
    scene.physics_device = 'CPU'
    scene.physics_substeps = 6
    scene.use_gravity = False
    scene.render.fps = 60
    scene.frame_end = scene.physics_frame_end = 36

    bpy.ops.object.armature_add(enter_editmode=True)
    rig = ctx.object
    rig.name = "Elbow"
    upper = rig.data.edit_bones[0]
    upper.name = "Upper arm"
    upper.head, upper.tail = (0, -.014, .155), (0, -.014, -.11)
    lower = rig.data.edit_bones.new("Forearm")
    lower.parent = upper
    lower.head, lower.tail = upper.tail, (0, -.014, -.34)
    bpy.ops.object.mode_set(mode='OBJECT')
    rig.show_in_front = True
    joint = rig.pose.bones["Forearm"]
    joint.rotation_mode = 'XYZ'
    for frame, angle in ((1, 0), (12, 0), (30, .45), (36, .45)):
        joint.rotation_euler.x = angle
        joint.keyframe_insert("rotation_euler", frame=frame)

    bone = ellipsoid("Humerus", (.022, .021, .15), -.014)
    bone.modifiers.new("Contact", 'COLLISION')
    bone.collision.thickness_outer = .0005
    muscle = ellipsoid("Biceps", (.029, .028, .135), .036)
    muscle.modifiers.new("Volume", 'TETRAHEDRALIZE').target_size = 0
    bpy.ops.object.modifier_apply(modifier="Volume")
    sim = muscle.modifiers.new("Muscle", 'TETRAHEDRAL_SOFT_BODY')
    sim.use_floor = False
    sim.distance_min = .0005
    sim.fiber_direction = (0, 0, 1)
    sim.fiber_modulus = 100000
    for name, sign in (("Upper arm", 1), ("Forearm", -1)):
        group = muscle.vertex_groups.new(name=name)
        indices = [v.index for v in muscle.data.vertices if sign * v.co.z > .105]
        assert indices
        group.add(indices, 1, 'REPLACE')
        pin = sim.pin_groups.new()
        pin.vertex_group, pin.object, pin.bone = name, rig, name
    for frame, value in ((1, 0), (12, 0), (30, .15), (36, .15)):
        sim.fiber_contraction = value
        sim.keyframe_insert("fiber_contraction", frame=frame)

    source = ellipsoid("Upper arm", (.068, .081, .198), 0)
    scene.frame_set(1)
    bone.select_set(True)
    muscle.select_set(True)
    assert ctx.object == source
    assert bpy.ops.object.generate_fascia_fat(voxel_size=.013, bridge_distance=.024) == {'FINISHED'}
    skin = ctx.object
    assert skin.modifiers[0].is_bound
    skin.name = "Bound skin"
    for frame, label in ((1, "Rest"), (12, "Start bend"), (30, "Hold")):
        scene.timeline_markers.new(label, frame=frame)
    for area in ctx.screen.areas:
        if area.type == 'VIEW_3D':
            view = area.spaces.active.region_3d
            view.view_location = (0, 0, -.07)
            view.view_distance = .87
            view.view_rotation = Vector((-1, -.4, -.15)).to_track_quat('-Z', 'Y')
    return muscle, bone, skin


def add_sleeve(skin):
    scene = bpy.context.scene
    # Keep the display skin downstream of the arm. Only the garment sees it as a collider.
    for name, obj in (("Skeleton", bpy.data.objects["Humerus"]), ("Skin contact", skin)):
        collection = bpy.data.collections.new(name)
        scene.collection.children.link(collection)
        collection.objects.link(obj)
    scene.physics_colliders = bpy.data.collections["Skeleton"]
    skin.modifiers.new("Garment contact", 'COLLISION')
    skin.collision.thickness_outer = .001
    group = scene.physics_groups.new("Sleeve")
    group.override_colliders = True
    group.colliders = bpy.data.collections["Skin contact"]
    # Sample regular rings against the actual triangulated skin for straight cuffs.
    tree = BVHTree.FromPolygons([v.co for v in skin.data.vertices],
                                [p.vertices[:] for p in skin.data.polygons], all_triangles=True)
    mesh = bpy.data.meshes.new("Sleeve")
    points, faces = [], []
    sides = 20
    for ring, height in enumerate(np.linspace(-.065, .116, 7)):
        for i in range(sides):
            angle = 2*np.pi*i/sides
            ray = Vector((np.cos(angle), np.sin(angle), 0))
            hit = tree.ray_cast(Vector((0, 0, height)), ray)[0]
            points.append(hit + ray * .002)
            if ring:
                a = sides*(ring-1) + i
                b = sides*(ring-1) + (i+1) % sides
                faces.append((a, b, b+sides, a+sides))
    mesh.from_pydata(points, [], faces)
    sleeve = bpy.data.objects.new("Sleeve", mesh)
    scene.collection.objects.link(sleeve)
    sleeve.matrix_world = skin.matrix_world
    cloth = sleeve.modifiers.new("Sleeve", 'CLOTH')
    cloth.collision_settings.distance_min = .002
    group.assign(sleeve)
    return sleeve


def transfer(path):
    from bl_operators.muscle import tissue_metrics
    muscle, bone, skin = build()
    add_sleeve(skin)
    mod = muscle.modifiers["Muscle"]
    muscle.animation_data_clear()
    mod.use_activation = True
    mod.fiber_contraction = .15
    for frame, value in ((1, 0), (12, 0), (30, 1), (36, 1)):
        mod.activation = value
        mod.keyframe_insert("activation", frame=frame)
    bpy.ops.wm.save_as_mainfile(filepath=str(path))
    samples = []
    for active in (False, True):
        bpy.ops.wm.open_mainfile(filepath=str(path))
        muscle = bpy.data.objects["Biceps"]
        mod = muscle.modifiers["Muscle"]
        if not active:
            muscle.animation_data_clear()
            mod.activation = 0
        skin = bpy.data.objects["Bound skin"]
        assert skin.modifiers[0].is_bound and not any(m.type == 'ARMATURE' for m in skin.modifiers)
        fat = skin.modifiers[0].target
        fascia = fat.modifiers[-1].attachments[0].target
        for frame in range(1, 31):
            bpy.context.scene.frame_set(frame)
        values = tissue_metrics(muscle, mod, bpy.context.evaluated_depsgraph_get())
        assert abs(values[0] - (.15 if active else 0)) < 1e-5 and abs(values[2]) < .04
        if active:
            assert .09 < values[1] < .11
        samples.append([positions(o) for o in (fascia, fat, skin, bpy.data.objects["Sleeve"])])
    for name, a, b in zip(("Fascia", "Fat", "Skin", "Sleeve"), *samples):
        peak = np.linalg.norm(a-b, axis=1).max() * 1000
        print(name, "activation displacement mm", peak)
        assert .001 < peak < 30, (name, peak)


def positions(obj):
    ev = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    return np.array([tuple(ev.matrix_world @ vertex.co) for vertex in ev.data.vertices])


def measure(muscle, bone, skin):
    attrs = muscle.data.attributes
    cells = np.array([(*a.value, *b.value) for a, b in zip(
        attrs[".blendphys_tet_ab"].data, attrs[".blendphys_tet_cd"].data) if a.value[0] >= 0])
    tree = BVHTree.FromPolygons(positions(bone), [p.vertices[:] for p in bone.data.polygons],
                                all_triangles=True)
    scene = bpy.context.scene
    scene.frame_set(1)
    rest = positions(muscle)
    skin_rest = positions(skin)
    tips = [rest[:, 2].argmin(), rest[:, 2].argmax()]
    length = np.linalg.norm(rest[tips[1]] - rest[tips[0]])
    print("Muscle vertices, cells, fat vertices, skin vertices:", len(rest), len(cells),
          len(skin.modifiers[0].target.data.vertices), len(skin_rest))

    def edges(points):
        return (points[cells[:, 1:]] - points[cells[:, :1]]).transpose(0, 2, 1)

    base = edges(rest)
    volumes = np.linalg.det(base) / 6
    fiber = np.linalg.inv(base)[:, :, 2]
    assert abs(length - .270) < 1e-5
    assert abs(abs(volumes).sum() * 1e6 - 401.07) < .1
    # F times the rest Z axis measures fiber stretch even when tips are pinned.
    print("Rest mm, mL:", length * 1000, abs(volumes).sum() * 1e6)
    samples = []
    for frame in range(1, 37):
        start = time.perf_counter()
        scene.frame_set(frame)
        ms = (time.perf_counter() - start) * 1000
        points = positions(muscle)
        current = edges(points)
        ratio = np.linalg.det(current) / (6 * volumes)
        stretch = np.linalg.norm(np.einsum("ijk,ik->ij", current, fiber), axis=1)
        depth = 0
        for p in points:
            nearest, normal, _, distance = tree.find_nearest(p)
            if (Vector(p) - nearest).dot(normal) < 0:
                depth = max(depth, distance)
        skin_motion = np.linalg.norm(positions(skin) - skin_rest, axis=1).max()
        samples.append((ms, 1 - np.linalg.norm(points[tips[1]] - points[tips[0]]) / length,
                        1 - np.average(stretch, weights=abs(volumes)),
                        np.average(ratio, weights=abs(volumes)) - 1, (ratio <= 0).sum(),
                        depth * 1000, skin_motion * 1000))
    samples = np.array(samples)
    for label, region in (("rest", samples[1:12]), ("bend", samples[12:30]), ("hold", samples[30:])):
        print(label, "median/p95 ms", np.percentile(region[:, 0], [50, 95]),
              "last tip/fiber shortening, volume delta", region[-1, 1:4],
              "max inversions, penetration mm, skin mm", region[:, 4:].max(axis=0))
    assert np.isfinite(samples).all()
    assert not samples[:, 4].any(), "Inverted muscle tetrahedron"
    assert samples[:, 5].max() < .1, "Muscle penetrated humerus by at least 0.1 mm"
    assert abs(samples[:, 3]).max() < .04, "Muscle volume drift exceeded 4%"
    assert samples[29, 6] > .1, "Skin stayed still"
    return samples


def check(path):
    build()
    bpy.ops.wm.save_as_mainfile(filepath=str(path))
    results = []
    for driven in (True, False):
        # Start each run with the very same rest mesh and no prior solver history.
        bpy.ops.wm.open_mainfile(filepath=str(path))
        muscle = bpy.data.objects["Biceps"]
        skin = bpy.data.objects["Bound skin"]
        assert skin.modifiers[0].is_bound
        if not driven:
            muscle.animation_data_clear()
            muscle.modifiers["Muscle"].fiber_contraction = 0
        print("Driven" if driven else "Passive")
        results.append(measure(muscle, bpy.data.objects["Humerus"], skin))
        assert abs(muscle.modifiers["Muscle"].fiber_contraction - (.15 if driven else 0)) < 1e-6
    active, passive = results
    # Both tips follow the same bones. Contraction changes internal strain independently.
    np.testing.assert_allclose(active[:, 1], passive[:, 1], atol=2e-6)
    np.testing.assert_allclose(active[:12, 2:4], passive[:12, 2:4], atol=2e-5)
    assert .088 < active[29, 1] < .091
    assert .09 < active[29, 2] < .11
    assert active[29, 2] - passive[29, 2] > .05


def weighted_arm(directory, coupled):
    path = directory / "Weighted.blend"
    muscle, bone, skin = build()
    muscle.animation_data_clear()
    mod = muscle.modifiers["Muscle"]
    mod.use_activation = True
    mod.fiber_contraction = .15
    mod.activation_rise = .018
    mod.activation_release = .035
    if not coupled:
        for obj in list(bpy.context.scene.objects):
            if obj.type == 'MESH' and obj != muscle:
                bpy.data.objects.remove(obj, do_unlink=True)
        mod.use_collision = False
    region = mod.activation_regions.new(name="Belly")
    weights = muscle.vertex_groups.new(name=region.name)
    region.vertex_group = weights.name
    for v in muscle.data.vertices:
        weights.add([v.index], max(0, 1 - abs(v.co.z) / .135), 'REPLACE')
    for frame, value in ((1, 0), (12, .2), (25, 1), (36, 0)):
        mod.activation = value
        mod.keyframe_insert("activation", frame=frame)
    bpy.ops.wm.save_as_mainfile(filepath=str(path))

    def run(device):
        bpy.ops.wm.open_mainfile(filepath=str(path))
        scene = bpy.context.scene
        scene.physics_device = device
        muscle = bpy.data.objects["Biceps"]
        skin = bpy.data.objects.get("Bound skin")
        samples, times = [], []
        for f in range(1, 37):
            start = time.perf_counter()
            scene.frame_set(f)
            times.append((time.perf_counter()-start)*1000)
            samples.append(np.concatenate([positions(muscle), positions(skin)]) if coupled else positions(muscle))
        ev = muscle.evaluated_get(bpy.context.evaluated_depsgraph_get())
        assert ev.modifiers["Muscle"].active_physics_device == device
        print(device, "weighted arm median/p95 ms", np.percentile(times[2:], [50, 95]))
        return np.array(samples)

    cpu = run("CPU")
    gpu = run("CUDA")
    print("Maximum CPU-CUDA error mm", abs(cpu-gpu).max()*1000)
    # Isolate the material kernel from different contact ordering. For the full
    # arm use the M1 contact tolerance of 0.1 mm, including skin readback.
    np.testing.assert_allclose(cpu, gpu, rtol=0, atol=1e-4 if coupled else 2e-6)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        if sys.argv[-1] == "CUDA":
            weighted_arm(Path(temp), coupled=False)
            weighted_arm(Path(temp), coupled=True)
        else:
            transfer(Path(temp) / "Sleeve.blend")
            check(Path(sys.argv[sys.argv.index("--") + 1]) if "--" in sys.argv else Path(temp) / "Arm.blend")
