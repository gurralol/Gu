# SPDX-License-Identifier: GPL-2.0-or-later
"""Native shader-free channel signals compared to independent Cycles emission bakes."""
from pathlib import Path
import sys
from types import SimpleNamespace

import bpy
import numpy as np
from bl_operators import surface_patterns

sys.path.insert(0, str(Path(__file__).parent))
from native_eval import evaluate

KINDS = ('NOISE', 'FBM', 'RIDGED', 'GRAIN', 'WRINKLE', 'WHITE', 'VORONOI', 'CELLS',
         'VEINS', 'CRACKS', 'WOOD', 'ROCK', 'BARK', 'PORES', 'FUR', 'STRANDS', 'CLUMPS',
         'FISH', 'REPTILE', 'HEX', 'IRREGULAR')


def check(kind):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_plane_add()
    obj = bpy.context.object
    mat = bpy.data.materials.new(kind)
    obj.data.materials.append(mat)
    mat.node_tree.nodes.clear()
    stack = mat.native_paint
    stack.initialize(resolution=32)
    layer = stack.add('LAYER')
    layer.fill = True
    channel = stack.add('CHANNEL', role='color', parent_uid=layer.uid)
    channel.value = (1, 1, 1, 1)
    source = stack.add('EFFECT', role='SURFACE.' + kind, parent_uid=layer.uid)
    source.value = (.293, 13, .32, 0)
    ref = stack.add('REFERENCE', role='color', parent_uid=layer.uid, source_uid=source.uid)
    ref.value = (0, 0, 0, 1)
    actual = evaluate('color')[..., 0]
    np.testing.assert_array_equal(evaluate('color', 7)[..., 0], actual)
    params = SimpleNamespace(kind=kind, mapping='UV', uv_map='', size=source.value[0],
                             seed=13, angle=source.value[2], image=None)
    group = surface_patterns.pattern_group(layer, params)
    # zbuf.cc bakes at (.501, .502). Explicitly sample texel centers in
    # the independent shader to remove the bake rasterizer's subpixel bias.
    uv = next(node for node in group.nodes if node.type == 'UVMAP').outputs[0]
    target = uv.links[0].to_socket
    lower = surface_patterns.operation(group, 'VectorMath', 'SNAP', uv, (1/32, 1/32, 1))
    center = surface_patterns.operation(group, 'VectorMath', 'ADD', lower, (1/64, 1/64, 0))
    group.links.new(center, target)
    image = bpy.data.images.new("Reference", 32, 32, alpha=True, float_buffer=True, is_data=True)
    surface_patterns.bake_signals(bpy.context, obj, layer, group, image)
    expected = np.array(image.pixels[::4]).reshape(32, 32)
    delta = np.abs(expected - actual)
    print("CYCLES", kind, delta.max(), delta.mean(), flush=True)
    assert np.ptp(actual) > .05
    source.value[1] = 67
    assert np.any(evaluate('color')[..., 0] != actual)
    return delta.max()


errors = {kind: check(kind) for kind in KINDS}
assert max(errors.values()) < 1e-5, errors
print("PASS live channel patterns, Cycles reference, editable seeds and block parity")


def mapped():
    stack = bpy.context.object.active_material.native_paint
    kind = next(item for item in stack.entries if item.role == 'SURFACE.IRREGULAR')
    kind.value = (.293, 13, .32, 0)
    original = evaluate('color')
    kind.value[3] = 3
    try:
        evaluate('color')
    except RuntimeError as err:
        assert 'binding' in str(err)
    else:
        raise AssertionError("Missing surface binding accepted")

    def bind(role, values):
        image = bpy.data.images.new(role, 32, 32, alpha=True, float_buffer=True, is_data=True)
        image.alpha_mode = 'CHANNEL_PACKED'
        image.pixels.foreach_set(values.ravel())
        stack.add('TARGET', role=role, parent_uid=kind.uid, image=image)
        return image

    y, x = np.indices((32, 32), dtype=np.float32)
    coords = np.stack(((x+.5)/32, (y+.5)/32, np.zeros_like(y), np.ones_like(y)), axis=-1)
    positions = bind('SURFACE_COORDS', coords)
    vectors = np.ones_like(coords)
    vectors[..., :3] = (0, 0, 1)
    normals = bind('SURFACE_NORMALS', vectors)
    np.testing.assert_array_equal(evaluate('color'), original)
    for mode in (1, 2):
        kind.value[3] = mode
        np.testing.assert_array_equal(evaluate('color'), original)
    kind.value[3] = 3
    frames = []
    for axis in np.eye(3):
        vectors[..., :3] = axis
        normals.pixels.foreach_set(vectors.ravel())
        normals.update()
        frames.append(evaluate('color'))
    vectors[..., :3] = (2, -3, 1)
    normals.pixels.foreach_set(vectors.ravel())
    normals.update()
    mixed = evaluate('color')
    np.testing.assert_allclose(mixed, (4*frames[0] + 9*frames[1] + frames[2])/14, atol=1e-6)
    vectors[..., :3] = (1, 0, 0)
    bind('SURFACE_FLOW', vectors)
    aligned = evaluate('color')
    assert np.any(aligned != mixed)
    vectors[..., :3] = (.45, 0, 0)
    bind('SURFACE_CONTROLS', vectors)
    assert np.any(evaluate('color') != aligned)
    coords[:16, :, 3] = 0
    positions.pixels.foreach_set(coords.ravel())
    positions.update()
    assert not np.any(evaluate('color')[:16, :, :3])
    print("PASS bound UV, object, signed triplanar blend, flow, scale and coverage")


mapped()
