# SPDX-FileCopyrightText: 2026 Blender Authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Whitewater is a stateless output of the group bake with persistent parent IDs."""

from pathlib import Path
from tempfile import TemporaryDirectory

import sys

import bpy
import numpy as np


def sample(mode, frame, sub=0):
    obj = bpy.data.objects["Tap"]
    obj.modifiers[0].surface_detail = mode
    scene = bpy.context.scene
    scene.frame_set(frame, subframe=sub)
    assert scene.physics_groups[0].point_cache.is_baked
    ev = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    mesh = ev.data
    assert len(mesh.vertices) <= ev.modifiers[0].particle_count <= 16
    if not mesh.vertices:
        return {}
    attrs = mesh.attributes
    result = {}
    for i, v in enumerate(mesh.vertices):
        parent = attrs["id"].data[i].value
        assert parent not in result
        data = (*v.co, *attrs["velocity"].data[i].vector)
        if mode == 'WHITEWATER':
            kind = attrs["whitewater_type"].data[i].value
            radius = attrs["radius"].data[i].value
            assert kind in (1, 2, 3) and radius > 0
            data += (kind, radius)
        result[parent] = data
    return result


bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
if sys.argv[-1] == "CUDA":
    scene.physics_device = "CUDA"
scene.physics_frame_end = 16
scene.render.fps = 24
bpy.ops.mesh.primitive_cube_add(size=0.1)
obj = bpy.context.object
obj.name = "Tap"
md = obj.modifiers.new("Jet", 'LIQUID')
md.use_inflow = md.use_drain = True
md.drain_height = -0.75
md.particle_limit = 16
md.inflow_rate = 12
md.inherited_velocity = 0
for f in range(1, 17):
    obj.location.x = f * 0.25
    obj.keyframe_insert("location", frame=f)
scene.frame_set(1)
with bpy.context.temp_override(point_cache=scene.physics_groups[0].point_cache):
    assert bpy.ops.ptcache.bake(bake=True) == {'FINISHED'}

primary = sample('PARTICLES', 15)
assert primary and min(primary) > 0
assert not sample('WHITEWATER', 1)
spray = sample('WHITEWATER', 15)
assert spray and spray.keys() <= primary.keys()
for parent, point in spray.items():
    assert point[6] == 1
    np.testing.assert_array_equal(point[3:6], primary[parent][3:6])
sub = sample('WHITEWATER', 12, 0.5)
assert sub
assert sample('PARTICLES', 15) == primary
assert sample('WHITEWATER', 15) == spray
with TemporaryDirectory() as directory:
    path = str(Path(directory) / "spray.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    assert sample('WHITEWATER', 12, 0.5) == sub
    assert sample('WHITEWATER', 15) == spray
    assert sample('PARTICLES', 15) == primary
