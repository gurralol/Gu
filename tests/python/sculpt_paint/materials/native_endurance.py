# SPDX-License-Identifier: GPL-2.0-or-later
"""Run native projected paint, evaluate, undo, redo and reopen with -- SECONDS OUT.jsonl."""
import json
from pathlib import Path
import sys
import tempfile
from time import perf_counter, sleep

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from native_brush import view, samples, activate, paint, pixels
from native_eval import evaluate


def stack():
    return bpy.context.object.active_material.native_paint


def current():
    data = stack()
    return pixels(data.entries[data.active_uid].image)


def build():
    bpy.context.object.active_material.node_tree.nodes.clear()
    stack().initialize(resolution=256)
    op = bpy.ops.paint.native_layer
    assert op(action='FILL', name='Ground', color=(.2, .4, .6, 1)) == {'FINISHED'}
    assert op(action='PAINT', name='Scratch') == {'FINISHED'}
    uid = stack().active_uid
    parent = stack().entries[stack().entries[uid].parent_uid]
    layer = stack().entries[parent.parent_uid]
    for entry in stack().entries:
        if entry.parent_uid == layer.uid and entry.role == 'roughness':
            entry.locked = False
            entry.value = (.8, .8, .8, 1)
    assert op(action='MASK', uid=layer.uid, name='Wear') == {'FINISHED'}
    stack().select(uid)


def exercise(path, expected, seconds):
    assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
    np.testing.assert_array_equal(current(), expected)
    with bpy.context.temp_override(**view()):
        bpy.ops.view3d.view_axis(type='FRONT')
        bpy.ops.view3d.view_selected()
    bpy.ops.paint.texture_paint_toggle()
    stack().select(stack().active_uid)
    ctx = view()
    activate(ctx, 'Gouache').use_alpha = True
    region = ctx['region']
    events = samples(lambda x, y: (region.width*x, region.height*y), 'line', 96)
    bpy.ops.ed.undo_push(message="Scratch")
    for step in range(10):
        paint(view(), events)
        painted = current()
        assert np.count_nonzero(painted[3::4]) > 40
        result = evaluate('roughness', 31)
        np.testing.assert_allclose(result[..., 0].ravel(), .8 * painted[3::4], atol=1e-5)
        assert bpy.ops.ed.undo() == {'FINISHED'}
        np.testing.assert_array_equal(current(), expected)
        if not step:
            assert bpy.ops.ed.redo() == {'FINISHED'}
            np.testing.assert_array_equal(current(), painted)
            assert bpy.ops.ed.undo() == {'FINISHED'}
            np.testing.assert_array_equal(current(), expected)
        if seconds > 60:
            sleep(.45)


def main(seconds, log):
    build()
    with tempfile.TemporaryDirectory() as folder, log.open("x") as stream:
        paths = [str(Path(folder) / f"native-{i}.blend") for i in range(2)]
        for path in paths:
            assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
        expected = current()
        baseline = None
        count = 0
        start = perf_counter()
        while count < 100 or perf_counter() - start < seconds:
            exercise(paths[count // 10 % 2], expected, seconds)
            count += 10
            rss = Path("/proc/self/status")
            kib = int(rss.read_text().split("VmRSS:")[1].split()[0]) if rss.is_file() else None
            line = dict(elapsed=perf_counter() - start, paint_undos=count, reloads=count // 10,
                        images=len(bpy.data.images), rss_kib=kib)
            print(json.dumps(line), file=stream, flush=True)
            if baseline is None:
                baseline = line["images"]
            assert line["images"] == baseline
        print("PASS native endurance", line)


if __name__ == '__main__':
    main(float(sys.argv[-2]), Path(sys.argv[-1]))
