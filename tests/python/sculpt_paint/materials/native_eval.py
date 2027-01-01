# SPDX-License-Identifier: GPL-2.0-or-later
"""Compare full frames, irregular blocks, analytic pixels and optional frozen maps."""
from pathlib import Path
import sys

import bpy
import numpy as np


def tangent_normal(height, convention, strength):
    """UV height derivatives in Blender bottom-up image order. Encode unit vectors."""
    import numpy as np
    dy, dx = np.gradient(height[:, :, 0])
    normal = np.stack((-dx*strength, dy*strength if convention == 'DIRECTX' else -dy*strength,
                       np.ones_like(dx)), axis=2)
    normal /= np.linalg.norm(normal, axis=2, keepdims=True)
    return normal*.5 + .5


def normalize(vectors):
    norm = np.linalg.norm(vectors, axis=-1, keepdims=True)
    if np.any(norm < 1e-8):
        raise ValueError("Tangent normals need a nonzero direction")
    return vectors / norm


def combine_normal(authored, height, convention, strength):
    """Apply reoriented height detail to normalized OpenGL tangent vectors, then encode once."""
    detail = tangent_normal(height, 'OPENGL', strength)*2 - 1
    # Shortest rotation from +Z to the painted normal. Use a half-turn at the pole.
    axis = normalize(authored)
    t = axis.copy()
    t[..., 2] += 1
    u = detail.copy()
    u[..., :2] *= -1
    combined = t * (np.sum(t*u, axis=-1, keepdims=True) / np.maximum(t[..., 2:], 1e-7)) - u
    pole = t[..., 2] < 1e-7
    if np.any(pole):
        combined[pole] = detail[pole] * (1., -1., -1.)
    combined = normalize(combined)
    if convention == 'DIRECTX':
        combined[..., 1] *= -1
    return combined*.5+.5


def read_texture(image, size, tile):
    """Independent pixel-center bilinear reference for the non-tiled test image."""
    assert tile == 1001
    width, height = image.size
    data = np.array(image.pixels[:], dtype=np.float32).reshape(height, width, 4)
    values = np.empty((size, size, 4), dtype=np.float32)
    for y in range(size):
        for x in range(size):
            u = np.clip((x + .5) * width / size - .5, 0, width - 1)
            v = np.clip((y + .5) * height / size - .5, 0, height - 1)
            left, top = int(u), int(v)
            right, bottom = min(left + 1, width - 1), min(top + 1, height - 1)
            u, v = u - left, v - top
            values[y, x] = ((1-v) * ((1-u)*data[top, left] + u*data[top, right]) +
                            v * ((1-u)*data[bottom, left] + u*data[bottom, right]))
    return values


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


def srgb():
    mat = bpy.data.materials.new('Encoding')
    bpy.context.object.active_material = mat
    mat.node_tree.nodes.clear()
    stack = mat.native_paint
    stack.initialize(resolution=32)
    assert bpy.ops.paint.native_layer(action='PAINT') == {'FINISHED'}
    image = stack.entries[stack.active_uid].image
    codes = np.arange(256, dtype=np.float32) / 255
    rgba = np.stack((codes, codes[::-1], np.roll(codes, 32), np.ones_like(codes)), axis=-1)
    rgba = np.tile(rgba, (4, 1)).reshape(32, 32, 4)
    rgba[8:, :, 3] = np.tile(codes, 3).reshape(24, 32)
    image.pixels.foreach_set(rgba.ravel())
    image.update()
    rgb = rgba[..., :3].astype(np.float64)
    linear = np.where(rgb <= .04045, rgb / 12.92, ((rgb + .055) / 1.055) ** 2.4)
    alpha = rgba[..., 3:]
    compare('color', np.concatenate((linear * alpha, alpha), axis=-1))
    print("PASS all sRGB codes and varying coverage")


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


