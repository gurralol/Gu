# SPDX-License-Identifier: GPL-2.0-or-later
"""Material Designer CPU checks. Append -- DIR to retain per-family timings and thumbnails."""
from dataclasses import replace
from pathlib import Path
import json
import sys
import time
import tracemalloc

import numpy as np
from bl_operators.material_nodes import Context, OPERATIONS
from bl_operators import material_filters_nodes as nodes


def run(key, ctx, data, **values):
    op = OPERATIONS[key]
    defaults = {k: v.default for k, v in op.params.items()}
    assert set(values) <= defaults.keys()
    result = op.fn(ctx, data, defaults | values)
    assert result.keys() == op.outputs.keys(), key
    for field in result.values():
        for array in (field.values() if isinstance(field, dict) else (field,)):
            assert array.shape[:2] == (ctx.height, ctx.width)
            assert array.dtype in (np.float32, np.uint32) and np.isfinite(array).all(), key
    return result


def compare_tiles(key, ctx, data, **values):
    tile = nodes.TILE
    try:
        nodes.TILE = max(ctx.width, ctx.height)
        full = run(key, ctx, data, **values)
        nodes.TILE = tile
        tiled = run(key, ctx, data, **values)
        for channel in full:
            np.testing.assert_allclose(full[channel], tiled[channel], atol=2e-6, rtol=0, err_msg=key)
    finally:
        nodes.TILE = tile
    return tiled


def low_memory(fn):
    try:
        fn()
    except ValueError as ex:
        assert 'budget' in str(ex)
    else:
        raise AssertionError("Expected an actionable budget error")


def test_filters():
    ctx = Context(137, 131)
    uv = ctx.uv()
    src = np.sin(uv[..., :1]*15.) * np.cos(uv[..., 1:]*31.)
    for wrap in (True, False):
        ctx = replace(ctx, wrap=wrap)
        for name in ('GAUSSIAN_BLUR', 'DIRECTIONAL_BLUR', 'SLOPE_BLUR', 'SHARPEN', 'HIGH_PASS'):
            data = {'Value': src}
            args = {'Radius': 32}
            if name == 'DIRECTIONAL_BLUR':
                args['Angle'] = 27.
            if name == 'SLOPE_BLUR':
                data['Slope'] = uv[..., 1:]
            blurred = compare_tiles(name, ctx, data, **args)['Value']
            if name == 'GAUSSIAN_BLUR':
                kernel = np.exp(-.5 * (np.arange(-32, 33) * 3 / 32)**2)
                kernel /= kernel.sum()
                padded = np.pad(src[..., 0], 32, mode='wrap' if wrap else 'edge')
                for i, j in ((0, 0), (127, 128), (128, 127), (130, 136)):
                    expected = kernel @ padded[i:i+65, j:j+65] @ kernel
                    np.testing.assert_allclose(blurred[i, j, 0], expected, atol=1e-6)
        for key, name in (('EDGE_DETECT', 'Value'), ('RELIEF', 'Height')):
            compare_tiles(key, ctx, {name: src})
    rgba = np.concatenate((uv, src, 2+src), axis=2)
    result = run('SHARPEN_COLOR', ctx, {'Color': rgba})['Color']
    np.testing.assert_array_equal(result[..., 3], rgba[..., 3])
    assert np.min(result) < 0
    limited = replace(ctx, budget=480000)
    out = run('GAUSSIAN_BLUR', limited, {'Value': src})
    np.testing.assert_allclose(out['Value'], run('GAUSSIAN_BLUR', ctx, {'Value': src})['Value'], atol=1e-6)
    low_memory(lambda: run('GAUSSIAN_BLUR', replace(ctx, budget=4), {'Value': src}))
    print("PASS 9.7 neighborhood filters, maximum-radius halos and reduced tile fallback")


