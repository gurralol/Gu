# SPDX-FileCopyrightText: 2026 Blender Authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Headless cloth material timings and trajectories. Pass -- CUDA /tmp/samples.npz."""

from statistics import median
import sys
from time import perf_counter

import bpy
import numpy as np


def simulate(device, cuts, pinned, count=1):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.physics_device = device
    sheets = []
    for i in range(count):
        bpy.ops.mesh.primitive_grid_add(x_subdivisions=cuts, y_subdivisions=cuts,
                                        size=0.5, location=(i, 0, 0.04))
        bpy.ops.object.transform_apply(location=True, rotation=True)
        obj = bpy.context.object
        cloth = obj.modifiers.new("Sheet", 'CLOTH')
        cloth.collision_settings.use_collision = False
        cloth.collision_settings.use_self_collision = False
        if pinned:
            pins = obj.vertex_groups.new(name="Pins")
            pins.add([v.index for v in obj.data.vertices if v.co.y > 0.249], 1, 'REPLACE')
            cloth.settings.vertex_group_mass = pins.name
        sheets.append(obj)
    times, samples = [], []
    for frame in range(1, 14):
        start = perf_counter()
        scene.frame_set(frame)
        graph = bpy.context.evaluated_depsgraph_get()
        times.append(1000 * (perf_counter() - start))
        for obj in sheets:
            verts = obj.evaluated_get(graph).data.vertices
            xyz = np.empty(3 * len(verts), dtype=np.float32)
            verts.foreach_get("co", xyz)
            samples.append(xyz)
    assert any(g.active_device == device for g in graph.scene_eval.physics_groups)
    assert np.isfinite(samples).all()
    if pinned:
        assert np.ptp(samples[-1][2::3]) > 0.05
    print(cuts, "pinned" if pinned else "free", count, round(median(times[4:]), 3), "ms", flush=True)
    return np.array(samples)


device, path = sys.argv[sys.argv.index("--") + 1:]
cases = [(8, True), (24, False), (24, True), (26, True), (27, True), (33, True), (48, True), (24, True, 3)]
np.savez(path, **{str(case): simulate(device, *case) for case in cases})
