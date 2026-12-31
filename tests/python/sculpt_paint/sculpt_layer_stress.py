# SPDX-License-Identifier: GPL-2.0-or-later
"""Run with blender -b --factory-startup --python-exit-code 1 -P sculpt_layer_stress.py [-- cycles side]."""
from pathlib import Path
import statistics
import sys
import tempfile
import time

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from native_sculpt import activate, clay_compare, line, positions, set_view3d_context_override


def run(cycles=12, side=257):
    mesh, _, _, _ = clay_compare.setup('Clay', 'flat', side)
    basis = positions(mesh)
    edit = bpy.ops.sculpt.layer_edit
    visibility, strokes, saves, loads = [], [], [], []
    redos = []
    layers = 0

    def toggle(index):
        start = time.perf_counter()
        assert edit(action='VISIBILITY', layer=index) == {'FINISHED'}
        visibility.append((time.perf_counter() - start) * 1000)

    with tempfile.TemporaryDirectory() as folder:
        for i in range(cycles):
            if i < 6:
                layers += 1
                assert edit(action='ADD', name=f'Detail {i}') == {'FINISHED'}
            else:
                assert edit(action='SELECT', layer=i % layers + 1) == {'FINISHED'}
            brush = activate('Soft Clay')
            ctx = bpy.context.copy()
            set_view3d_context_override(ctx)
            bpy.ops.ed.undo_push(message="Before stroke")
            before = positions(mesh)
            start = time.perf_counter()
            line(brush, ctx, y=(i % 6 - 2.5) * .28, invert=bool(i % 2))
            strokes.append((time.perf_counter() - start) * 1000)
            after = positions(mesh)
            assert np.max(np.abs(after - before)) > .001, i
            assert bpy.ops.ed.undo() == {'FINISHED'}
            np.testing.assert_allclose(positions(bpy.context.object.data), before, atol=1e-6)
            start = time.perf_counter()
            assert bpy.ops.ed.redo() == {'FINISHED'}
            redos.append((time.perf_counter() - start) * 1000)
            mesh = bpy.context.object.data
            np.testing.assert_allclose(positions(mesh), after, atol=1e-6)
            assert edit(action='EDIT', influence=(-.5, .75, 1.)[i % 3]) == {'FINISHED'}
            combined = positions(mesh)
            hidden = i % layers + 1
            toggle(hidden)
            expected = positions(mesh)
            assert not np.array_equal(expected, combined)
            path = str(Path(folder) / f'sculpt-{i // 3}.blend')
            start = time.perf_counter()
            if i % 3 == 0:
                result = bpy.ops.wm.save_as_mainfile(filepath=path, compress=bool(i % 2))
            else:
                result = bpy.ops.wm.save_mainfile()
            assert result == {'FINISHED'}
            saved = time.perf_counter()
            assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
            saves.append((saved - start) * 1000)
            loads.append((time.perf_counter() - saved) * 1000)
            obj = bpy.context.object
            if obj.mode != 'SCULPT':
                bpy.ops.sculpt.sculptmode_toggle()
            mesh = obj.data
            # Background file loads lack the initial undo step created by the UI.
            bpy.ops.ed.undo_push(message="Reopened")
            np.testing.assert_array_equal(positions(mesh), expected)
            toggle(hidden)
            np.testing.assert_allclose(positions(mesh), combined, atol=1e-6)
            for index in range(1, layers + 1):
                toggle(index)
            np.testing.assert_array_equal(positions(mesh), basis)
            for index in range(1, layers + 1):
                toggle(index)
            np.testing.assert_allclose(positions(mesh), combined, atol=1e-6)
    print(f"PASS {cycles} sculpt cycles, {side**2} vertices, median ms " +
          ", ".join(f"{key} {statistics.median(values):.1f}" for key, values in
                    [('stroke', strokes), ('visibility', visibility), ('redo', redos),
                     ('save', saves), ('open', loads)]))


if __name__ == '__main__':
    run(*(map(int, sys.argv[sys.argv.index('--') + 1:]) if '--' in sys.argv else ()))