def test_distortion():
    ctx = Context(169, 133)
    uv = ctx.uv()
    src = uv[..., :1]
    vec = np.ones((*src.shape[:2], 3), np.float32)
    for key, fields in (
            ('WARP', {'Height': src}), ('SWIRL', {}), ('VECTOR_WARP', {'Offset': vec}),
            ('DIRECTIONAL_WARP', {'Amount': uv[..., 1:]}), ('DISPLACE', {'Offset': vec})):
        data = {'Value': src, **fields}
        max_strength = OPERATIONS[key].params['Strength'].maximum
        compare_tiles(key, ctx, data, Strength=max_strength)
        identity = run(key, ctx, data, Strength=0.)['Value']
        np.testing.assert_allclose(identity, src, atol=1e-6)
    offset = run('VECTOR_WARP', ctx, {'Value': src, 'Offset': vec}, Strength=2.)['Value']
    np.testing.assert_array_equal(offset, np.roll(src, -2, axis=1))
    displaced = run('DISPLACE', ctx, {'Value': src, 'Offset': vec})['Value']
    np.testing.assert_array_equal(displaced, src)
    vec *= 1e34
    clamp = run('VECTOR_WARP', replace(ctx, wrap=False), {'Value': src, 'Offset': vec}, Strength=-16384.)['Value']
    np.testing.assert_array_equal(clamp, src[0, 0, 0])
    compare_tiles('VECTOR_WARP', ctx, {'Value': src, 'Offset': vec}, Strength=16384.)
    print("PASS 9.8 local windows, full source fallback, huge signed offsets and clamp")


def test_morphology():
    ctx = Context(137, 131)
    mask = np.zeros((ctx.height, ctx.width, 1), np.float32)

    def morph(key, **params):
        return next(iter(run(key, ctx, {'Mask': mask}, **params).values()))

    for white in (0., 1.):
        mask.fill(white)
        for key in ('ERODE', 'DILATE', 'BEVEL'):
            np.testing.assert_array_equal(morph(key), mask)
        np.testing.assert_array_equal(morph('OUTLINE'), 0.)
    mask[127, 128] = 0
    assert morph('OUTLINE', Width=1).sum() == 5
    assert morph('DILATE', Width=1).min() == 1
    assert morph('ERODE', Width=1)[127, 129] == 0
    mask[:] = 1-mask
    assert morph('DILATE', Width=5).sum() == 81
    assert morph('ERODE', Width=1).max() == 0
    assert 0 < morph('BEVEL', Width=4).max() < 1
    distance = morph('DISTANCE')
    np.testing.assert_allclose(morph('DISTANCE', Units='METERS'), distance / ctx.width, atol=1e-6)
    np.testing.assert_allclose(distance[130, 132], -5)
    limited = replace(ctx, budget=16*ctx.width*ctx.height+32*(64*ctx.width+256))
    np.testing.assert_equal(run('DISTANCE', limited, {'Mask': mask})['Distance'], distance)
    low_memory(lambda: run('BEVEL', replace(ctx, budget=8), {'Mask': mask}))
    for shape in ((7, 9), (1, 13), (11, 1)):
        binary = np.random.default_rng(42).random(shape) < .3
        coords = np.array(list(np.ndindex(shape)))
        for wrap in (True, False):
            delta = np.abs(coords[:, None]-np.argwhere(binary))
            if wrap:
                delta = np.minimum(delta, np.array(shape)-delta)
            exact = np.linalg.norm(delta, axis=-1).min(axis=1).reshape(shape)
            np.testing.assert_allclose(nodes._edt(binary, wrap, 4), exact, atol=1e-6)
    print("PASS 9.9 exact Euclidean distance, holes, one-pixel details, empty and full masks")


