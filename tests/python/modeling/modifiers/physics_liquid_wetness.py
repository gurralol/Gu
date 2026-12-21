# SPDX-FileCopyrightText: 2026 Blender Authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Wetness belongs to evaluated receiver points and follows group replay."""

from pathlib import Path
from tempfile import TemporaryDirectory

import sys

import bpy
import numpy as np


def wet(obj, frame, sub=0):
    bpy.context.scene.frame_set(frame, subframe=sub)
    data = obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
    attr = data.attributes["liquid_wetness"]
    assert attr.domain == 'POINT' and attr.data_type == 'FLOAT'
    values = np.array([v.value for v in attr.data])
    assert np.all((values >= 0) & (values <= 1))
    return values


def setup():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    if sys.argv[-1] == "CUDA":
        scene.physics_device = 'CUDA'
    scene.physics_frame_end = 24
    scene.physics_substeps = 2
    bpy.ops.mesh.primitive_cube_add(size=0.4, location=(0, 0, 0.1))
    water = bpy.context.object
    water.scale.z = 0.5
    water.modifiers.new("Liquid", 'LIQUID').use_floor = True
    return scene


def check_cloth(path):
    scene = setup()
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=5, y_subdivisions=5, size=0.6)
    obj = bpy.context.object
    obj.name = "Fabric"
    pins = obj.vertex_groups.new(name="Pins")
    pins.add(range(len(obj.data.vertices)), 1, 'REPLACE')
    cloth = obj.modifiers.new("Fabric", 'CLOTH')
    cloth.settings.vertex_group_mass = pins.name
    assert not cloth.use_liquid_wetness
    cloth.use_liquid_wetness = True
    cloth.liquid_drying_time = 0.6
    for f, z in ((1, 0.27), (5, 0.12), (8, 0.12), (11, 0.5)):
        obj.location.z = z
        obj.keyframe_insert("location", frame=f)
    samples = [wet(obj, f) for f in range(1, 25)]
    assert samples[0].max() == 0 and max(s.max() for s in samples[1:8]) > 0.1 and samples[-1].max() == 0
    assert "liquid_wetness" not in obj.data.attributes
    for f in (5, 2, 20):
        np.testing.assert_array_equal(wet(obj, f), samples[f - 1])
    with bpy.context.temp_override(point_cache=scene.physics_groups[0].point_cache):
        assert bpy.ops.ptcache.bake(bake=True) == {'FINISHED'}
    bpy.ops.wm.save_as_mainfile(filepath=str(path))
    bpy.ops.wm.open_mainfile(filepath=str(path))
    obj = bpy.data.objects["Fabric"]
    for f in (24, 5, 1, 10):
        np.testing.assert_allclose(wet(obj, f), samples[f - 1], atol=1e-6)
    np.testing.assert_allclose(wet(obj, 5, 0.5), 0.5 * (samples[4] + samples[5]), atol=1e-6)


def check_hair():
    setup()
    curves = bpy.data.hair_curves.new("Guide")
    curves.add_curves([4])
    curves.points.foreach_set("position", [-0.15, 0.05, 0.15, -0.05, 0.05, 0.15,
                                          0.05, 0.05, 0.15, 0.15, 0.05, 0.15])
    obj = bpy.data.objects.new("Guide", curves)
    bpy.context.collection.objects.link(obj)
    md = obj.modifiers.new("Hair", 'STRAND')
    md.use_liquid_wetness = True
    bpy.context.view_layer.objects.active = obj
    assert bpy.ops.sculpt_curves.groom_wetness(value=.4) == {'FINISHED'}
    np.testing.assert_allclose(wet(obj, 1), .4)
    assert wet(obj, 2).max() > .4
    existing = curves.attributes.new("liquid_wetness", 'FLOAT', 'POINT')
    for v in existing.data:
        v.value = 0.375
    np.testing.assert_array_equal(wet(obj, 3), [0.375] * 4)


with TemporaryDirectory() as directory:
    check_cloth(Path(directory) / "wet.blend")
check_hair()
