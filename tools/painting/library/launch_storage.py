# SPDX-License-Identifier: GPL-2.0-or-later
"""Measure local pack storage, catalog throughput and candidate split points at every review gate."""
from collections import Counter
import json
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
from time import perf_counter

from growth import GATES
from launch_report import HERE, pack, sources
import material_catalog


def groups(items, limit):
    """Plan partitions without altering release IDs or splitting the maps of a single asset."""
    shards = {}
    for item in items:
        size = item['bytes'] + sum(item['preview'].get(k, {}).get('bytes', 0) for k in pack.VIEWS)
        resolution = max((max(image['size']) for image in item['images']), default=0)
        key = str(resolution) if resolution else "procedural"
        partitions = shards.setdefault(key, [])
        if not partitions or partitions[-1]['bytes'] + size > limit:
            partitions.append(dict(bytes=0, ids=[]))
        partitions[-1]['bytes'] += size
        partitions[-1]['ids'].append(item['id'])
    return shards


def inspect(root, limit=256*1024*1024):
    migration = json.loads((root / 'Install' / 'Migration.json').read_text())
    assert migration['fresh_reopen']
    timings = migration['installs_seconds']
    images, assets, refs = Counter(), {}, Counter()
    partitions, sizes = {}, {}
    with tempfile.TemporaryDirectory() as work:
        catalog = material_catalog.Catalog(work)
        build_time = 0.
        for name, folder in sources(root):
            archive = folder.with_suffix('.zip')
            data = pack.validate_pack(folder)
            files = sum(f.stat().st_size for f in folder.rglob('*') if f.is_file())
            by_size = groups(data['items'], limit)
            partitions[name] = by_size
            sizes[name] = dict(archive=archive.stat().st_size, installed=files, install_seconds=timings[archive.name],
                               split_recommended=files > limit, buckets={k: sum(p['bytes'] for p in v)
                                                                       for k, v in by_size.items()})
            for item in data['items']:
                assets[item['sha256']] = item['bytes']
                images.update(image['sha256'] for image in item['images'])
                refs.update(dep['sha256'] for dep in item['dependencies'])
            start = perf_counter()
            catalog.add(folder, data)
            build_time += perf_counter() - start
        cold = build_time * 1000
        assert len(catalog.search()) == len(assets)
        times = []
        for term in ('wear', 'steel', 'dust', 'skin', 'wood', 'brush', 'tile', 'paper', 'ink', 'scales', 'mask'):
            start = perf_counter()
            matches = catalog.search('Local', term)
            times.append((perf_counter() - start) * 1000)
            assert matches, term
    benchmark = HERE.parents[2] / 'tests/python/sculpt_paint/materials/browser_benchmark.py'
    scenarios = [json.loads(subprocess.check_output([sys.executable, benchmark, str(gate)])) for gate in GATES]
    report = dict(sizes=sizes, payload_bytes=sum(assets.values()), unique_payloads=len(assets), images=len(images),
                  reused_images=images.total() - len(images), pinned_dependencies=len(refs),
                  reused_pins=refs.total() - len(refs), actual_index_ms=cold,
                  actual_median_query_ms=statistics.median(times), synthetic=scenarios,
                  suggested_limit=limit, partitions=partitions)
    (root / 'Storage.json').write_text(json.dumps(report, indent=2))
    print("PASS", len(assets), "unique items", len(images), "unique images", report['reused_images'], "repeated")
    print("Actual index and warm queries, ms", cold, report['actual_median_query_ms'])
    print("Synthetic medians, ms", [(row['count'], row['median_ms']) for row in scenarios])


if __name__ == '__main__':
    inspect(Path(sys.argv[1]))
