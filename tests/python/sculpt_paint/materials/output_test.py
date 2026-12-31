# SPDX-License-Identifier: GPL-2.0-or-later
"""Compare shader inspection, evaluated textures and linear EXR delivery."""
from pathlib import Path
import tempfile

import bpy
import numpy as np
from bl_operators import material_output, material_recipe, paint_export
from bl_operators.paint_stack import principled


def pixels(image):
    data = np.empty(len(image.pixels), np.float32)
    image.pixels.foreach_get(data)
    return data.reshape(-1, 4)


mat = bpy.context.object.active_material
stack = mat.paint_stack
stack.resolution = 64
bpy.ops.material.paint_stack_setup(editable=True)
layer = stack.active
layer.fill = True
layer.height = -.12
layer.color_settings.pattern = 'STRIPES'
original = principled(mat)
for role in ('MATERIAL', 'color', 'height', 'roughness', 'metallic'):
    group = material_output.show_preview(stack, role)
    shader = mat.node_tree.get_output_node('ALL').inputs["Surface"].links[0].from_node
    if role == 'MATERIAL':
        assert shader.type == 'BSDF_PRINCIPLED'
    else:
        assert shader.type == 'EMISSION'
        link = shader.inputs['Color'].links[0]
        if role == 'height':
            link = link.from_node.inputs[0].links[0]
        assert link.from_node.node_tree == group
        assert link.from_socket.name == material_output.v2.CHANNELS[role].label
with tempfile.TemporaryDirectory() as output:
    folder = paint_export.export_maps(mat, output)
    for role in material_output.v2.ROLES:
        actual = bpy.data.images.load(str(folder / (role + '.exr')))
        np.testing.assert_allclose(pixels(actual), pixels(group.nodes[role].image), atol=1e-5)
image = layer.coverage
layer.coverage = None
assert bpy.ops.material.paint_proof(channel='color') == {'CANCELLED'}
assert shader.inputs['Color'].links[0].from_node.node_tree == group
layer.coverage = image
assert bpy.ops.material.paint_proof(channel='CLOSE') == {'FINISHED'}
assert principled(mat) == original
assert not any(n.get("material_preview") for n in mat.node_tree.nodes)
print("PASS evaluated shader, unlit channel inspection, failure retention and linear export")


def rejected_preview():
    images = set(bpy.data.images)
    groups = set(bpy.data.node_groups)
    nodes = set(mat.node_tree.nodes)
    assert bpy.ops.material.paint_proof(channel='color') == {'CANCELLED'}
    assert images == set(bpy.data.images) and groups == set(bpy.data.node_groups)
    assert nodes == set(mat.node_tree.nodes)


def rejected_export(reason):
    with tempfile.TemporaryDirectory() as output:
        try:
            bpy.ops.material.paint_export(directory=output)
        except RuntimeError as error:
            assert reason in str(error), error
        else:
            raise AssertionError("Invalid export accepted")
        assert not list(Path(output).iterdir())


tree = mat.node_tree
live = tree.get_output_node('ALL')
live.target = 'CYCLES'
rejected_preview()
live.target = 'ALL'
stack.inspection = 'height'
assert bpy.ops.material.paint_proof(channel='MATERIAL') == {'FINISHED'}
assert stack.inspection == 'MATERIAL' and live.get("material_preview_original")
live.target = 'CYCLES'
rejected_preview()
assert tree.get_output_node('ALL').get("material_preview")
live.target = 'ALL'
assert bpy.ops.material.paint_proof(channel='CLOSE') == {'FINISHED'}
assert tree.get_output_node('ALL') == live
print("PASS missing shared output on initial preview and refresh without leaks")

stack.export_preset = 'ORM'
material_recipe.bind_maps(bpy.context, stack, ('AO', 'CURVATURE'))
source = stack.source_object
other = source.copy()
other.data = source.data.copy()
bpy.context.collection.objects.link(other)
other.data.vertices[0].co.x += .25
bpy.context.view_layer.objects.active = other
bpy.context.view_layer.update()
rejected_preview()
rejected_export("another object")
assert not any(entry.stale for entry in stack.maps)
bpy.context.view_layer.objects.active = source

assert bpy.ops.material.paint_proof(channel='MATERIAL') == {'FINISHED'}
source.data.vertices[0].co.x += .4
source.data.update()
bpy.context.view_layer.update()
rejected_export("Ambient Occlusion")
assert all(entry.stale for entry in stack.maps)
assert bpy.ops.material.paint_proof(channel='CLOSE') == {'FINISHED'}
stack.export_preset = 'SEPARATE'
material_output.v2.add_effect(layer, "Wear", map_role='CURVATURE')
stack.maps['CURVATURE'].stale = False
rejected_preview()
assert stack.maps['CURVATURE'].stale
stack.maps['CURVATURE'].stale = False
rejected_export("rebake CURVATURE")
assert bpy.ops.material.recipe_rebake() == {'FINISHED'}
assert bpy.ops.material.paint_proof(channel='color') == {'FINISHED'}
assert bpy.ops.material.paint_proof(channel='CLOSE') == {'FINISHED'}
print("PASS wrong object, stale ORM and separate-map effects, close and rebake recovery")
