# SPDX-License-Identifier: GPL-2.0-or-later
"""Compare native pores to the viewport shader backend and Cycles at constant tile centers."""
from pathlib import Path
import sys
import tempfile

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'scripts/startup/bl_operators'))
import surface_patterns as sp

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
bpy.ops.mesh.primitive_plane_add(size=3, calc_uvs=False)
mat = bpy.data.materials.new("Pores")
bpy.context.object.data.materials.append(mat)
tree = mat.node_tree
coord = tree.nodes.new("ShaderNodeTexCoord").outputs['Object']
# Keep the sampled position constant across each 8x8 tile to avoid filter differences.
scaled = sp.operation(tree, 'VectorMath', 'MULTIPLY', coord, (16, 16, 16))
cell = sp.operation(tree, 'VectorMath', 'FLOOR', scaled)
point = sp.operation(tree, 'VectorMath', 'ADD', cell, (.35, .1, .0))
tex = bpy.data.textures.new("Pores", 'CLOUDS')
tex.noise_scale = 1.21
tex['gu_pores_seed_v1'] = 7
signal = sp.pore_nodes(tree, point, tex.noise_scale, 7)
emit = tree.nodes.new("ShaderNodeEmission")
sp.connect(tree, emit.inputs[0], signal)
sp.connect(tree, tree.nodes['Material Output'].inputs[0], emit.outputs[0])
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
