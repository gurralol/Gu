# SPDX-License-Identifier: GPL-2.0-or-later
"""Compare shader inspection, evaluated textures and linear EXR delivery."""
import tempfile

import bpy
import numpy as np
from bl_operators import material_output, paint_export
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
