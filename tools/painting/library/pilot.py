# SPDX-License-Identifier: GPL-2.0-or-later
"""Build a local six-item Material Paint pilot and a sibling timing report.

Run in disposable Blender with -b --factory-startup --offline-mode --disable-autoexec
--python-exit-code 1 -P tools/painting/library/pilot.py -- <new-directory>.
Every item is for local evaluation. The launch ledger remains unchanged.
"""
import json
from pathlib import Path
import sys
import tempfile
from time import perf_counter

import bpy
import numpy as np
from bl_operators import material_pack as pack, material_shelf_io as io
from bl_operators.material_shelf_preview import preview

STEEL = dict(color=(.035, .23, .24), wear=.39, dirt=.35, scale=48., seed=7)
KINDS = {
    'base': ('Steel', 'Materials', ('Metal', 'Steel')),
    'grunge': ('Fine Dust', 'Grunge', ('Dust', 'Grain', 'Tileable')),
    'generator': ('Edge Band', 'Generators', ('Curvature', 'Convex')),
    'mask': ('Convex Wear', 'Masks', ('Curvature', 'Metal', 'Weathering')),
    'brush': ('Gouache', 'Brushes', ('Paint', 'Draw')),
    'smart': ('Weathered Painted Steel', 'Smart Materials', ('Steel', 'Weathering')),
}


def dust(name):
    """Fine powder, coarser flecks and broad variation on a periodic domain."""
    size = 512
    rng = np.random.default_rng(12871)
    u = np.fft.fftfreq(size)
    radius = u[:, None] ** 2 + u[None, :] ** 2

    def filtered(signal, sigma):
        kernel = np.exp(-2 * np.pi**2 * sigma**2 * radius)
        return np.fft.ifft2(np.fft.fft2(signal) * kernel).real

    grain = rng.random((size, size))
    clumps = filtered(rng.standard_normal(grain.shape), 9)
    density = np.clip(.46 + .15 * clumps / clumps.std(), .15, .95)
    flecks = filtered((grain > .989).astype(float), 1.15)
    values = np.clip(density * (grain**4 + 8.5 * flecks), 0, 1)
    rgba = np.ones((size, size, 4), dtype=np.float32)
    rgba[:, :, :3] = values[:, :, None]
    image = bpy.data.images.new(name, size, size, alpha=True)
    image.colorspace_settings.name = 'Non-Color'
    image.pixels.foreach_set(rgba.ravel())
    image.update()
    image.pack()
    return image


def author(kind):
    title = KINDS[kind][0]
    if kind == 'brush':
        essentials = Path(bpy.utils.system_resource('DATAFILES', path='assets'))
        path = essentials / 'brushes' / 'blendphys_stylized.blend'
        with bpy.data.libraries.load(str(path), assets_only=True) as (_, dst):
            dst.brushes = [title]
        block, = dst.brushes
        if not block or block.image_brush_type != 'DRAW' or not block.mask_texture.image.packed_file:
            raise ValueError(f"Check the installed {title} Draw brush")
        # Blender expands // to the absolute source directory when appending.
        block.mask_texture.image.filepath_raw = ''
        return block
    if kind == 'grunge':
        return dust(title)
    block = bpy.data.materials.new(title)
    if kind in {'base', 'smart'}:
        color = (.36, .42, .48) if kind == 'base' else STEEL['color']
        block.diffuse_color = (*color, 1.)
        block.metallic = .95 if kind == 'base' else .12
        block.roughness = .26 if kind == 'base' else .48
        inputs = block.node_tree.nodes['Principled BSDF'].inputs
        inputs['Base Color'].default_value = block.diffuse_color
        inputs['Metallic'].default_value = block.metallic
        inputs['Roughness'].default_value = block.roughness
    return block


def publish(root, kind, block, preview_data):
    uid = f"offline-{kind}-001"
    _, catalog, tags = KINDS[kind]
    record = 'gu-brushes' if kind == 'brush' else 'tools/painting/library/pilot.py'
    source = dict(origin='existing' if kind == 'brush' else 'original', record=record, permissions=[],
                  license=None, author=None, evidence=None, acquired=None, credit=None)
    metadata = dict(preview=preview_data, source=source)
    if kind == 'smart':
        return io.write_steel(root, uid, block, STEEL, **metadata)
    if kind in {'mask', 'generator'}:
        parameters = io.controls(wear=.6, scale=8., seed=7, noise=.18 if kind == 'mask' else 0.)
        metadata.update(features=[io.EDGE], inputs=parameters, required_maps=['CURVATURE'], outputs=['mask'])
    elif kind == 'grunge':
        metadata.update(tiling='XY', outputs=['mask'])
    elif kind == 'base':
        metadata.update(outputs=['color', 'metallic', 'roughness'])
    return pack.write_asset(root, uid, kind, block, 'Material Paint/' + catalog, tags=tags, **metadata)


def timed(report, key, fn, *args, **kwargs):
    start = perf_counter()
    result = fn(*args, **kwargs)
    report[key + '_ms'] = round((perf_counter() - start) * 1000, 3)
    return result


def build(root):
    if not bpy.app.background or bpy.data.filepath:
        raise ValueError("Use a new --factory-startup background session")
    report_file = root.with_name(root.name + '.json')
    if report_file.exists() or root.exists():
        raise FileExistsError("Choose a new pack and report name")
    report = dict(build=bpy.app.build_hash.decode(), items={})
    with tempfile.TemporaryDirectory(dir=root.parent) as temp:
        staging = Path(temp) / 'source'
        for kind in KINDS:
            bpy.ops.wm.read_factory_settings(use_empty=True)
            metrics = report['items'][kind] = {}
            block = timed(metrics, 'author', author, kind)
            data = timed(metrics, 'preview', preview, kind, block, STEEL if kind == 'smart' else None)
            item = timed(metrics, 'write', publish, staging, kind, block, data)
            metrics.update(id=item['id'], title=item['title'], bytes=item['bytes'])
            timed(metrics, 'cleanup', bpy.ops.wm.read_factory_settings, use_empty=True)
        index = timed(report, 'build', pack.build_pack, staging, uid='steel-pilot')
        validated = timed(report, 'validate', pack.validate_pack, staging, inspect=True)
        assert index == validated and index['counts'] == dict.fromkeys(KINDS, 1)
        installed = timed(report, 'install', pack.install, staging, temp)
        repaired = timed(report, 'repair', pack.repair, staging, temp)
        assert repaired != installed and pack.current('steel-pilot', temp) == repaired
        assert pack.remove('steel-pilot', temp) == repaired
        report.update(payload_bytes=index['payload_bytes'],
                      pack_bytes=sum(p.stat().st_size for p in staging.rglob('*') if p.is_file()))
        staging.rename(root)
    with report_file.open('x', encoding='utf-8') as file:
        json.dump(report, file, indent=2)
    print("PASS six-item pilot", root, report_file)


if __name__ == '__main__':
    build(Path(sys.argv[sys.argv.index('--') + 1]).resolve())
