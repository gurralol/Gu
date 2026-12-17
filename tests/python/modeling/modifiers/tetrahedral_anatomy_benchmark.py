# SPDX-FileCopyrightText: 2026 Blender Authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Run with -b -t 4 --factory-startup --python-exit-code 1 -P this_file -- DIRECTORY CUDA
Append 'record' on the reference build. Keep the directory to reuse identical tetrahedra.
"""

import statistics
import sys
import time
from pathlib import Path

import bpy
import numpy as np


def fixture(path, device):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.physics_device = device
    scene.render.fps = 60
    scene.physics_frame_end = 13
    for j in range(3):
        bpy.ops.mesh.primitive_uv_sphere_add(
            segments=32, ring_count=32, radius=0.013, location=((2 * j + 0.5) * 0.052, -0.033, 0.2))
        bone = bpy.context.object
        bone.name = f"Bone{j}"
        bone.scale.z = 6
        bone.modifiers.new("Collider", 'COLLISION')
        bone.collision.thickness_outer = 0.002
        for frame, y in ((1, -0.033), (13, -0.023)):
            bone.location.y = y
            bone.keyframe_insert(data_path="location", frame=frame)

    for i in range(6):
        bpy.ops.mesh.primitive_uv_sphere_add(segments=16, ring_count=15, radius=0.025, location=(i * 0.052, 0, 0.2))
        obj = bpy.context.object
        obj.name = f"Muscle{i}"
        obj.scale.z = 3
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        pins = obj.vertex_groups.new(name="Pins")
        pins.add([v.index for v in obj.data.vertices if v.co.z > 0.065], 1.0, 'REPLACE')
        obj.modifiers.new("Volume", 'TETRAHEDRALIZE').target_size = 0
        bpy.ops.object.modifier_apply(modifier="Volume")
        body = obj.modifiers.new("Body", 'TETRAHEDRAL_SOFT_BODY')
        body.pin_groups.new().vertex_group = pins.name
        body.use_floor = False
        for frame, y in ((1, 0), (13, 0.01)):
            obj.location.y = y
            obj.keyframe_insert(data_path="location", frame=frame)
    scene.frame_set(1)
    bpy.ops.wm.save_as_mainfile(filepath=str(path))


def positions():
    depsgraph = bpy.context.evaluated_depsgraph_get()
    return np.array([tuple(obj.matrix_world @ vertex.co) for i in range(6)
                     for obj in [bpy.data.objects[f"Muscle{i}"].evaluated_get(depsgraph)]
                     for vertex in obj.data.vertices])


def run(directory, device, record, case):
    path = directory / "six-muscles.blend"
    if not path.exists():
        fixture(path, device)
    bpy.ops.wm.open_mainfile(filepath=str(path))
    scene = bpy.context.scene
    scene.physics_device = device
    for j in range(3):
        bone = bpy.data.objects[f"Bone{j}"]
        if case == "far":
            bone.delta_location.y = -1
        if case == "internal":
            bone.modifiers["Collider"].show_viewport = False
    if case == "off":
        for i in range(6):
            bpy.data.objects[f"Muscle{i}"].modifiers["Body"].use_collision = False
    if case == "preview":
        scene.physics_quality = 'PREVIEW'
    samples = []
    times = []
    if case == "bake":
        start = time.perf_counter()
        bpy.ops.ptcache.bake_all(bake=True)
        elapsed = time.perf_counter() - start
        assert scene.physics_groups[0].point_cache.is_baked
        print(device, "bake seconds", round(elapsed, 3), flush=True)
    for frame in range(1, 14):
        start = time.perf_counter()
        scene.frame_set(frame)
        times.append((time.perf_counter() - start) * 1000)
        samples.append(positions())
    evaluated = bpy.data.objects["Muscle0"].evaluated_get(bpy.context.evaluated_depsgraph_get())
    if case != "bake":
        assert evaluated.modifiers["Body"].active_physics_device == device
        print(device, case, "median ms", round(statistics.median(times[3:]), 2), flush=True)
    samples = np.array(samples)
    assert np.isfinite(samples).all()
    if case == "preview":
        standard = np.load(directory / f"{device}-full.npy")
        delta = np.linalg.norm(samples - standard, axis=2) * 1000
        print(device, "Preview vs Standard mm, mean and max", delta.mean(), delta.max(), flush=True)
        for frame in (4, 10, 13):
            scene.frame_set(frame)
            np.testing.assert_allclose(positions(), samples[frame - 1], rtol=0, atol=2e-6)
        return
    if case == "bake":
        standard = np.load(directory / f"{device}-full.npy")
        np.testing.assert_allclose(samples, standard, rtol=0, atol=2e-6)
    ref = directory / f"{device}-{case}.npy"
    if record:
        np.save(ref, samples)
    else:
        expected = np.load(ref)
        print(case, "max error", abs(samples - expected).max(), flush=True)
        np.testing.assert_allclose(samples, expected, rtol=0, atol=2e-6)


args = sys.argv[sys.argv.index("--") + 1:]
directory = Path(args[0]).resolve()
directory.mkdir(parents=True, exist_ok=True)
for case in ("full", "far", "internal", "off", "preview", "bake"):
    run(directory, args[1], "record" in args, case)
