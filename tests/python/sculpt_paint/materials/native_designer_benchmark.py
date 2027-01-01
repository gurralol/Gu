# SPDX-License-Identifier: GPL-2.0-or-later
"""Run separately from CTest with -- SIZE REPEATS."""
from contextlib import nullcontext
from statistics import median
import sys
from time import perf_counter
from unittest.mock import patch

import _bpy
import numpy as np
from bl_operators import material_designer as md

size, repeats = map(int, sys.argv[sys.argv.index('--')+1:])
tree = md.new()
node = md.add(tree, 'FRACTAL', Seed=815)
for op, options in [('LEVELS', dict(InBlack=.1, Gamma=.82, OutBlack=-.1, OutWhite=1.3)),
                    ('CURVES', dict(Quarter=.7, Midpoint=.45, White=1.1)),
                    ('RANGE_SELECT', dict(Width=.4)), ('SCAN', dict(Width=.85, Invert=True)),
                    ('GRADIENT_MAP', dict(Smooth=True, Midpoint=.3, Low=(.9, .15, .12, .5))),
                    ('COLOR_ADJUST', dict(Exposure=.5, Hue=80., Saturation=.7, Contrast=1.4)),
                    ('PALETTE', dict(Count=4))]:
    nxt = md.add(tree, op, **options)
    md.link(tree, node, 0, nxt, 0)
    node = nxt
md.output(tree, node, 0, 'color')


def evaluate(native):
    with nullcontext() if native else patch('bl_operators.material_graph.native_fields', return_value=None):
        start = perf_counter()
        result = md.evaluate(tree, size, size)['color']
        return result, 1000*(perf_counter()-start)


with patch.object(_bpy, '_material_program', wraps=_bpy._material_program) as run:
    ref, _ = evaluate(False)
    result, _ = evaluate(True)
    assert run.call_count == 1
error = np.abs(result-ref)
print("max", error.max(), "pixels over 1e-5", (error.max(axis=2) > 1e-5).sum(), flush=True)
del error
times = {True: [], False: []}
for i in range(repeats):
    for native in (bool(i % 2), not i % 2):
        data, elapsed = evaluate(native)
        np.testing.assert_array_equal(result if native else ref, data)
        times[native].append(elapsed)
for native, samples in times.items():
    print('native' if native else 'reference', 'median ms', median(samples), samples, flush=True)
np.testing.assert_allclose(result, ref, rtol=0, atol=1e-5)
