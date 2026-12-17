# SPDX-FileCopyrightText: 2026 Blender Authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Run Blender with -b -t 4 --factory-startup --python-exit-code 1 -P this_file -- CPU (or CUDA).
Append "moving" to compare motion against a stationary grid of the same size.
"""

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
    scene.physics_groups[0].show_diagnostics = case == "diagnostic"
    contact = case in {"touch", "land", "tiny", "translate", "rotate", "deform", "diagnostic"}
    sliding = case in {"slide", "friction"}
    if sliding:
        scene.gravity = (2, 0, -9.81)
    if case in {"rest", "touch"}:
        scene.gravity = (0, 0, 0)
    if case == "closed":
        bpy.ops.mesh.primitive_cube_add(size=4, location=(0, 0, -2))
    else:
        z = 0 if sliding or contact else -10
        bpy.ops.mesh.primitive_grid_add(
            x_subdivisions=subdivisions, y_subdivisions=subdivisions, size=2 if sliding else 4, location=(0, 0, z))
    platform = bpy.context.object
    if case == "deform":
        platform.shape_key_add(name="Basis")
        lift = platform.shape_key_add(name="Distant")
        lift.data[0].co.z += 0.1
        for frame, value in ((1, 0), (23, 1)):
            lift.value = value
            lift.keyframe_insert(data_path="value", frame=frame)
    if case in {"far_move", "tiny", "translate", "rotate"}:
        for frame, value in ((1, 0), (23, 1)):
            if case == "rotate":
                platform.rotation_euler.z = value * 0.22
                platform.keyframe_insert(data_path="rotation_euler", frame=frame)
            else:
                platform.location.x = value * (0.00022 if case == "tiny" else 0.22)
                platform.keyframe_insert(data_path="location", frame=frame)
    if case != "none":
        platform.modifiers.new("Collider", 'COLLISION')
        platform.collision.thickness_outer = 0.005
        if sliding:
            platform.collision.cloth_friction = 40 if case == "friction" else 0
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
    points = [evaluated.matrix_world @ vertex.co for vertex in evaluated.data.vertices]
    bottom = min(point.z for point in points)
    mean_x = statistics.mean(point.x for point in points)
    if sliding or contact or case == "closed":
        assert abs(bottom - 0.02) < 0.003, bottom
    elif case == "rest":
        assert abs(bottom - 0.02) < 1e-6, bottom
    else:
        assert bottom < -0.5, bottom
    print(json.dumps(dict(device=device, case=case, subdivisions=subdivisions, bottom=bottom, mean_x=mean_x,
                          median_ms=round(statistics.median(times[4:]), 2))), flush=True)
    return mean_x


if __name__ == "__main__":
    device = sys.argv[sys.argv.index("--") + 1]
    if sys.argv[-1] == "moving":
        for case in ("far", "far_move", "land", "tiny", "translate", "rotate", "deform", "diagnostic", "land"):
            displacement = benchmark(device, case, 128)
            if case == "translate":
                assert displacement > 0.01, displacement
        sys.exit(0)
    for case in ("none", "far", "rest", "touch", "land", "closed"):
        benchmark(device, case, 1)
    for case in ("far", "land"):
        benchmark(device, case, 128)
    free = benchmark(device, "slide", 64)
    friction = benchmark(device, "friction", 64)
    assert 0 < friction < free, (friction, free)
