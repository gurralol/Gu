# SPDX-FileCopyrightText: 2026 Blender Authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Variable-count source and drain, persistent IDs and fractional playback."""

from pathlib import Path
from tempfile import TemporaryDirectory

import sys

import bpy
import numpy as np


def read(obj):
    mesh = obj.data
    md = obj.modifiers["Jet"]
    assert md.particle_count == len(mesh.vertices) == md.emitted_count - md.drained_count
    if not mesh.vertices:
        return np.empty((0, 7))
    return np.array([(i.value, *(obj.matrix_world @ p.co), *v.vector)
                     for i, p, v in zip(mesh.attributes["id"].data, mesh.vertices, mesh.attributes["velocity"].data)])


def sample(frame, sub=0):
    bpy.context.scene.frame_set(frame, subframe=sub)
    return read(bpy.data.objects["Tap"].evaluated_get(bpy.context.evaluated_depsgraph_get()))


class Capture(bpy.types.RenderEngine):
    bl_idname = "FLOW_TEST"
    bl_label = "Flow Test"

    def render(self, depsgraph):
        self.__class__.points = read(bpy.data.objects["Tap"].evaluated_get(depsgraph))
        result = self.begin_result(0, 0, 4, 4)
        self.end_result(result)


def run(directory, disk):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    if sys.argv[-1] == "CUDA":
        scene.physics_device = 'CUDA'
    scene.render.fps = 24
    scene.physics_frame_end = 10
    scene.physics_substeps = 2
    scene.gravity.z = 0
    bpy.ops.mesh.primitive_cube_add(size=0.1)
    obj = bpy.context.object
    obj.name = "Tap"
    md = obj.modifiers.new("Jet", 'LIQUID')
    md.surface_tension = 0
    md.use_inflow = md.use_drain = True
    md.inherited_velocity = 0.5
    md.particle_limit = 6
    for f in range(1, 11):
        obj.location.x = 0.4 * (f - 1)
        obj.keyframe_insert("location", frame=f)
        md.inflow_rate = 36 if f <= 7 else 0
        md.keyframe_insert("inflow_rate", frame=f)
        md.drain_height = 1 if f == 6 or f >= 9 else -1
        md.keyframe_insert("drain_height", frame=f)

    samples = {f: sample(f) for f in range(1, 11)}
    counts = [len(s) for s in samples.values()]
    assert counts[:5] == [0, 1, 3, 4, 6] and counts[5] == counts[-1] == 0, counts
    np.testing.assert_allclose(samples[2][0, 4:], [4.8, 0, 0], atol=1e-5)
    assert samples[7][0, 0] > samples[5][-1, 0]
    for f in (2, 5, 1, 7):
        np.testing.assert_array_equal(sample(f), samples[f])
    path = directory / ("disk.blend" if disk else "memory.blend")
    bpy.ops.wm.save_as_mainfile(filepath=str(path))
    cache = scene.physics_groups[0].point_cache
    cache.use_disk_cache = disk
    with bpy.context.temp_override(point_cache=cache):
        assert bpy.ops.ptcache.bake(bake=True) == {'FINISHED'}
    bpy.ops.wm.save_as_mainfile(filepath=str(path))
    bpy.ops.wm.open_mainfile(filepath=str(path))
    scene = bpy.context.scene
    for f in (10, 7, 1, 3, 6, 8):
        np.testing.assert_array_equal(sample(f), samples[f])
    np.testing.assert_allclose(sample(5, 0.5), samples[5], atol=1e-6)
    assert not len(sample(1, 0.5))
    expected = (samples[2] + samples[3][:1]) / 2
    np.testing.assert_allclose(sample(2, 0.5), expected, atol=1e-6)
    bpy.utils.register_class(Capture)
    old = scene.render.engine
    try:
        bpy.ops.object.camera_add()
        scene.camera = bpy.context.object
        scene.render.engine = Capture.bl_idname
        scene.render.resolution_x = scene.render.resolution_y = 4
        bpy.ops.render.render()
        np.testing.assert_allclose(Capture.points, expected, atol=1e-6)
    finally:
        scene.render.engine = old
        bpy.utils.unregister_class(Capture)
    scene.frame_set(4)
    with bpy.context.temp_override(point_cache=scene.physics_groups[0].point_cache):
        assert bpy.ops.ptcache.bake(bake=True, from_current_frame=True) == {'FINISHED'}
    for f in (5, 7, 8, 10):
        np.testing.assert_array_equal(sample(f), samples[f])


with TemporaryDirectory() as directory:
    for disk in (False, True):
        run(Path(directory), disk)
