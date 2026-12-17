# SPDX-FileCopyrightText: 2026 Blender Authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Run with blender -b -t 4 -P cloth_contact_benchmark.py -- CUDA /tmp/samples.npz."""

from statistics import median
import sys
from time import perf_counter

import bpy
import numpy as np


def grid(x, z, cuts, size):
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=cuts, y_subdivisions=cuts,
                                    size=size, location=(x, 0, z))
    bpy.ops.object.transform_apply(location=True)
    return bpy.context.object


def measure(case, device):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.physics_device = device
    if case != 'free':
        floor = grid(0, 0, 64, 1.5)
        if case == 'closed':
            solid = floor.modifiers.new("Slab", 'SOLIDIFY')
            solid.thickness = 0.1
            bpy.ops.object.modifier_apply(modifier=solid.name)
        floor.modifiers.new("Floor", 'COLLISION')
    sheets = []
    for x, z in {'multi': [(-0.3, 0.04), (0.3, 0.04)],
                 'layers': [(0, 0.04), (0, 0.08)]}.get(case, [(0, 0.04)]):
        sheet = grid(x, z, 24, 0.5)
        cloth = sheet.modifiers.new("Sheet", 'CLOTH')
        cloth.collision_settings.use_self_collision = case == 'self'
        sheets.append(sheet)
    timings, samples = [], []
    for frame in range(1, 14):
        start = perf_counter()
        scene.frame_set(frame)
        graph = bpy.context.evaluated_depsgraph_get()
        timings.append((perf_counter() - start) * 1000)
        for obj in sheets:
            verts = obj.evaluated_get(graph).data.vertices
            coords = np.empty(3 * len(verts), dtype=np.float32)
            verts.foreach_get("co", coords)
            samples.append(coords)
    assert any(g.active_device == device for g in graph.scene_eval.physics_groups)
    assert np.isfinite(samples).all()
    print(case, round(median(timings[4:]), 2), "ms", samples[-1][2::3].mean(), flush=True)
    return np.array(samples)


device, path = sys.argv[sys.argv.index("--") + 1:]
np.savez(path, **{case: measure(case, device) for case in ('free', 'floor', 'self', 'multi', 'layers', 'closed')})
