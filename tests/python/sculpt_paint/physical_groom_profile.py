# SPDX-License-Identifier: GPL-2.0-or-later
"""Time a single 60 Hz preview interval during a continuous Comb stroke, excluding drawing."""

from time import perf_counter

import bpy
import numpy as np


for count in (100, 1000, 10000):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    ctx = bpy.context
    ctx.scene.physics_device = 'CPU'
    data = bpy.data.hair_curves.new('Hair')
    data.add_curves([16] * count)
    p = np.zeros((count, 16, 3), np.float32)
    p[:, :, 0] = np.arange(16) * .01
    p[:, :, 1] = (np.arange(count) % 100 * .005)[:, None]
    p[:, :, 2] = (np.arange(count) // 100 * .005)[:, None]
    data.points.foreach_set('position', p.ravel())
    obj = bpy.data.objects.new('Hair', data)
    ctx.collection.objects.link(obj)
    ctx.view_layer.objects.active = obj
    obj.select_set(True)
    strand = obj.modifiers.new('Strand', 'STRAND')
    strand.use_collision = False
    bpy.ops.object.mode_set(mode='SCULPT_CURVES')
    ctx.view_layer.update()
    ops = bpy.ops.sculpt_curves
    assert ops.physical_groom_toggle() == {'FINISHED'}
    times = []
    for i in range(14):
        start = perf_counter()
        assert ops.physical_groom_step(comb_start=(.14, .02, 0), comb_end=(.14, .021, 0),
                                       radius=.03, seconds=1/60) == {'FINISHED'}
        times.append(1000 * (perf_counter() - start))
    print('timing', count, 'median and p95 (ms)', np.percentile(times[2:], [50, 95]), flush=True)
    ops.physical_groom_step(release=True)
    ops.physical_groom_cancel()
