# SPDX-FileCopyrightText: 2026 Blender Authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Exercise actual CUDA execution and compare it with the CPU reference."""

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
