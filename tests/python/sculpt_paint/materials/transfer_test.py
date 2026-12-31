# SPDX-License-Identifier: GPL-2.0-or-later
"""Mirror UVs without changing topology and inspect closest hits after triangulation."""
import bpy
import numpy as np
from bl_operators import material_transfer as tr, material_history as h

ctx = bpy.context


def fixture():
    bpy.ops.object.select_all(action='DESELECT')
    bpy.ops.mesh.primitive_plane_add()
    obj = ctx.object
    obj.name = "Painted panel"
    obj.data.materials.append(bpy.data.materials.new("Coating"))
    obj.active_material.paint_stack.resolution = 64
    bpy.ops.material.paint_stack_setup(editable=True)
    layer = obj.active_material.paint_stack.active
    data = h.pixels(layer.coverage)
    data[:, :22] = 1.
    layer.coverage.pixels.foreach_set(data.ravel())
    layer.coverage.update()
    layer.coverage.pack()
    assert bpy.ops.material.paint_record() == {'FINISHED'}
    assert bpy.ops.material.paint_transfer() == {'CANCELLED'}
    other = obj.copy()
    other.data = obj.data.copy()
    other.name = "New UVs"
    other.active_material = bpy.data.materials.new("Previous")
    ctx.collection.objects.link(other)
    other.select_set(True)
    for p in other.data.uv_layers.active.uv:
        p.vector.x = 1-p.vector.x
    ctx.view_layer.update()
    return obj, other


def test():
    source, target = fixture()
    original = source.active_material.paint_stack.active.coverage
    token = h.signature(original)
    assert bpy.ops.material.paint_transfer(mode='TOPOLOGY') == {'FINISHED'}
    stack = target.active_material.paint_stack
    assert stack.source_object == target and stack.active.coverage != original
    assert stack.uid != source.active_material.paint_stack.uid
    # Shared triangle diagonal is not a UV overlap.
    np.testing.assert_array_equal(h.pixels(stack.active.coverage)[..., 3], h.pixels(original)[:, ::-1, 3])
    assert bpy.ops.material.transfer_review(action='REVERT') == {'FINISHED'}
    assert target.active_material.name == "Previous" and h.signature(original) == token
    source.select_set(False)
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.mesh.quads_convert_to_tris()
    bpy.ops.object.mode_set(mode='OBJECT')
    source.select_set(True)
    ctx.view_layer.objects.active = source
    assert bpy.ops.material.paint_transfer(mode="TOPOLOGY") == {'CANCELLED'}
    target.location.z = .3
    ctx.view_layer.update()
    state, *_ = tr.mapping(source, target, 'NEAREST', .01, 1001)
    assert (state == 2).sum() > 4000
    target.location.z = .001
    ctx.view_layer.update()
    assert bpy.ops.material.paint_transfer(mode="NEAREST", limit=.01) == {'FINISHED'}
    coverage = target.active_material.paint_stack.active.coverage
    assert h.pixels(coverage)[:, -10:, 3].mean() > .95
    coverage.pixels[3] = 1.
    coverage.update()
    assert bpy.ops.material.transfer_review(action='ACCEPT') == {'FINISHED'}
    assert not target.active_material.get("gu_transfer") and coverage.pixels[3] == 1.
    assert h.signature(original) == token
    target.data.flip_normals()
    state, *_ = tr.mapping(source, target, 'NEAREST', .01, 1001)
    assert (state == 4).sum() > 4000
    target.data.flip_normals()
    for poly in target.data.polygons:
        for i, index in enumerate(poly.loop_indices):
            target.data.uv_layers.active.uv[index].vector = ((0, 0), (1, 0), (0, 1))[i]
    state, *_ = tr.mapping(source, target, 'NEAREST', .01, 1001)
    assert (state == 3).sum() > 1800
    print("PASS UV replacement, closest, discard, missed, back-facing and local repairs")


if __name__ == "__main__":
    test()
