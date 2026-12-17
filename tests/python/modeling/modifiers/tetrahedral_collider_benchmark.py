# SPDX-FileCopyrightText: 2026 Blender Authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Run Blender with -b -t 4 --factory-startup --python-exit-code 1 -P this_file -- CPU (or CUDA)."""

import json
import statistics
import sys
import time

import bpy


def benchmark(device, case, subdivisions):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.physics_device = device
    scene.render.fps = 60
    if case in {"rest", "touch"}:
        scene.gravity = (0, 0, 0)
    if case == "closed":
        bpy.ops.mesh.primitive_cube_add(size=4, location=(0, 0, -2))
    else:
        z = 0 if case in {"touch", "land"} else -10
        bpy.ops.mesh.primitive_grid_add(
            x_subdivisions=subdivisions, y_subdivisions=subdivisions, size=4, location=(0, 0, z))
    platform = bpy.context.object
    if case != "none":
        platform.modifiers.new("Collider", 'COLLISION')
        platform.collision.thickness_outer = 0.005
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, 0.52))
    cube = bpy.context.object
    cube.modifiers.new("Volume", 'TETRAHEDRALIZE').target_size = 0.1
    cube.modifiers.new("Body", 'TETRAHEDRAL_SOFT_BODY').use_floor = False
    times = []
    for frame in range(1, 24):
        start = time.perf_counter()
        scene.frame_set(frame)
        times.append((time.perf_counter() - start) * 1000)
    evaluated = cube.evaluated_get(bpy.context.evaluated_depsgraph_get())
    assert evaluated.modifiers["Body"].active_physics_device == device
    bottom = min((evaluated.matrix_world @ vertex.co).z for vertex in evaluated.data.vertices)
    if case in {"touch", "land", "closed"}:
        assert abs(bottom - 0.02) < 0.003, bottom
    elif case == "rest":
        assert abs(bottom - 0.02) < 1e-6, bottom
    else:
        assert bottom < -0.5, bottom
    print(json.dumps(dict(device=device, case=case, subdivisions=subdivisions, bottom=bottom,
                          median_ms=round(statistics.median(times[4:]), 2))), flush=True)


if __name__ == "__main__":
    device = sys.argv[sys.argv.index("--") + 1]
    for case in ("none", "far", "rest", "touch", "land", "closed"):
        benchmark(device, case, 1)
    for case in ("far", "land"):
        benchmark(device, case, 128)
