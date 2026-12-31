# SPDX-License-Identifier: GPL-2.0-or-later
"""Review an assembled local library before promoting it to an installable directory."""
import hashlib
import json
from pathlib import Path
import sys
from time import perf_counter

import bpy
import numpy as np
from bl_operators import material_eval as ev, material_recipe as recipe, material_pack as pack
from bl_operators import material_shelf_core as actions, material_shelf_io as io, material_shelf_preview as views

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import core
import core_art as art
import quality
import review_scene as rig


def project(alpha, angle):
    """Orthographic tangent-plane test projector. Test both sides of the sphere."""
    x, y = art.grid(128)
    x, y = x*2.-1., y*2.-1.
    z = np.sqrt(np.maximum(0., 1-x*x-y*y))
    c, s = np.cos(angle), np.sin(angle)
    u, v = (c*x-s*y)*.68+.5, (c*y+s*x)*.68+.5
    h, w = alpha.shape
    sample = alpha[(v*h).astype(int).clip(0, h-1), (u*w).astype(int).clip(0, w-1)]
    mask = (u >= 0) & (v >= 0) & (u < 1) & (v < 1)
    return tuple(np.where(mask & (depth > 0), sample, 0.) for depth in (z, -z))


def check_art(row):
    i = int(row['id'][-3:])
    kind = row['kind']
    result = {}
    if kind == 'base':
        study = art.surface(i)
        fields = {key: study[key] for key in ('color', 'height', 'roughness')}
        result['audit'] = quality.audit({(key, 1001): val for key, val in fields.items()})
        assert not result['audit']['errors']
        result['seams'] = {key: quality.seams(value) for key, value in fields.items()}
        for count in (.5, 3, 9):
            assert quality.grazing(study['height'], count, size=256).std() > .001
    elif kind in {'stamp', 'decal'}:
        signal = art.stamp(i, 1024) if kind == 'stamp' else art.decal(i, 1024)[:, :, 3]
        assert max(signal[0].max(), signal[-1].max(), signal[:, 0].max(), signal[:, -1].max()) < .01
        assert np.isfinite(signal).all() and signal.min() >= 0 and signal.max() <= 1
        front, back = project(signal, 0)
        turn, hidden = project(signal, np.pi/2)
        assert np.max(front) > .3 and not back.any() and not hidden.any()
        assert np.mean(np.abs(np.rot90(front)-turn)) < .012
        result['projected_texels'] = int(np.count_nonzero(front > .25))
    elif kind in {'grunge', 'pattern'}:
        fn = art.grunge if kind == 'grunge' else core.pattern
        signal = fn(i, 256)
        np.testing.assert_array_equal(signal, fn(i, 256))
        assert np.isfinite(signal).all() and np.ptp(signal) > .01
        result['seams'] = quality.seams(signal, 'XY' if kind == 'grunge' or i > 12 else 'NONE')
        result['frequency'] = [float(np.diff(quality.repeat(signal, n, 240)).std()) for n in (.5, 3, 9)]
    elif kind == 'filter':
        rng = np.random.default_rng(42)
        image = rng.random((96, 96, 3), dtype=np.float32)
        alpha = (image[..., :1] > .2).astype(np.float32)
        np.testing.assert_array_equal(actions.filter_color(i, image, alpha, 0), image)
        out = actions.filter_color(i, image, alpha)
        np.testing.assert_allclose(actions.filter_color(i, image, alpha, .5), (out+image)*.5, atol=1e-6)
        np.testing.assert_array_equal(out[alpha[..., 0] == 0], image[alpha[..., 0] == 0])
        assert np.isfinite(out).all() and np.any(out != image)
        if i == 3:
            delta = np.roll(image.mean(axis=2), 1, axis=1)-image.mean(axis=2)
            step = np.roll(image.mean(axis=2), 1, axis=0)-image.mean(axis=2)
            expected = image + np.clip(2.7*(abs(delta)+abs(step)), 0, 1)[..., None]*(1.-image)*alpha
            np.testing.assert_allclose(out, expected, atol=1e-6)
        result['boundary'] = float(out[:, 0].mean())
    elif kind == 'environment':
        sky = art.lighting(i)
        assert np.isfinite(sky).all() and sky.max() > 2 and sky.min() > 0
        assert np.max(np.abs(sky[:, 0]-sky[:, -1])) < .1
        light = sky.mean(axis=2)
        y, x = np.unravel_index(light.argmax(), light.shape)
        assert y > 256 and x > 512
        result['range'] = [float(light.min()), float(light.max())]
    return result


def check_preset(item):
    kind, uid = item['kind'], item['id']
    rig.create('wear', recess=uid.endswith('002'))
    ctx = bpy.context
    if kind == 'smart':
        for shape in ('wear', 'surface'):
            if shape == 'surface':
                rig.create('surface')
            stack = core.generators.make(ctx, kind, uid, resolution=64, insert=False).paint_stack
            assert stack.source_object == ctx.object and len(stack.layers) >= 3
            layer = next(layer for layer in stack.layers if layer.effects)
            effect = layer.effects[0]
            before = effect.strength
            effect.strength = 0
            clean = ev.effective_mask(stack, layer)
            effect.strength = 1.
            worn = ev.effective_mask(stack, layer)
            assert np.isfinite(clean).all() and np.isfinite(worn).all()
            effect.strength = before
            stack.active.coverage.pixels[3] = .75
            recipe.bind_maps(ctx, stack, tuple(item['required_maps']), force=True)
            assert abs(stack.active.coverage.pixels[3]-.75) < .01
    else:
        recipe.apply_base(ctx, resolution=96)
        stack = core.generators.make(ctx, kind, uid, resolution=96).paint_stack
        effect = stack.active.effects[-1]
        signal = ev.effective_mask(stack, stack.active)
        np.testing.assert_array_equal(signal, ev.effective_mask(stack, stack.active))
        effect.invert = True
        assert np.ptp(signal) > .001 and np.any(signal != ev.effective_mask(stack, stack.active))
        effect.invert = False
        effect.width = min(1., effect.width+.16)
        assert np.isfinite(ev.effective_mask(stack, stack.active)).all()
        if item['required_maps']:
            stack.maps[item['required_maps'][0]].stale = True
            try:
                ev.effective_mask(stack, stack.active)
            except ValueError as exc:
                assert 'rebake' in str(exc).lower()
            else:
                raise AssertionError("Missing input accepted")


