# SPDX-License-Identifier: GPL-2.0-or-later
"""Compare native pores to the viewport shader backend and Cycles at constant tile centers."""
from pathlib import Path
import sys
import tempfile

import bpy
import numpy as np

# Frozen independent shader reference for the sculpt brush.
def connect(tree, socket, value):
    if isinstance(value, bpy.types.NodeSocket):
        tree.links.new(value, socket)
    else:
        socket.default_value = value


def operation(tree, kind, op, *args, output=0):
    node = tree.nodes.new("ShaderNode" + kind)
    node.operation = op
    for socket, value in zip(node.inputs, args):
        connect(tree, socket, value)
    return node.outputs[output]


def pore_nodes(tree, position, size, seed):
    """Match bke::surface_pattern::pores, including the 4D cell hash."""
    def vector(op, *args, output=0):
        return operation(tree, 'VectorMath', op, *args, output=output)

    def scalar(op, *args):
        return operation(tree, 'Math', op, *args)

    q = vector('DIVIDE', position, size if isinstance(size, bpy.types.NodeSocket) else (size,) * 3)
    rotated = tree.nodes.new('ShaderNodeCombineXYZ')
    for axis, row in enumerate(((2, -2, 1), (2, 1, -2), (1, 2, 2))):
        connect(tree, rotated.inputs[axis], vector('DOT_PRODUCT', q, row, output=1))
    p = vector('ADD', vector('DIVIDE', rotated.outputs[0], (3,) * 3), (.5,) * 3)
    cell = vector('FLOOR', p)
    noise = tree.nodes.new('ShaderNodeTexWhiteNoise')
    noise.noise_dimensions = '4D'
    connect(tree, noise.inputs['Vector'], cell)
    connect(tree, noise.inputs['W'], seed)
    center = vector('ADD', vector('MULTIPLY', noise.outputs['Color'], (.5,) * 3), (.25,) * 3)
    d = vector('SUBTRACT', vector('SUBTRACT', p, cell), center)
    radius = vector('DOT_PRODUCT', d, d, output=1)
    f = scalar('MAXIMUM', 0, scalar('SUBTRACT', 1, scalar('MULTIPLY', 16, radius)))
    return scalar('MULTIPLY', f, f)


bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
bpy.ops.mesh.primitive_plane_add(size=3, calc_uvs=False)
mat = bpy.data.materials.new("Pores")
bpy.context.object.data.materials.append(mat)
tree = mat.node_tree
coord = tree.nodes.new("ShaderNodeTexCoord").outputs['Object']
# Keep the sampled position constant across each 8x8 tile to avoid filter differences.
scaled = operation(tree, 'VectorMath', 'MULTIPLY', coord, (16, 16, 16))
cell = operation(tree, 'VectorMath', 'FLOOR', scaled)
point = operation(tree, 'VectorMath', 'ADD', cell, (.35, .1, .0))
tex = bpy.data.textures.new("Pores", 'CLOUDS')
tex.noise_scale = 1.21
tex['gu_pores_seed_v1'] = 7
signal = pore_nodes(tree, point, tex.noise_scale, 7)
emit = tree.nodes.new("ShaderNodeEmission")
connect(tree, emit.inputs[0], signal)
connect(tree, tree.nodes['Material Output'].inputs[0], emit.outputs[0])
bpy.ops.object.camera_add(location=(0, 0, 3))
scene.camera = bpy.context.object
scene.camera.data.type = 'ORTHO'
scene.camera.data.ortho_scale = 2
scene.render.resolution_x = scene.render.resolution_y = 256
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = 'OPEN_EXR'
scene.render.image_settings.color_depth = '32'
scene.cycles.samples = 1
scene.cycles.use_denoising = False
scene.eevee.taa_render_samples = 1
axis = range(-16, 16)
expected = np.array([[tex.evaluate((x+.35, y+.1, 0))[3] for x in axis] for y in axis])
assert 10 < np.count_nonzero(expected) < 150
for engine in ('CYCLES', 'BLENDER_EEVEE'):
    scene.render.engine = engine
    with tempfile.TemporaryDirectory() as folder:
        scene.render.filepath = str(Path(folder) / "pores.exr")
        bpy.ops.render.render(write_still=True)
        image = bpy.data.images.load(scene.render.filepath)
        result = np.array(image.pixels[:]).reshape(256, 256, 4)[4::8, 4::8, 0]
        print(engine, 'peak error', np.max(np.abs(result - expected)), flush=True)
        np.testing.assert_allclose(result, expected, atol=.002, rtol=0)
