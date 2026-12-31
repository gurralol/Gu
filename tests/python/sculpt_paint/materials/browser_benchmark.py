# SPDX-License-Identifier: GPL-2.0-or-later
"""Linux catalog benchmark. Run with system Python, preserving JSON output outside the checkout."""
import json
from pathlib import Path
import resource
import statistics
import subprocess
import sys
import tempfile
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "scripts/startup/bl_operators"))
import material_catalog


def sample(count):
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        common = dict(
            version=1, catalog='Material Paint/Metal', kind='base', tags=['wear', 'satin'],
            synonyms=['reflective'], style='Studio', mapping='UV', source=dict(origin='original', license='Local'),
            images=[dict(size=[2048, 2048])], preview={}, bytes=1000000)
        items = [dict(common, id=f"sample-{n}", title=f"{'Steel' if n % 5 else 'Brass'} {n}",
                      path=f"assets/sample-{n}/asset.blend") for n in range(count)]
        report = dict(id='sample', items=items)
        start = perf_counter()
        catalog = material_catalog.Catalog(root)
        catalog.add(root, report)
        cold = perf_counter() - start
        start = perf_counter()
        catalog.add(root, report)
        unchanged = perf_counter() - start
        samples = []
        for _ in range(11):
            start = perf_counter()
            results = catalog.search('Local', 'steel wear', {'Mapping': 'UV', 'Family': 'Metal'})
            samples.append(1000*(perf_counter()-start))
            assert len(results) == count*4//5
        return dict(count=count, cold_ms=cold*1000, unchanged_ms=unchanged*1000, warm_ms=samples,
                    median_ms=statistics.median(samples), peak_process_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)


if __name__ == '__main__':
    if len(sys.argv) > 1:
        print(json.dumps(sample(int(sys.argv[-1]))))
    else:
        results = [json.loads(subprocess.check_output([sys.executable, __file__, str(size)]))
                   for size in (120, 970, 7600, 25000)]
        print(json.dumps(results, indent=2))
