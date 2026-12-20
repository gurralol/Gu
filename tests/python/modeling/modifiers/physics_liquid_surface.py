# SPDX-FileCopyrightText: 2026 Blender Authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""A water surface is a view of the group's particle cache."""

import sys

import bpy
import bmesh
import numpy as np


def mesh_at(frame):
    scene.frame_set(frame)
    return water.evaluated_get(bpy.context.evaluated_depsgraph_get()).data


def check_surface(frame, islands=1):
    mesh = mesh_at(frame)
    assert mesh.polygons and mesh.materials[0].original == material
    assert all(p.material_index == 0 and p.area > 0 for p in mesh.polygons)
    bm = bmesh.new()
    bm.from_mesh(mesh)
    assert all(edge.is_manifold and edge.is_contiguous for edge in bm.edges)
    assert bm.calc_volume(signed=True) > 0
    assert len(bm.verts) - len(bm.edges) + len(bm.faces) == 2 * islands
    bm.free()
    coords = np.array([v.co[:] for v in mesh.vertices])
    velocity = np.array([v.vector[:] for v in mesh.attributes["velocity"].data])
    assert np.isfinite(coords).all() and np.isfinite(velocity).all()
    return coords, velocity


bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
if sys.argv[-1] == "CUDA":
    scene.physics_device = "CUDA"
scene.physics_frame_end = 5
bpy.ops.mesh.primitive_cube_add(size=0.4, location=(0, 0, 1))
water = bpy.context.object
material = bpy.data.materials.new("Water")
water.data.materials.append(material)
md = water.modifiers.new("Liquid", 'LIQUID')
assert md.surface_detail == 'PARTICLES'
group = scene.physics_groups[0]
with bpy.context.temp_override(point_cache=group.point_cache):
    assert bpy.ops.ptcache.bake(bake=True) == {'FINISHED'}
particles = np.array([v.co[:] for v in mesh_at(4).vertices])
md.surface_detail = 'SURFACE'
coords, velocity = check_surface(4)
assert velocity[:, 2].max() < -0.5
assert water.evaluated_get(bpy.context.evaluated_depsgraph_get()).modifiers[0].particle_count == 64


class Capture(bpy.types.RenderEngine):
    bl_idname = "LIQUID_TEST"
    bl_label = "Liquid Test"

    def render(self, depsgraph):
        mesh = water.evaluated_get(depsgraph).data
        self.__class__.points = np.array([v.co[:] for v in mesh.vertices])
        result = self.begin_result(0, 0, 4, 4)
        self.end_result(result)


bpy.utils.register_class(Capture)
old = scene.render.engine
try:
    bpy.ops.object.camera_add()
    scene.camera = bpy.context.object
    scene.render.engine = Capture.bl_idname
    scene.render.resolution_x = scene.render.resolution_y = 4
    bpy.ops.render.render()
    np.testing.assert_array_equal(Capture.points, coords)
finally:
    scene.render.engine = old
    bpy.utils.unregister_class(Capture)

md.surface_detail = 'FINE'
assert len(check_surface(4)[0]) > len(coords)
md.surface_detail = 'SURFACE'
check_surface(1)
np.testing.assert_array_equal(check_surface(4)[0], coords)
md.surface_detail = 'PARTICLES'
np.testing.assert_array_equal([v.co[:] for v in mesh_at(4).vertices], particles)
assert group.point_cache.is_baked
with bpy.context.temp_override(point_cache=group.point_cache):
    assert bpy.ops.ptcache.free_bake() == {'FINISHED'}

# A single layer and two isolated drops must each form a watertight surface.
scene.gravity.z = 0
md.surface_tension = 0
water.scale.z = 0.25
md.surface_detail = 'SURFACE'
still = check_surface(1)[0]
np.testing.assert_array_equal(still, check_surface(5)[0])
# A free surface can now contract even in zero gravity. Confirm material edits
# invalidate the solver while switching detail alone leaves positions unchanged.
md.surface_tension = 0.1
scene.frame_set(1)
contracted = check_surface(5)[0]
assert np.ptp(contracted[:, 0]) < np.ptp(still[:, 0])
md.surface_tension = 0
scene.frame_set(1)
water.scale = (0.25, 0.25, 0.25)
water.modifiers.clear()
array = water.modifiers.new("Separate drops", 'ARRAY')
array.relative_offset_displace.x = 6
md = water.modifiers.new("Liquid", 'LIQUID')
md.surface_detail = 'HIGH'
check_surface(1, islands=2)

scene.physics_frame_start = 3
assert not mesh_at(1).vertices
