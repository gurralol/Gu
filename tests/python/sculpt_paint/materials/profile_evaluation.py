# SPDX-License-Identifier: GPL-2.0-or-later
"""Headless material evaluation probe. See docs/plans/materials/EVALUATION.md for usage."""
import ctypes
import os
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
import time

import bpy
import numpy as np
from bl_operators.paint_stack import composite, coverage_alpha


def measure(label, operation):
    operation()
    samples = []
    for _ in range(5):
        start = time.perf_counter()
        operation()
        samples.append((time.perf_counter() - start) * 1000)
    print(f"PROFILE {label}: {statistics.median(samples):.3f} ms", flush=True)


def native_mix(directory):
    # Compile into the private temporary directory. Never load a pre-existing plugin.
    target = directory / "profile_tiles.so"
    source = Path(__file__).with_name("profile_tiles.cc")
    subprocess.run([os.environ.get("CXX", "c++"), "-std=c++17", "-O3", "-fPIC",
                    "-shared", str(source), "-o", str(target)], check=True)
    mix = ctypes.CDLL(str(target)).profile_mix
    floats = np.ctypeslib.ndpointer(dtype=np.float32, flags="C_CONTIGUOUS")
    mix.argtypes = [ctypes.c_int, ctypes.c_int, floats, floats, floats, floats]
    mix.restype = None
    return mix


def test_material(side):
    stack = bpy.context.object.active_material.paint_stack
    stack.resolution = side
    assert bpy.ops.material.paint_stack_setup() == {'FINISHED'}
    stack.active.fill = True
    stack.active.color = (.13, .36, .51)
    assert bpy.ops.material.paint_layer_add() == {'FINISHED'}
    stack.active.color = (.85, .21, .03)
    rgba = np.zeros((side, side, 4), dtype=np.float32)
    y, x = np.ogrid[:side, :side]
    rgba[:, :, 3] = .5 + .5 * np.sin(x * .04) * np.cos(y * .02)
    image = stack.active.coverage
    image.pixels.foreach_set(rgba.ravel())
    image.update()
    return stack


def setup_compositor(scene, side, image, base, coat):
    scene.render.engine = 'CYCLES'
    scene.render.resolution_x = scene.render.resolution_y = side
    scene.render.resolution_percentage = 100
    scene.render.compositor_device = 'CPU'
    scene.render.use_compositor_frames_cache = False
    scene.render.image_settings.file_format = 'OPEN_EXR'
    scene.render.image_settings.color_depth = '32'
    scene.render.image_settings.color_mode = 'RGBA'
    tree = bpy.data.node_groups.new("Coat", 'CompositorNodeTree')
    scene.compositor_effects.new("Material").node_group = tree
    tree.interface.new_socket(name="Image", in_out='OUTPUT', socket_type='NodeSocketColor')
    output = tree.nodes.new("NodeGroupOutput")
    mask = tree.nodes.new("CompositorNodeImage")
    mask.image = image
    mix = tree.nodes.new("ShaderNodeMix")
    mix.data_type = 'RGBA'
    inputs = {socket.name: socket for socket in mix.inputs if socket.enabled}
    inputs['A'].default_value = (*base, 1)
    inputs['B'].default_value = (*coat, 1)
    tree.links.new(mask.outputs['Alpha'], inputs['Factor'])
    tree.links.new(next(socket for socket in mix.outputs if socket.enabled), output.inputs[0])


def verify(label, rgba, rgb, alpha):
    for actual, expected in ((rgba[:, :, :3], rgb), (rgba[:, :, 3:], alpha)):
        assert np.isfinite(actual).all()
        np.testing.assert_allclose(actual, expected, rtol=0, atol=1e-5)
    print(f"PROFILE {label} max RGB error: {np.max(np.abs(rgba[:, :, :3] - rgb)):.3g}")


def profile(side, directory):
    if not 32 <= side <= 4096:
        raise ValueError("Choose a side between 32 and 4096")
    print("PROFILE", bpy.app.build_hash.decode(), side, "x", side, "threads", bpy.context.scene.render.threads)
    mix = native_mix(directory)
    stack = test_material(side)
    image = stack.active.coverage
    base, coat = (np.array(layer.color[:], dtype=np.float32) for layer in stack.layers)

    def read():
        return coverage_alpha(image, side)

    rgb, alpha = composite(stack, 'color')
    measure("v1 one-shot incl. coverage", lambda: composite(stack, 'color'))
    measure("read and extract coverage", read)
    coverage = read()
    rgba = np.empty((side, side, 4), dtype=np.float32)
    for tile in (128, 256, side):
        rgba.fill(np.nan)
        measure(f"native {tile}", lambda: mix(side, tile, base, coat, coverage, rgba))
        verify(f"native {tile}", rgba, rgb, alpha)
    measure("native 256 incl. coverage", lambda: mix(side, 256, base, coat, read(), rgba))

    scene = bpy.context.scene
    setup_compositor(scene, side, image, base, coat)
    scene.render.filepath = str(directory / "coat.exr")
    measure("compositor render without disk write", bpy.ops.render.render)
    assert bpy.ops.render.render(write_still=True) == {'FINISHED'}
    output = bpy.data.images.load(scene.render.filepath)
    output.pixels.foreach_get(rgba.ravel())
    verify("compositor", rgba, rgb, alpha)
    measure("float RGBA output read", lambda: output.pixels.foreach_get(rgba.ravel()))
    bpy.data.images.remove(output)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        profile(int(sys.argv[sys.argv.index("--") + 1]) if "--" in sys.argv else 2048, Path(temp))
