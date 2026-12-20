# SPDX-FileCopyrightText: 2026 Blender Authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Run one full shot per process. See docs/plans/LIQUID_PLAN.md for usage."""

import hashlib
import json
import resource
import sys
import time

import bpy
import numpy as np


def benchmark(path, spacing, device="CPU"):
    bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
    scene = bpy.context.scene
    (pair,) = [(ob, md) for ob in scene.objects for md in ob.modifiers if md.type == 'LIQUID']
    obj, liquid = pair
    cache = scene.physics_groups[0].point_cache
    scene.frame_set(scene.physics_frame_start)
    with bpy.context.temp_override(point_cache=cache):
        if cache.is_baked:
            bpy.ops.ptcache.free_bake()
        scene.physics_device = device
        liquid.spacing = float(spacing)
        liquid.surface_detail = 'PARTICLES'
        frames = range(scene.physics_frame_start, scene.physics_frame_end + 1)
        scene.frame_set(frames.start)
        active = bpy.context.evaluated_depsgraph_get().scene_eval.physics_groups[0].active_device
        assert device == "AUTO" or active == device, (device, active)
        start = time.perf_counter()
        bpy.ops.ptcache.bake(bake=True)
        bake = time.perf_counter() - start
        assert cache.is_baked

    digest = hashlib.sha256()
    for f in frames:
        scene.frame_set(f)
        ev = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
        md = ev.modifiers[liquid.name]
        if f == frames.start:
            initial = md.particle_count
            assert initial > 0
        assert md.particle_count + md.retained_count + md.evaporated_count + md.drained_count == initial + md.emitted_count
        coords = np.empty(3 * md.particle_count, dtype=np.float32)
        ev.data.vertices.foreach_get("co", coords)
        assert np.isfinite(coords).all()
        digest.update(coords.tobytes())

    liquid.surface_detail = 'SURFACE'
    start = time.perf_counter()
    for f in frames:
        scene.frame_set(f)
        ev = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
        assert not ev.modifiers[liquid.name].particle_count or ev.data.polygons
    replay = time.perf_counter() - start
    print("liquid_shot", json.dumps(dict(
        frames=len(frames), initial=initial, spacing=spacing, requested=device, active=active,
        bake_ms=round(1000 * bake / len(frames), 3),
        surface_replay_ms=round(1000 * replay / len(frames), 3),
        peak_mib=round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1),
        trajectory=digest.hexdigest())), flush=True)


benchmark(*sys.argv[sys.argv.index("--") + 1:])
