# SPDX-License-Identifier: GPL-2.0-or-later
"""Compare full frames, irregular blocks, analytic pixels and optional frozen maps."""
from pathlib import Path
import sys

import bpy
import numpy as np


def evaluate(role, block=0, tile=1001):
    output = "Scratch Evaluation"
    assert bpy.ops.paint.native_evaluate(channel=role, output=output, block=block, tile=tile) == {'FINISHED'}
    image = bpy.data.images[output]
    result = np.array(image.pixels[:], dtype=np.float32).reshape((*image.size, 4))
    bpy.data.images.remove(image)
    assert np.isfinite(result).all()
    return result


def compare(role, expected):
    full = evaluate(role)
    for block in (1, 7, 16):
        np.testing.assert_array_equal(evaluate(role, block), full)
    if expected.shape[-1] == 2:
        full = full[..., (0, 3)]
    np.testing.assert_allclose(full, np.broadcast_to(expected, full.shape), atol=1e-5, rtol=0)


def analytic():
    mat = bpy.context.object.active_material
    mat.node_tree.nodes.clear()
    stack = mat.native_paint
    stack.initialize(resolution=32)
    layer = stack.add('LAYER')
    layer.paint_rgb = True
    for role, value in (('color', (3, .125, 0, .5)), ('height', (-2, -2, -2, 1))):
        channel = stack.add('CHANNEL', role=role, parent_uid=layer.uid)
        image = bpy.data.images.new(role, 32, 32, alpha=True, float_buffer=True)
        image.pixels[:] = value * 1024
        stack.add('TARGET', image=image, parent_uid=channel.uid)
        compare(role, np.array(value))
    layer.opacity = .5
    compare('color', np.array((1.5, .0625, 0, .25)))
    compare('height', np.array((-1, -1, -1, .5)))
    from bl_operators.paint_export import tangent_normal
    image.pixels.foreach_set(np.random.default_rng(42).random(32 * 32 * 4, dtype=np.float32))
    height = evaluate("height")
    for role, convention in (("normal", "OPENGL"), ("normal_dx", "DIRECTX")):
        normal = tangent_normal(height, convention, 4)
        compare(role, np.concatenate([normal, np.ones_like(height[..., :1])], axis=-1))
    layer.hidden = True
    compare('color', np.zeros(4))
    layer.hidden = False
    for role, tile in (('unknown', 1001), ('color', 1002)):
        try:
            evaluate(role, tile=tile)
        except RuntimeError:
            assert "Scratch Evaluation" not in bpy.data.images
        else:
            raise AssertionError(role)
    print("PASS native tiled HDR, signed, hidden, opacity and missing inputs")


def frozen(folder):
    sys.path.insert(0, str(Path(__file__).resolve().parents[4] / 'tools/painting'))
    import native_import
    bpy.ops.wm.open_mainfile(filepath=str(folder / 'mixed.blend'), load_ui=False)
    obj = bpy.context.object
    obj.active_material = native_import.convert_copy(obj.active_material)
    obj.active_material.node_tree.nodes.clear()
    with np.load(folder / 'maps.npz') as maps:
        for role, expected in maps.items():
            compare(role, expected)
            print("PASS frozen", role)


if __name__ == '__main__':
    analytic()
    if '--' in sys.argv:
        frozen(Path(sys.argv[-1]).resolve())
