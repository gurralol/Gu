# SPDX-FileCopyrightText: 2026 Blender Authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Measure evaluated frames of a falling block. Pass requested devices after --."""

import statistics
import sys
import time

import bpy
import numpy as np


def benchmark(device, shape):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.physics_device = device
    scene.physics_frame_end = 5
    scene.physics_substeps = 1
    bpy.ops.mesh.primitive_cube_add(size=1)
    obj = bpy.context.object
    md = obj.modifiers.new("Liquid", 'LIQUID')
    md.spacing = 0.03125
    md.use_collision = md.use_floor = False
    obj.scale = [n * md.spacing for n in shape]
    count = int(np.prod(shape))
    samples = []
    for frame in range(1, 6):
        start = time.perf_counter()
        scene.frame_set(frame)
        graph = bpy.context.evaluated_depsgraph_get()
        ev = obj.evaluated_get(graph)
        samples.append(1000 * (time.perf_counter() - start))
        assert ev.modifiers[0].particle_count == count, (count, ev.modifiers[0].particle_count)
        active = graph.scene_eval.physics_groups[0].active_device
        assert device == 'AUTO' or active == device
        coords = np.empty(3 * count, dtype=np.float32)
        ev.data.vertices.foreach_get("co", coords)
        assert np.isfinite(coords).all()
        height = coords[2::3].mean()
        if frame == 1:
            initial = height
    assert height < initial
    print("liquid_scale", device, active, count, round(statistics.median(samples[2:]), 2), flush=True)


for backend in sys.argv[sys.argv.index("--") + 1:]:
    for dimensions in [(10, 10, 10), (25, 20, 20), (50, 40, 25), (50, 50, 40), (100, 100, 50)]:
        benchmark(backend, dimensions)