def inspect_native(root, item):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    name = {'IMAGE': 'images', 'BRUSH': 'brushes', 'WORLD': 'worlds', 'MATERIAL': 'materials'}[item['type']]
    with bpy.data.libraries.load(str(root / item['path']), assets_only=True) as (_, dst):
        setattr(dst, name, [item['title']])
    block, = getattr(dst, name)
    assert block and block.asset_data['material_paint_uid'] == item['id']
    assert block.preview.image_size[:] == (256, 256)
    digest = hashlib.sha256(np.asarray(block.preview.image_pixels[:], dtype='<i4').tobytes()).hexdigest()
    assert digest == item['preview']['sha256']
    rgb = np.asarray(block.preview.image_pixels_float[:], dtype=np.float32).reshape(256, 256, 4)[:, :, :3]
    assert np.isfinite(rgb).all() and np.ptp(rgb) > .03
    graph = quality.graph_signature(getattr(block, 'node_tree', None))
    if item['kind'] == 'brush':
        assert block.mask_texture.image.packed_file and block.use_paint_image
    i = int(item['id'][-3:])
    if item['kind'] in {'stamp', 'decal', 'grunge'}:
        image = core.pixels(block)
        if item['kind'] == 'decal':
            expected = art.decal(i, 1024)
            np.testing.assert_allclose(image[:, :, 3], expected[:, :, 3], atol=.004)
            body = expected[:, :, 3] > .8
            np.testing.assert_allclose(image[body, :3], expected[body, :3], atol=.004)
        else:
            fn = art.stamp if item['kind'] == 'stamp' else art.grunge
            np.testing.assert_allclose(image[:, :, 0], fn(i, 1024), atol=.004)
    if item['kind'] == 'environment':
        sky = next(node.image for node in block.node_tree.nodes if node.type == 'TEX_ENVIRONMENT')
        np.testing.assert_allclose(core.pixels(sky)[:, :, :3], art.lighting(i), atol=.004)
        area = next(a for a in bpy.context.screen.areas if a.type == 'VIEW_3D')
        before = bpy.context.scene.world
        with bpy.context.temp_override(area=area):
            light = io.LightPreview(bpy.context, root/item['path'], item)
            assert area.spaces.active.shading.studio_light == light.light.name
            light.restore()
        assert bpy.context.scene.world == before
    if item['kind'] == 'base':
        expected = art.surface(int(item['id'][-3:]))
        values = actions.read_maps(root/item['path'], item, 512)
        for key in ('color', 'roughness', 'height'):
            np.testing.assert_allclose(values[key], expected[key], atol=.004)
    return rgb, graph


def review(root, output):
    output.mkdir()
    manifest = pack.validate_pack(root, inspect=True)
    assert {row['id'] for row in core.rows()} == {item['id'] for item in manifest['items']}
    report, samples, cards = {}, {}, {}
    for item in manifest['items']:
        start = perf_counter()
        uid, kind = item['id'], item['kind']
        print('CHECK', uid, flush=True)
        rgb, graph = inspect_native(root, item)
        cards.setdefault(kind, []).append(rgb.reshape(128, 2, 128, 2, 3).mean(axis=(1, 3)))
        result = report[uid] = check_art(item)
        seeds = {7: quality.impression(rgb)}
        idx = int(uid[-3:])
        if kind in {'smart', 'generator', 'mask'}:
            check_preset(item)
        if kind in {'grunge', 'pattern', 'base'}:
            fn = {'pattern': core.pattern, 'grunge': art.grunge, 'base': art.surface}[kind]
            for seed in (29, 79):
                actual = fn(idx, 128, seed)
                seeds[seed] = quality.impression(actual['height'] if kind == 'base' else actual)
        samples[uid] = dict(digest=item['sha256'], graph=graph, kind=kind, seeds=seeds)
        result.update(version=item['version'], bytes=item['bytes'], ms=round((perf_counter()-start)*1000, 2))
    for kind, panels in cards.items():
        width = min(len(panels), 6)
        sheet = np.full((136*((len(panels)+width-1)//width), 136*width, 3), .09, np.float32)
        for i, card in enumerate(panels):
            x, y = i%width*136+4, i//width*136+4
            sheet[y:y+128, x:x+128] = card
        (output / (kind+'.png')).write_bytes(views.encode_png(sheet[::-1]))
    matches = quality.comparisons(samples)
    data = dict(items=report, similarity=matches, counts=manifest['counts'], bytes=manifest['payload_bytes'],
                index_sha256=pack.file_digest(root/'pack.json'))
    (output/'review.json').write_text(json.dumps(data, indent=2), encoding='utf-8')
    assert not matches['rejected'], matches
    print("PASS local pack QA", data['counts'], data['bytes'])


if __name__ == '__main__':
    review(*(Path(p).resolve() for p in sys.argv[sys.argv.index('--')+1:]))
