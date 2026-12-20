# SPDX-FileCopyrightText: 2026 Blender Authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Native liquid records share the scene's point cache and bake slots."""

from pathlib import Path
from tempfile import TemporaryDirectory

import sys

import bpy
import numpy as np


def action(group, op, **kwargs):
    with bpy.context.temp_override(point_cache=group.point_cache):
        assert op(**kwargs) == {'FINISHED'}


def sample(obj, f, sub=0):
    bpy.context.scene.frame_set(f, subframe=sub)
    mesh = obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
    assert len(mesh.vertices) == 64, (f, len(mesh.vertices))
    return np.array([(*v.co, *vel.vector, ident.value) for v, vel, ident in
                     zip(mesh.vertices, mesh.attributes["velocity"].data, mesh.attributes["id"].data)])


def run(directory, disk):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.physics_frame_end = 8
    scene.physics_device = 'CUDA' if sys.argv[-1] == 'CUDA' else 'CPU'
    group = scene.physics_groups[0]
    bpy.ops.mesh.primitive_cube_add(size=0.4, location=(0, 0, 1))
    obj = bpy.context.object
    # Removing gravity must leave the unbaked slot stationary, including the free surface.
    obj.modifiers.new("Liquid", 'LIQUID').surface_tension = 0
    samples = {f: sample(obj, f) for f in range(1, 9)}
    assert bpy.context.evaluated_depsgraph_get().scene_eval.physics_groups[0].active_device == scene.physics_device
    assert samples[8][:, 2].mean() < -0.3
    for f in (3, 5, 1, 8):
        np.testing.assert_array_equal(samples[f], sample(obj, f))
    path = directory / ("disk.blend" if disk else "memory.blend")
    bpy.ops.wm.save_as_mainfile(filepath=str(path))
    group.point_cache.use_disk_cache = disk
    action(group, bpy.ops.ptcache.bake, bake=True)
    assert group.point_cache.is_baked
    obj.name = "Renamed"
    scene.gravity.z = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(path))
    bpy.ops.wm.open_mainfile(filepath=str(path))
    scene = bpy.context.scene
    group = scene.physics_groups[0]
    obj = bpy.data.objects["Renamed"]
    assert group.point_cache.is_baked
    for f in (8, 2, 4):
        np.testing.assert_array_equal(samples[f], sample(obj, f))
    np.testing.assert_allclose(sample(obj, 4, 0.5), (samples[4] + samples[5]) * 0.5, atol=1e-6)
    # Partial rebakes reconstruct the prefix, including the liquid velocity.
    scene.gravity.z = -9.81
    scene.frame_set(5)
    action(group, bpy.ops.ptcache.bake, bake=True, from_current_frame=True)
    np.testing.assert_array_equal(sample(obj, 8), samples[8])
    scene.gravity.z = 0
    receiver = scene.physics_groups.new("Receiver")
    receiver.baked_source = group
    try:
        action(receiver, bpy.ops.ptcache.bake, bake=True)
    except RuntimeError as err:
        assert "Liquid" in str(err), err
    else:
        raise AssertionError("A baked liquid cannot supply a motion input")
    receiver.baked_source = None
    action(group, bpy.ops.ptcache.add)
    assert not group.point_cache.is_baked
    sample(obj, 1)
    np.testing.assert_allclose(sample(obj, 7), samples[1], atol=1e-6)
    action(group, bpy.ops.ptcache.remove)
    np.testing.assert_array_equal(sample(obj, 7), samples[7])
    if disk:
        files = list((directory / "blendcache_disk").glob("*.bphys"))
        assert len(files) == 8
        next(f for f in files if int(f.stem.rsplit("_", 2)[1]) == 5).unlink()
        bpy.ops.wm.open_mainfile(filepath=str(path))
        scene = bpy.context.scene
        group = scene.physics_groups[0]
        obj = bpy.data.objects["Renamed"]
        sample(obj, 4)
        scene.frame_set(5)
        mesh = obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
        assert len(mesh.polygons) == 6, "Missing sample published stale particles"
    action(group, bpy.ops.ptcache.free_bake)
    assert not group.point_cache.is_baked
    sample(obj, 1)
    np.testing.assert_allclose(sample(obj, 7), samples[1], atol=1e-6)
    action(group, bpy.ops.ptcache.bake, bake=True)
    assert group.point_cache.is_baked


with TemporaryDirectory() as temp:
    for mode in (False, True):
        run(Path(temp), mode)