def local_patterns():
    bpy.ops.wm.read_factory_settings()
    mat = bpy.context.object.active_material
    mat.node_tree.nodes.clear()
    stack = mat.native_paint
    stack.initialize(resolution=32)
    layer = stack.add('LAYER')
    layer.opacity = .8
    for role in ('color', 'roughness'):
        channel = stack.add('CHANNEL', role=role, parent_uid=layer.uid)
        channel.value = (1, 0, 0, 1)
    source = stack.add('EFFECT', role='BAKED_PATTERN', parent_uid=layer.uid)
    for name, alpha in [('SIGNAL', .25), ('LOCAL_MASK', .5)]:
        image = bpy.data.images.new(name, 32, 32, alpha=True, float_buffer=True)
        image.pixels[:] = (1, 1, 1, alpha) * 1024
        stack.add('TARGET', role=name, image=image, parent_uid=source.uid)
    for role in ('color', 'roughness'):
        ref = stack.add('REFERENCE', role='local.' + role, parent_uid=layer.uid, source_uid=source.uid)
        ref.invert = role == 'color'
        ref.opacity = .5
    compare('color', np.array((.15, 0, 0, .15)))
    compare('roughness', np.array((.05, .05)))
    top = stack.add('LAYER')
    top.fill = top.clip = True
    stack.add('CHANNEL', role='color', parent_uid=top.uid).value = (0, 1, 0, 1)
    compare('color', np.array((.135, .1, 0, .235)))
    next(e for e in stack.entries if e.role == 'local.color').opacity = 0
    compare('color', np.array((0, .1, 0, .1)))
    print("PASS local coverage, inversion, intensity and clipping independent of the channel response")


def reoriented_normals():
    bpy.ops.wm.read_factory_settings()
    stack = bpy.context.object.active_material.native_paint
    stack.initialize(resolution=32)
    layer = stack.add('LAYER')
    channel = stack.add('CHANNEL', role='height', parent_uid=layer.uid)
    height = bpy.data.images.new("Height", 32, 32, alpha=True, float_buffer=True)
    height.pixels.foreach_set(np.random.default_rng(815).random(32 * 32 * 4, dtype='f'))
    stack.add('TARGET', image=height, parent_uid=channel.uid)
    field = evaluate("height")
    axis = np.zeros_like(field[..., :3])
    axis[..., 2] = 1
    for direction, amount in (((.6, 0, .8), .4), ((0, -.8, .6), .65), ((0, 0, -1), 1)):
        layer = stack.add('LAYER')
        layer.fill = True
        channel = stack.add('CHANNEL', role='tangent_normal', parent_uid=layer.uid)
        channel.value = (*(np.asarray(direction)*.5+.5), 1)
        channel.opacity = amount
        axis = normalize(axis*(1-amount) + np.asarray(direction, dtype='f')*amount)
        for role, convention in (("normal", "OPENGL"), ("normal_dx", "DIRECTX")):
            normal = combine_normal(axis, field, convention, 4)
            compare(role, np.concatenate([normal, np.ones_like(field[..., :1])], axis=-1))
    print("PASS reoriented authored normals, partial opacity, opposite pole, OpenGL and DirectX")


def optional_canvases():
    bpy.ops.wm.read_factory_settings()
    stack = bpy.context.object.active_material.native_paint
    stack.initialize(resolution=32)
    lower = stack.add('LAYER')
    lower.fill = True
    lower.opacity = .25
    stack.add('CHANNEL', role='color', parent_uid=lower.uid)
    layer = stack.add('LAYER')
    layer.clip = True
    layer.opacity = .8
    color = stack.add('CHANNEL', role='color', parent_uid=layer.uid)
    blank = bpy.data.images.new("Transparent pigment", 32, 32, alpha=True)
    stack.add('TARGET', image=blank, parent_uid=color.uid)
    mask = bpy.data.images.new("Mask", 32, 32, alpha=True, float_buffer=True)
    mask.pixels[:] = (0, 0, 0, .3)*1024
    stack.add('MASK', image=mask, parent_uid=layer.uid).invert = True
    weight = .8 * .25 * .7 * .6 * (128/255)
    for role, scale in (('ior', 3), ('emission', 4), ('tangent_normal', 1)):
        channel = stack.add('CHANNEL', role=role, parent_uid=layer.uid)
        channel.opacity = .6
        channel.value[3] = scale
        binding = stack.add('EFFECT', role='OUTPUT.' + role, parent_uid=layer.uid)
        field = bpy.data.images.new(role, 32, 32, alpha=True)
        field.pixels[:] = (1, .5, 0., .5)*1024
        stack.add('TARGET', image=field, parent_uid=channel.uid)
        if role == 'ior':
            binding.value = (1.5, 1.5, 1.5, 1)
            compare(role, np.array((1.5 + weight*1.5, 1)))
        elif role == 'emission':
            compare(role, np.array((4*weight, 4*weight*((128/255+.055)/1.055)**2.4, 0, 1)))
        else:
            binding.value = (.5, .5, 1, 1)
            axis = np.array([weight, weight/255, 1-2*weight])
            compare(role, np.array((*(axis/np.linalg.norm(axis)*.5+.5), 1)))
    layer.hidden = True
    compare('emission', np.array((0, 0, 0, 1)))
    print("PASS independent output canvas alpha, missing lower channel, mask, scale, normal and clip")


