# SPDX-License-Identifier: GPL-2.0-or-later
"""Use Blender's bundled Python to benchmark a tiny graph and save a thumbnail and JSON."""
import json
from pathlib import Path
import resource
import statistics
import struct
import sys
import time
import zlib

import numpy as np

from designer_sources import Context, apply, demo


def thumbnail(image, path):
    """Export the graph's linear pixels as an sRGB preview without a display or scene."""
    rgb = np.broadcast_to(np.maximum(image[::-1, :, :3], 0), (*image.shape[:2], 3))
    display = np.where(rgb <= .0031308, rgb*12.92, 1.055*rgb**(1/2.4)-.055)
    pixels = np.rint(np.clip(display, 0, 1)*255).astype('uint8')

    def chunk(name, content):
        return struct.pack('>I', len(content)) + name + content + struct.pack('>I', zlib.crc32(name + content))

    h, w, _ = pixels.shape
    header = struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0)
    scanlines = b''.join(b'\0' + row.tobytes() for row in pixels)
    path.write_bytes(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header) +
                     chunk(b'IDAT', zlib.compress(scanlines)) + chunk(b'IEND', b''))


def benchmark(family, parent):
    times = []
    if family == "Histogram":
        source = np.random.default_rng(42).random((2048, 2048, 1), dtype=np.float32)
    for _ in range(4):
        start = time.perf_counter()
        if family == "Histogram":
            image = apply(Context(2048, 2048, budget=48 << 20), 'HISTOGRAM', Value=source)['Value']
        else:
            image = demo(family, Context(512, 512, seed=17))
        times.append((time.perf_counter() - start)*1000)
    result = dict(family=family, milliseconds=times, warm_median_ms=statistics.median(times[1:]),
                  peak_process_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    stem = parent / ("example-" + family.lower())
    if family != "Histogram":
        thumbnail(image, stem.with_suffix('.png'))
    stem.with_suffix('.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    print(result)


if __name__ == '__main__':
    benchmark(sys.argv[-2], Path(sys.argv[-1]))