def test_regions():
    ctx = Context(137, 131)
    mask = np.zeros((ctx.height, ctx.width, 1), np.float32)
    mask[127, 127] = mask[128, 128] = 1
    mask[3:9, [0, -1]] = 1
    mask[[0, -1], 17] = 1

    def labels(**settings):
        out = compare_tiles('COMPONENTS', ctx, {'Mask': mask}, **settings)['ID']
        assert out.dtype == np.uint32
        return out

    ids = labels()
    assert len(np.unique(ids)) == 5
    assert len(np.unique(labels(Connectivity='EIGHT'))) == 4
    assert len(np.unique(labels(Repeat=False))) == 7
    selected = run('FLOOD_FILL', ctx, {'Mask': mask}, SeedX=0., SeedY=.04)['Mask']
    assert selected.sum() == 12
    data = {'ID': ids}
    bounds = run('ISLAND_BOUNDS', ctx, data)
    np.testing.assert_allclose(bounds['Size'][4, 0], (2/137, 6/131, 0), atol=1e-6)
    center = run('ISLAND_CENTROID', ctx, data)['Center']
    np.testing.assert_allclose(center[4, 0], (0., 6/131, 0), atol=1e-6)
    gradients = run('ISLAND_GRADIENT', ctx, data)['Value']
    assert gradients[4, 0] > gradients[4, -1]
    random = run('ISLAND_RANDOM', ctx, data)['Value']
    assert random[4, 0] == random[4, -1]
    assert not np.array_equal(run('ISLAND_RANDOM', replace(ctx, seed=2), data)['Value'], random)
    mask[33, 99] = 1
    changed = run('ISLAND_RANDOM', ctx, {'ID': labels()})['Value']
    np.testing.assert_array_equal(changed[ids != 0], random[ids != 0])
    source = np.zeros((*ids.shape[:2], 4), np.float32)
    source[:, -1] = 1
    rgb = run('ISLAND_COLOR', ctx, dict(Color=source, **data))['Color']
    np.testing.assert_array_equal(rgb[4, 0], .5)
    low_memory(lambda: run('ISLAND_BOUNDS', replace(ctx, budget=1024), data))
    mask.fill(1)
    np.testing.assert_array_equal(labels(), 1)
    print("PASS 9.10 tiled components, 4/8 connectivity, seam centroids, seeded and sampled colors")


def test_surface():
    ctx = Context(137, 131)
    uv = ctx.uv()
    flat = np.zeros_like(uv[..., :1])
    normal = compare_tiles('HEIGHT_NORMAL', ctx, {'Height': flat})['Normal']
    np.testing.assert_array_equal(normal, np.broadcast_to([.5, .5, 1], normal.shape))
    np.testing.assert_array_equal(run('HEIGHT_AO', ctx, {'Height': flat})['AO'], 1.)
    np.testing.assert_array_equal(run('CAVITY', ctx, {'Height': flat})['Cavity'], 0.)
    np.testing.assert_array_equal(run('CURVATURE', ctx, {'Normal': normal})['Curvature'], .5)
    y, x = np.indices(flat.shape[:2], dtype=np.float32)
    ramp = (x*.3 + y*.4)[..., None]
    gl = run('HEIGHT_NORMAL', ctx, {'Height': ramp})['Normal']
    dx = run('HEIGHT_NORMAL', ctx, {'Height': ramp}, Format='DIRECTX')['Normal']
    np.testing.assert_allclose(gl[32, 32]*2-1, np.array([-.3, -.4, 1.])/np.sqrt(1.25), atol=1e-5)
    np.testing.assert_allclose(dx[..., 1], 1-gl[..., 1], atol=1e-6)
    mixed = compare_tiles('NORMAL_BLEND', ctx, {'Base': gl, 'Detail': normal, 'Mask': 1+flat})['Normal']
    np.testing.assert_allclose(mixed, gl, atol=1e-6)
    dome = np.sqrt(np.maximum(0, 50**2 - (x-65)**2 - (y-65)**2))[..., None]
    n = compare_tiles('HEIGHT_NORMAL', ctx, {'Height': dome})['Normal']
    np.testing.assert_allclose(np.linalg.norm(n*2-1, axis=-1), 1., atol=1e-6)
    c = compare_tiles('CURVATURE', ctx, {'Normal': n})['Curvature']
    np.testing.assert_allclose(c[65, 65], .52, atol=1e-4)
    ao = compare_tiles('HEIGHT_AO', ctx, {'Height': -dome}, Radius=128)['AO']
    assert ao[65, 65] < .6
    assert compare_tiles('CAVITY', ctx, {'Height': -dome}, Radius=32)['Cavity'][65, 65] > .75
    print("PASS 9.11 flat, planar and spherical calibration, orientation, blending and tile seams")