def optional_outputs():
    bpy.ops.wm.read_factory_settings()
    stack = bpy.context.object.active_material.native_paint
    stack.initialize(resolution=32)
    layer = stack.add('LAYER')
    layer.fill = True
    layer.opacity = .8
    stack.add('CHANNEL', role='color', parent_uid=layer.uid)
    mask = bpy.data.images.new("Local mask", 32, 32, alpha=True, float_buffer=True)
    mask.pixels[:] = (0, 0, 0, .5) * 1024
    stack.add('MASK', image=mask, parent_uid=layer.uid)

    def bind(role, default):
        channel = stack.add('CHANNEL', role=role, parent_uid=layer.uid)
        channel.opacity = .5
        binding = stack.add('EFFECT', role='OUTPUT.' + role, parent_uid=layer.uid)
        binding.value = (*default, 1)
        return channel, binding

    opacity, _ = bind('opacity', (1, 1, 1))
    opacity.value = (.25, 0, 0, 1)
    compare('opacity', np.array((.85, 1)))
    _, emission = bind('emission', (0, 0, 0))
    image = bpy.data.images.new("Emission", 7, 5, alpha=True, float_buffer=True)
    image.alpha_mode = 'CHANNEL_PACKED'
    image.pixels.foreach_set(np.random.default_rng(815).random(7*5*4, dtype='f'))
    target = stack.add('TARGET', role='OUTPUT_IMAGE', image=image, parent_uid=emission.uid)
    target.value = (3, 0, 0, 0)
    expected = read_texture(image, 32, 1001)
    expected[..., :3] *= .6
    expected[..., 3] = 1
    compare('emission', expected)
    _, normal = bind('tangent_normal', (.5, .5, 1))
    image = bpy.data.images.new("Normal", 8, 8, alpha=True, float_buffer=True)
    image.alpha_mode = 'CHANNEL_PACKED'
    image.pixels[:] = (.5, .8, .9, .1) * 64
    target = stack.add('TARGET', role='OUTPUT_IMAGE', image=image, parent_uid=normal.uid)
    target.invert = True
    n = np.array((0, -.12, .96))
    compare('tangent_normal', np.array((*(n / np.linalg.norm(n)*.5+.5), 1)))
    layer.hidden = True
    compare('opacity', np.ones(4))
    compare('emission', np.array((0, 0, 0, 1)))
    print("PASS optional output defaults, independent texture size and alpha, energy and normal convention")


def raster_planes():
    bpy.ops.wm.read_factory_settings()
    mat = bpy.context.object.active_material
    mat.node_tree.nodes.clear()
    stack = mat.native_paint
    stack.initialize(resolution=32)
    layer = stack.add('LAYER')
    raster = stack.add('EFFECT', role='RASTER', parent_uid=layer.uid)
    for role, value in [('color', (1, .2, .4, .25)), ('signal', (0, 0, 0, .8)),
                        ('height', (-.25, 0, 0, .4)), ('mask', (0, 0, 0, .5))]:
        image = bpy.data.images.new(role, 32, 32, alpha=True, float_buffer=True)
        image.alpha_mode = 'CHANNEL_PACKED'
        image.pixels[:] = value * 1024
        if role in {'height', 'color'}:
            channel = stack.add('CHANNEL', role=role, parent_uid=layer.uid)
            if role == 'color':
                base = channel
        stack.add('TARGET', role=role, image=image, parent_uid=base.uid if role == 'mask' else raster.uid)
    compare('color', np.array((.125, .025, .05, .125)))
    compare('height', np.array((-.05, .2)))
    top = stack.add('LAYER')
    top.fill = top.clip = True
    stack.add('CHANNEL', role='color', parent_uid=top.uid).value = (0, 1, 0, 1)
    compare('color', np.array((.075, .415, .03, .475)))
    layer.fill = True
    compare('color', np.array((.05, .81, .02, .85)))
    print("PASS independent raster channels, signed data, shared clipping signal and fill")


if __name__ == '__main__':
    analytic()
    srgb()
    local_patterns()
    raster_planes()
    reoriented_normals()
    optional_outputs()
    optional_canvases()
    if '--' in sys.argv:
        frozen(Path(sys.argv[-1]).resolve())
