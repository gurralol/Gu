# SPDX-FileCopyrightText: 2026 Blender Authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Measure a pinned sheet sliding over a sphere. Pass -- CUDA /tmp/samples.npz."""

from statistics import median
import sys
from time import perf_counter

import bpy
import numpy as np


def drape(mode, device):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.physics_device = device
    if mode != 'free':
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=3 if mode == 'coarse' else 5,
                                             radius=0.158, location=(0, 0, -2 if mode == 'far' else 0))
        ball = bpy.context.object
        ball.modifiers.new("Ball", 'COLLISION')
        if mode in ('moving', 'tight', 'self'):
            for frame, x in [(1, -0.05), (11, 0.05), (21, -0.05)]:
                ball.location.x = x
                ball.keyframe_insert(data_path="location", frame=frame)
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=24, y_subdivisions=24, size=0.5, location=(0, 0, 0.212))
    obj = bpy.context.object
    bpy.ops.object.transform_apply(location=True, rotation=True)
    cloth = obj.modifiers.new("Sheet", 'CLOTH')
    pins = obj.vertex_groups.new(name="Pins")
    pins.add([v.index for v in obj.data.vertices if v.co.y > 0.249], 1, 'REPLACE')
    cloth.settings.vertex_group_mass = pins.name
    cloth.collision_settings.use_self_collision = mode == 'self'
    if mode == 'tight':
        cloth.collision_settings.distance_min = 0.004
        ball.collision.thickness_outer = 0.004
    times, samples = [], []
    for frame in range(1, 22):
        start = perf_counter()
        scene.frame_set(frame)
        graph = bpy.context.evaluated_depsgraph_get()
        times.append(1000 * (perf_counter() - start))
        vertices = obj.evaluated_get(graph).data.vertices
        xyz = np.empty(3 * len(vertices), dtype=np.float32)
        vertices.foreach_get("co", xyz)
        samples.append(xyz.reshape(-1, 3))
    assert any(g.active_device == device for g in graph.scene_eval.physics_groups)
    assert np.isfinite(samples).all()
    print(mode, round(median(times[6:]), 3), "ms", flush=True)
    return np.array(samples)


device, path = sys.argv[sys.argv.index("--") + 1:]
cases = ('free', 'far', 'coarse', 'static', 'moving', 'self', 'tight')
np.savez(path, **{case: drape(case, device) for case in cases})
