# SPDX-License-Identifier: GPL-2.0-or-later
"""Build a five to ten item work order in isolation. Keep private review evidence outside the pack."""
import json
from pathlib import Path
import shutil
import sys
import time

import bpy
import numpy as np
from bl_operators import material_designer as md, material_pack as pack, material_publish as library
from bl_operators import material_shelf_preview as views, material_publish_graph as graphs

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import core
import launch_graphs
from launch_orders import orders
import launch_sources as sources
import quality
from vocabulary import tags_for

CATALOGS = dict(core.CATALOGS, procedural='Procedural Materials')


def studies(key, batch):
    records = (HERE/'studies'/(key+'.txt')).read_text(encoding='utf-8').splitlines()
    if len(records) != len(batch):
        raise ValueError(f"{key} needs {len(batch)} recipes")
    for line, row in zip(records, batch):
        name, *spec = line.split(' | ')
        if name != row['brief']:
            raise ValueError(f"{name} must match {row['brief']}")
        yield row, spec


def item(stage, key, row, spec):
    start = time.perf_counter()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    name = row['brief']
    kind = row['kind']
    uid = row['id']
    print("BUILD", uid, name, flush=True)
    evidence = {}
    catalog = '/'.join(('Material Paint', row['pack'].title(), CATALOGS[kind]))
    record = f'tools/painting/library/studies/{key}.txt'
    tags = sorted({row['pack'], *tags_for(kind, name)})
    style = 'Stylized' if row['pack'] == 'stylized' else 'Studio'
    if kind in {'base', 'environment', 'grunge', 'smart', 'brush'}:
        maker = dict(brush=sources.brush, environment=sources.lighting, smart=sources.smart).get(kind, sources.fixed)
        block, options = maker(row, spec, evidence)
        assert block.name == name
        source = dict(origin='original', author=None, record=record, permissions=[], acquired=None,
                      license=None, credit=None, evidence=None)
        data = pack.write_asset(stage, uid, kind, block, catalog, tags=tags, style=style, source=source, **options)
        if kind == 'base':
            fields = sources.actions.read_maps(stage/data['path'], data, 96)
            assert fields['color'].shape == (96, 96, 3) and np.isfinite(fields['height']).all()
    else:
        tree = launch_graphs.make(row, spec)
        evidence.update(launch_graphs.probe(tree, kind))
        width = 256
        sample = graphs.evaluate(tree, width)
        if kind in {'procedural', 'pattern'}:
            height = sample['height'][..., 0]
            evidence['frequencies'] = [float(np.diff(quality.repeat(height, n, 160)).std()) for n in (.5, 3, 9)]
            evidence['seams'] = quality.seams(height)
            if kind == 'procedural':
                evidence['audit'] = quality.audit({(k, 1001): v for k, v in sample.items() if k != 'metallic'})
                assert not evidence['audit']['errors']
        data = library.write(stage, tree, uid=uid, kind=kind, title=name, catalog=catalog,
                             tags=tags, record=record, origin='original', style=style)
        with bpy.data.libraries.load(str(stage/data['path']), assets_only=True) as (_, target):
            target.node_groups = [name]
        copy, = target.node_groups
        assert copy != tree and copy.name != tree.name
        assert list(md.outputs(copy)) == data['outputs']
        assert sorted(md.required_maps(copy)) == data['required_maps']
        assert len(graphs.check_controls(copy)) >= 7
        evidence['previews'] = [64, 127, 256, 1024]
    evidence.update(seconds=round(time.perf_counter()-start, 3), bytes=data['bytes'], sha256=data['sha256'])
    return data, evidence


def build(root, key):
    start = time.perf_counter()
    batch = orders()[key]
    name = batch[0]['pack']
    target = root/'Build'/name/'assets'
    target.mkdir(parents=True, exist_ok=True)
    review = root/'Review'/key
    if review.exists() or any((target/r['id']).exists() for r in batch):
        raise ValueError("Choose a fresh work order destination")
    work = root/'Work'/key
    stage = work/'Trial'
    work.mkdir(parents=True)
    results, tiles = {}, []
    for row, spec in studies(key, batch):
        data, info = item(stage, key, row, spec)
        results[row['id']] = info
        detail = stage/'assets'/row['id']/'detail.png'
        image = bpy.data.images.load(str(detail))
        image.colorspace_settings.name = 'Non-Color'
        pixels = core.pixels(image)[..., :3].reshape(256, 4, 256, 4, 3).mean(axis=(1, 3))
        assert np.isfinite(pixels).all() and np.ptp(pixels, axis=(0, 1)).max() > .005, row['id']
        tiles.append(pixels)
    pack.build_pack(stage, uid='order-'+key.lower().replace('.', '-'))
    report = pack.validate_pack(stage, inspect=True)
    assert len(report['items']) == len(batch)
    if len(set(i['preview']['sha256'] for i in report['items'])) != len(batch):
        raise ValueError("Duplicate previews require redesign")
    card = np.full((256*((len(tiles)+4)//5), 1280, 3), .13, np.float32)
    for i, tile in enumerate(tiles):
        j, k = divmod(i, 5)
        card[len(card)-256*(j+1):len(card)-256*j, k*256:(k+1)*256] = tile
    review.mkdir(parents=True)
    (review/'sheet.png').write_bytes(views.encode_png(card))
    (review/'summary.png').write_bytes(views.encode_png(card.reshape(len(card)//2, 2, 640, 2, 3).mean(axis=(1, 3))))
    totals = dict(order=key, build=bpy.app.build_hash.decode(), items=results, seconds=round(time.perf_counter()-start, 3),
                  bytes=sum(f.stat().st_size for f in (stage/'assets').rglob('*') if f.is_file()),
                  source_sha256=pack.file_digest(HERE/'studies'/(key+'.txt')))
    for row in batch:
        (stage/'assets'/row['id']).rename(target/row['id'])
    (review/'report.json').write_text(json.dumps(totals, indent=2), encoding='utf-8')
    shutil.rmtree(work)
    print("PASS", key, len(batch), totals['bytes'], totals['seconds'], flush=True)


if __name__ == '__main__':
    args = sys.argv[sys.argv.index('--')+1:]
    for key in args[1:]:
        build(Path(args[0]), key)