def test_material():
    ctx = Context(137, 131)
    uv = ctx.uv()
    mask, roughness = uv[..., :1], uv[..., 1:]
    zero = np.zeros_like(mask)
    rgba = np.concatenate((uv, mask, .5+zero), axis=-1)
    base = run('BUNDLE', ctx, dict(Color=rgba, Roughness=roughness, Height=zero))['Material']
    top = run('BUNDLE', ctx, dict(Color=rgba*0, Metallic=mask, Height=zero+1))['Material']
    result = run('HEIGHT_BLEND', ctx, dict(Base=base, Top=top, Mask=mask))['Material']
    assert result['roughness'] is roughness and result['metallic'] is mask
    assert (result['height'] > mask).all()
    np.testing.assert_array_equal(run('HEIGHT_BLEND', ctx, dict(Base=base, Top=top, Mask=zero))['Material']['color'], rgba)
    replaced = run('OVERRIDE', ctx, dict(Material=base, Metallic=mask, Color=None))['Material']
    assert replaced['color'] is rgba and 'metallic' not in base
    np.testing.assert_array_equal(run('UNPACK', ctx, {'Material': base})['AO'], 1.)
    mixed = run('WEATHER', ctx, dict(Material=base, Mask=mask, Tint=rgba*0))['Material']
    np.testing.assert_array_equal(mixed['color'], rgba)
    assert 'metallic' not in mixed
    mixed = run('WEATHER', ctx, dict(Material=base, Mask=mask, Tint=rgba*1.5))['Material']
    np.testing.assert_array_equal(mixed['color'][..., 3], rgba[..., 3])
    compare_tiles('MASK_COMBINE', ctx, dict(A=mask, B=roughness), Mode='UNION')
    orm = compare_tiles('PACK_ORM', ctx, dict(Material=result))['Color']
    np.testing.assert_array_equal(orm[..., 0], 1)
    np.testing.assert_array_equal(orm[..., 1:2], roughness)
    np.testing.assert_array_equal(orm[..., 2:3], mask)
    print("PASS 9.12 partial materials, single-channel edits, mask, tint alpha and ORM")


def examples():
    # Build small direct operation chains independently of node editor state.
    ctx = Context(256, 256)
    x, y = np.moveaxis(ctx.uv(), -1, 0)
    radial = np.hypot(x-.5, y-.5)
    mask = ((radial < .3+.11*np.cos(5*np.arctan2(y-.5, x-.5))) & (radial > .095))[..., None].astype(np.float32)
    yield '9.7', lambda: run('GAUSSIAN_BLUR', ctx, {'Value': mask}, Radius=14)['Value']

    yield '9.8', lambda: run('SWIRL', ctx, {'Value': mask}, Strength=200.)['Value']

    yield '9.9', lambda: run('BEVEL', ctx, {'Mask': mask}, Width=15.)['Height']

    islands = run('COMPONENTS', ctx, {'Mask': np.tile(mask[::2, ::2], (2, 2, 1))})
    yield '9.10', lambda: run('ISLAND_GRADIENT', ctx, islands, Variation=1.)['Value']

    smooth = run('GAUSSIAN_BLUR', ctx, {'Value': mask}, Radius=14)['Value']
    yield '9.11', lambda: run('HEIGHT_NORMAL', ctx, {'Height': smooth}, Strength=16.)['Normal']

    yield '9.12', lambda: run('PACK_ORM', ctx, dict(AO=smooth, Roughness=mask, Metallic=1-mask))['Color']


def review(folder):
    from bl_operators.material_shelf_preview import encode_png
    folder.mkdir(exist_ok=True, parents=True)
    for step, example in examples():
        tracemalloc.start()
        begin = time.perf_counter()
        values = example()
        end = time.perf_counter()
        peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        report = dict(seconds=round(end-begin, 6), peak_bytes=peak,
                      dimensions=list(values.shape), node_family=step)
        rgb = np.broadcast_to(values[..., :3], (256, 256, 3))
        (folder / (step + '.png')).write_bytes(encode_png(rgb))
        (folder / (step + '.json')).write_text(json.dumps(report, indent=2)+'\n')
        print(step, report)


if __name__ == '__main__':
    test_filters()
    test_distortion()
    test_morphology()
    test_regions()
    test_surface()
    test_material()
    if '--' in sys.argv and len(sys.argv) > sys.argv.index('--')+1:
        review(Path(sys.argv[sys.argv.index('--')+1]))
