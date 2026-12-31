# SPDX-License-Identifier: GPL-2.0-or-later
"""Run a projected steel paint/undo soak in background Blender with -- 1800 <new.jsonl>."""
import json
from pathlib import Path
import sys
import tempfile
from time import perf_counter, sleep
from unittest.mock import patch

import bpy
import numpy as np
from bl_operators import material_anchors, material_eval, paint_export

sys.path.insert(0, str(Path(__file__).parent))
from steel_test import view, stack, activate, samples, paint, scratch


def exercise(project, check_failure):
    bpy.ops.wm.open_mainfile(filepath=project, load_ui=False)
    assert not material_anchors._jobs.pending and not material_eval.preview_cache.cpu.used
    with bpy.context.temp_override(**view()):
        bpy.ops.view3d.view_axis(type='FRONT')
        bpy.ops.view3d.view_selected()
    bpy.ops.paint.texture_paint_toggle()
    bpy.ops.material.paint_stack_select()
    ctx = view()
    activate(ctx, 'Gouache').use_alpha = True
    region = ctx['region']
    events = samples(lambda x, y: (region.width*x, region.height*y), 'line', 96)
    bpy.ops.ed.undo_push(message="Steel")
    for step in range(10):
        paint(view(), events)
        painted = scratch()
        assert np.count_nonzero(painted) > 40
        material_anchors.flush()
        material_eval.evaluate(stack(), 'roughness', quality='PREVIEW', mip=1)
        if step == 0 and check_failure:
            with tempfile.TemporaryDirectory() as output:
                with patch.object(paint_export, "save_exr", side_effect=OSError("Interrupted write")):
                    try:
                        paint_export.export_maps(stack().id_data, output)
                    except OSError as error:
                        assert "Interrupted write" in str(error)
                    else:
                        raise AssertionError("Expected an interrupted export")
            np.testing.assert_array_equal(painted, scratch())
        assert bpy.ops.ed.undo() == {'FINISHED'}
        assert not scratch().any()
        material_anchors.flush()
        assert not material_anchors._jobs.pending
        yield


def main(seconds, log):
    stack().resolution = 256
    assert bpy.ops.material.apply_steel() == {'FINISHED'}
    material_anchors.flush()
    with tempfile.TemporaryDirectory() as folder, log.open("x", encoding='utf-8') as file:
        projects = [str(Path(folder) / f"soak-{number}.blend") for number in range(2)]
        for project in projects:
            bpy.ops.wm.save_as_mainfile(filepath=project)
        count = 0
        baseline = None
        start = perf_counter()
        while count < 100 or perf_counter()-start < seconds:
            project = projects[(count // 10) % 2]
            for _ in exercise(project, count % 100 == 0):
                count += 1
                if seconds > 60:
                    sleep(.45)
            rss = Path("/proc/self/status")
            kib = int(rss.read_text().split("VmRSS:")[1].split()[0]) if rss.is_file() else None
            line = dict(elapsed=perf_counter()-start, paint_undos=count, reloads=count//10,
                        images=len(bpy.data.images), jobs=len(material_anchors._jobs.pending),
                        cache_bytes=material_eval.preview_cache.cpu.used, rss_kib=kib)
            print(json.dumps(line), file=file, flush=True)
            if baseline is None:
                baseline = line['images']
            assert line['images'] == baseline and not line['jobs'] and not line['cache_bytes'], line
        print("PASS endurance", line)


if __name__ == "__main__":
    main(float(sys.argv[-2]), Path(sys.argv[-1]))
