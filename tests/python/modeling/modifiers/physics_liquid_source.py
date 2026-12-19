# SPDX-FileCopyrightText: 2026 Blender Authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Native liquid source sampling and scene evaluation."""

from pathlib import Path
from tempfile import TemporaryDirectory

import bpy
import numpy as np


def mesh_at(obj, frame):
    bpy.context.scene.frame_set(frame)
    return obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).data


def positions(obj, frame):
    mesh = mesh_at(obj, frame)
    return np.array([v.co[:] for v in mesh.vertices])


def volume():
    bpy.ops.mesh.primitive_cube_add(size=0.4, location=(0, 0, 1))
    obj = bpy.context.object
    obj.modifiers.new("Water", 'LIQUID')
    return obj


def check_fill():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    obj = volume()
    obj.scale = (2, 1, 0.5)
    body = obj.modifiers["Water"]
    assert body.density == 1000 and body.iterations == 5
    initial = positions(obj, 1)
    assert initial.shape == (64, 3), initial.shape
    assert [len(np.unique(axis)) for axis in initial.T] == [8, 4, 2]
    falling = positions(obj, 4)
    assert falling[:, 2].mean() < -0.1
    mesh = mesh_at(obj, 4)
    assert not mesh.polygons
    assert [v.value for v in mesh.attributes["id"].data] == list(range(64))
    assert all(v.vector.z < 0 for v in mesh.attributes["velocity"].data)
    np.testing.assert_array_equal(positions(obj, 1), initial)
    np.testing.assert_array_equal(positions(obj, 4), falling)
    body.show_viewport = False
    assert len(mesh_at(obj, 1).polygons) == 6
    body.show_viewport = True
    body.spacing = 0.2
    assert len(positions(obj, 1)) == 8
    other = obj.copy()
    bpy.context.collection.objects.link(other)
    other.location.x = 2
    bpy.context.scene.physics_groups.new("Other").assign(other)
    other.modifiers["Water"].spacing = 0.1
    assert len(positions(other, 1)) == 64
    assert len(positions(obj, 1)) == 8
    with TemporaryDirectory() as directory:
        path = str(Path(directory) / "source.blend")
        name = obj.name
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
        assert len(positions(bpy.data.objects[name], 1)) == 8


def check_stack():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    obj = volume()
    obj.modifiers.clear()
    upstream = obj.modifiers.new("Before", 'ARRAY')
    upstream.relative_offset_displace.x = 1.5
    body = obj.modifiers.new("Water", 'LIQUID')
    assert len(positions(obj, 1)) == 128
    upstream.count = 3
    assert len(positions(obj, 1)) == 192
    body.spacing = 0.0001
    assert len(mesh_at(obj, 1).polygons) == 18
    body.spacing = 1
    assert len(mesh_at(obj, 1).polygons) == 18
    body.spacing = 0.1
    assert len(positions(obj, 1)) == 192
    other = volume()
    assert len(mesh_at(other, 1).polygons) == 6
    bpy.data.objects.remove(other, do_unlink=True)
    bpy.ops.mesh.primitive_plane_add()
    plane = bpy.context.object
    plane.modifiers.new("Water", 'LIQUID')
    bpy.context.scene.physics_groups.new("Plane").assign(plane)
    assert len(mesh_at(plane, 1).polygons) == 1


check_fill()
check_stack()


def check_undo():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    obj = volume()
    name = obj.name
    bpy.ops.ed.undo_push(message="Liquid fill")
    obj.modifiers[0].spacing = 0.2
    assert len(positions(obj, 1)) == 8
    bpy.ops.ed.undo_push(message="Coarser liquid")
    assert bpy.ops.ed.undo() == {'FINISHED'}
    assert len(positions(bpy.data.objects[name], 1)) == 64


check_undo()
