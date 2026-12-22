# SPDX-License-Identifier: GPL-2.0-or-later
"""Reference strokes before enabling any Surface Patterns settings."""
from pathlib import Path
import sys
import tempfile
from time import perf_counter

import bpy
import numpy as np

HERE = Path(__file__).parent
sys.path[:0] = [str(HERE), str(HERE / "stylized")]
import native_sculpt as sculpt
import strokes


def report(label, start, data):
    print(f"{label}: {(perf_counter()-start)*1000:.2f} ms, {data.nbytes} output bytes, "
          f"{np.count_nonzero(data)} changed values, peak {np.max(np.abs(data)):.7f}", flush=True)
    assert np.isfinite(data).all() and np.any(data)


def reference(surface):
    mesh, basis, _, ctx = sculpt.clay_compare.setup("Clay", surface, 129)
    uv = mesh.uv_layers.active
    if surface == 'sphere':
        mesh.uv_layers.remove(uv)
    elif surface == 'cylinder':
        # Leave a gap between islands sharing the central line of vertices.
        for face in mesh.polygons:
            shift = .1 if face.center.x > 0 else 0
            for index in face.loop_indices:
                coord = uv.uv[index].vector
                coord.x = .9 * coord.x + shift
    edit = bpy.ops.sculpt.layer_edit
    assert edit(action='ADD', name='Reference') == {'FINISHED'}
    brush = sculpt.activate("Skin Pores")
    start = perf_counter()
    sculpt.line(brush, ctx)
    result = sculpt.positions(mesh)
    original = basis.reshape(-1, 3)
    report(surface, start, result - original)
    edit(action='VISIBILITY')
    np.testing.assert_allclose(sculpt.positions(mesh), original, atol=1e-6)
    edit(action='VISIBILITY')
    np.testing.assert_allclose(sculpt.positions(mesh), result, atol=1e-6)
    coords = np.array([v.vector[:] for v in uv.uv]) if mesh.uv_layers else None
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / "reference.blend")
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
        loaded = bpy.context.object.data
        np.testing.assert_array_equal(sculpt.positions(loaded), result)
        if coords is None:
            assert not loaded.uv_layers
        else:
            np.testing.assert_array_equal([v.vector[:] for v in loaded.uv_layers.active.uv], coords)


for case in ('flat', 'sphere', 'cylinder'):
    reference(case)

ctx, image, transform = strokes.setup(256, False, True)
before = strokes.pixels(image)
events = strokes.samples(transform, "curve")
start = perf_counter()
strokes.paint(ctx, events)
report("projected paint", start, strokes.pixels(image) - before)
