# SPDX-FileCopyrightText: 2026 Blender Authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Exercise actual CUDA execution and compare it with the CPU reference."""

import os

import bpy
import numpy as np


def shot(device, size=0.1, pool=False):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.physics_device = device
    scene.physics_frame_end = 10
    scene.physics_substeps = 3
    bpy.ops.mesh.primitive_cube_add(size=size, location=(0, 0, 1))
    obj = bpy.context.object
    md = obj.modifiers.new("Liquid", 'LIQUID')
    md.use_collision = False
    if pool:
        md.viscosity = 6
        md.surface_tension = 0.072
        md.use_floor = True
        obj.location.z = size / 2
    else:
        md.viscosity = md.surface_tension = 0
    result = []
    for frame in range(1, 11):
        scene.frame_set(frame)
        graph = bpy.context.evaluated_depsgraph_get()
        ev = obj.evaluated_get(graph)
        assert graph.scene_eval.physics_groups[0].active_device == device
        assert ev.modifiers[0].particle_count == round(size / md.spacing)**3
        result.append([(*v.co, *vel.vector) for v, vel in
                       zip(ev.data.vertices, ev.data.attributes["velocity"].data)])
    return np.array(result)


cpu = shot('CPU')
assert cpu[-1, 0, 2] < -0.5
np.testing.assert_allclose(shot('CUDA'), cpu, atol=1e-6)

# Cross hash buckets and grid planes while falling.
cloud = shot('CUDA', 0.6)
np.testing.assert_allclose(cloud, shot('CPU', 0.6), atol=1e-6)
np.testing.assert_array_equal(cloud, shot('CUDA', 0.6))

pool = shot('CUDA', 0.4, True)
np.testing.assert_allclose(pool, shot('CPU', 0.4, True), atol=1e-5)
assert np.min(pool[:, :, 2]) >= -0.15001


def boundary_shot(device, rigid):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.physics_device = device
    scene.physics_substeps = 2
    bpy.ops.mesh.primitive_cube_add(size=0.6, location=(0, 0, 0.15))
    water = bpy.context.object
    water.scale.z = 0.5
    md = water.modifiers.new("Water", 'LIQUID')
    md.use_floor = True
    md.spacing = 0.075
    if rigid:
        bpy.ops.mesh.primitive_cube_add(size=0.3, location=(0, 0, 0.45))
        body = bpy.context.object
        bpy.ops.rigidbody.object_add()
        body.rigid_body.collision_shape = 'BOX'
        body.rigid_body.mass = 13.5
    else:
        scene.gravity.z = 0
        bpy.ops.mesh.primitive_plane_add(size=4, location=(0, 0, -0.1))
        body = bpy.context.object
        body.modifiers.new("Wall", 'COLLISION')
        body.keyframe_insert("location", frame=1)
        body.location.z = 0.6
        body.keyframe_insert("location", frame=2)
    for f in range(1, 4 if rigid else 3):
        scene.frame_set(f)
    graph = bpy.context.evaluated_depsgraph_get()
    assert graph.scene_eval.physics_groups[0].active_device == device
    ev = water.evaluated_get(graph)
    return [body.evaluated_get(graph).matrix_world.translation.z,
            min((ev.matrix_world @ v.co).z for v in ev.data.vertices)]


for rigid in (False, True):
    result = boundary_shot('CUDA', rigid)
    np.testing.assert_allclose(result, boundary_shot('CPU', rigid), atol=1e-5)
    if not rigid:
        assert result[1] > 0.61


def absorb(device, capacity):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.physics_device = device
    scene.physics_substeps = 3
    bpy.ops.mesh.primitive_cube_add(size=0.1, location=(0.01, 0.01, 0.02))
    drop = bpy.context.object
    drop.modifiers.new("Liquid", 'LIQUID')
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=3, y_subdivisions=3, size=0.6)
    cloth = bpy.context.object
    pins = cloth.vertex_groups.new(name="Pins")
    pins.add(range(len(cloth.data.vertices)), 1, 'REPLACE')
    body = cloth.modifiers.new("Towel", 'CLOTH')
    body.settings.vertex_group_mass = pins.name
    body.use_liquid_wetness = True
    body.liquid_capacity = capacity
    body.liquid_evaporation_time = 0.15
    results = []
    for frame in range(1, 10):
        scene.frame_set(frame)
        graph = bpy.context.evaluated_depsgraph_get()
        assert graph.scene_eval.physics_groups[0].active_device == device
        md = drop.evaluated_get(graph).modifiers[0]
        assert md.particle_count + md.retained_count + md.evaporated_count == 1
        results.append((md.retained_count, md.evaporated_count, md.released_count))
    assert max(r[0] for r in results) and sum(results[-1][1:]) == 1
    return results


for capacity in (1, 2):
    assert absorb('CUDA', capacity) == absorb('CPU', capacity)


def automatic(side, expected):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.physics_device = 'AUTO'
    bpy.ops.mesh.primitive_cube_add(size=side / 8)
    water = bpy.context.object
    md = water.modifiers.new("Liquid", 'LIQUID')
    md.spacing = 0.125
    md.use_collision = False
    scene.frame_set(1)
    scene.frame_set(2)
    graph = bpy.context.evaluated_depsgraph_get()
    assert graph.scene_eval.physics_groups[0].active_device == expected
    ev = water.evaluated_get(graph)
    assert ev.modifiers[0].particle_count == side**3
    return np.array([v.co[:] for v in ev.data.vertices])


automatic(10, 'CPU')
large = automatic(16, 'CUDA')
# A fresh group should fall back before advancing any particles.
os.environ["BLENDPHYS_CUDA_LIQUID_LIMIT_MB"] = "0"
try:
    np.testing.assert_allclose(automatic(16, 'CPU'), large, atol=1e-6)
finally:
    del os.environ["BLENDPHYS_CUDA_LIQUID_LIMIT_MB"]


def surface(device, separation):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.physics_device = device
    bpy.ops.mesh.primitive_cube_add(size=0.125)
    water = bpy.context.object
    copies = water.modifiers.new("Drops", 'ARRAY')
    copies.relative_offset_displace.x = separation
    md = water.modifiers.new("Liquid", 'LIQUID')
    md.spacing = 0.125
    md.surface_detail = 'HIGH'
    scene.frame_set(1)
    graph = bpy.context.evaluated_depsgraph_get()
    mesh = water.evaluated_get(graph).data
    assert mesh.polygons and graph.scene_eval.physics_groups[0].active_device == device
    return np.array(sorted(tuple(round(x, 5) for x in v.co) for v in mesh.vertices))


# The second bounding box exceeds the dense CUDA grid budget. Both drops
# should still be surfaced using the sparse fallback.
for separation in (6, 20000):
    np.testing.assert_allclose(surface('CUDA', separation), surface('CPU', separation), atol=1e-5)
