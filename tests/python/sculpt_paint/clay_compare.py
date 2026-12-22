# SPDX-FileCopyrightText: 2026 Blender Authors
# SPDX-License-Identifier: GPL-2.0-or-later
"""Run blender -b --factory-startup -noaudio -P clay_compare.py -- OUTPUT_DIR [brush ...].

Replay explicit dabs. The modal event sampler needs a separate UI test.
"""
import json
import statistics
import sys
import time
from pathlib import Path

import bpy
import numpy as np
from bpy_extras.view3d_utils import location_3d_to_region_2d
from mathutils import Vector

sys.path.append(str(Path(__file__).parent))
from modules.test_helpers import set_view3d_context_override


ESSENTIALS = "essentials_brushes-mesh_sculpt.blend"


def rear_surface(xyz, surface):
    rear = xyz.copy()
    rear[:, :, 2] -= 1. if surface == 'thin_far' else .04
    if surface == 'thin_sloped':
        # Tilt the nearby sheet across the stroke without intersecting the front.
        rear[:, :, 2] += .03 * np.tanh(12 * xyz[:, :, 1])
    return rear


def setup(name, surface, n, *, library=ESSENTIALS):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.ed.undo_push()
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=n - 1, y_subdivisions=n - 1, size=4)
    obj = bpy.context.object
    obj.use_mesh_mirror_x = False
    mesh = obj.data
    xyz = np.empty((n, n, 3), dtype=np.float32)
    mesh.vertices.foreach_get("co", xyz.ravel())
    x, y, z = xyz.transpose(2, 0, 1)
    if surface == 'uneven':
        x[:] += 0.15 * np.sin(4 * x)
    if surface == 'sphere':
        z[:] = np.sqrt(9 - x * x - y * y) - 3
    if surface == 'relief':
        z[:] = 0.085 * (np.exp(-100 * (x + .4)**2) - np.exp(-100 * (x - .4)**2))
    if surface == 'cylinder':
        z[:] = np.sqrt(2.5**2 - x * x) - 2.5
    if surface == 'step':
        z[:] = .06 * np.tanh(40 * x)
    if surface == 'noisy':
        # A continuous relief so that different grid densities sample the same shape.
        z[:] = .012 * np.sin(33 * x) * np.cos(41 * y) + .007 * np.sin(47 * (x + y))
    mesh.vertices.foreach_set("co", xyz.ravel())
    if surface in {'thin', 'thin_reversed', 'thin_far', 'thin_sloped'}:
        rear = obj.copy()
        rear.data = mesh.copy()
        rear.data.vertices.foreach_set("co", rear_surface(xyz, surface).ravel())
        if surface == 'thin_reversed':
            rear.data.flip_normals()
        bpy.context.collection.objects.link(rear)
        rear.select_set(True)
        bpy.context.view_layer.update()
        bpy.ops.object.join()
        mesh = obj.data
    if surface == 'masked':
        mask = mesh.attributes.new('.sculpt_mask', 'FLOAT', 'POINT')
        mask.data.foreach_set("value", (x < 0).astype(np.float32).ravel())
    mesh.update()
    # Align local Z to the saved viewport. Background mode has no redraw to refresh its matrices.
    ctx = bpy.context.copy()
    set_view3d_context_override(ctx)
    obj.rotation_mode = 'QUATERNION'
    obj.rotation_quaternion = ctx['area'].spaces.active.region_3d.view_rotation
    bpy.context.view_layer.update()
    bpy.ops.sculpt.sculptmode_toggle()
    bpy.ops.brush.asset_activate(asset_library_type='ESSENTIALS',
                                 relative_asset_identifier=f'brushes/{library}/Brush/{name}')
    brush = bpy.context.tool_settings.sculpt.brush
    assert brush.name == name and Path(brush.library.filepath).name == library
    ctx = bpy.context.copy()
    set_view3d_context_override(ctx)
    return mesh, xyz, brush, ctx


def run(name, surface='flat', path='cross', n=193, spacing=None, strength=None, invert=False,
        projected=False, *, library=ESSENTIALS, pressure=1., size_pressure=None, strength_pressure=None,
        stroke_limit=None, topology=None):
    mesh, xyz, brush, ctx = setup(name, surface, n, library=library)
    if projected:
        brush.falloff_shape = 'PROJECTED'
    if strength is not None:
        brush.strength = strength
    if spacing is not None:
        brush.spacing = spacing
    if size_pressure is not None:
        brush.use_pressure_size = size_pressure
    if strength_pressure is not None:
        brush.use_pressure_strength = strength_pressure
    if stroke_limit is not None:
        brush.sculpt_settings.clay_stroke_limit = stroke_limit
    if topology is not None:
        brush.mesh_automasking_settings.use_automasking_topology = topology
    with bpy.context.temp_override(**ctx):
        view = bpy.context.region_data
        matrix = bpy.context.object.matrix_world

        def project(p):
            return location_3d_to_region_2d(ctx['region'], view, matrix @ Vector((*p, 0)))

        radius = .32
        brush.use_unified_size = False
        brush.size = round(2 * (project((radius, 0)) - project((0, 0))).length)
        lines = [[(-1.2, 0), (1.2, 0)]]
        if path == 'enter':
            lines = [[(-2.1, 0), (1.2, 0)]]
        elif path == 'mirror':
            bpy.context.object.use_mesh_mirror_x = True
            lines = [[(.8, -1), (.8, 1)]]
        elif path == 'preview':
            lines = [[(-1.3, -.65), (-.75, -.64), (-.34, -.45), (.27, .45), (.7, .64), (1.3, .65)]]
        elif path == 'cross':
            lines += [[(0, -1.2), (0, 1.2)]]
        elif path == 'parallel':
            lines += [[(-1.2, .24), (1.2, .24)]]
        elif path in {'reverse', 'light_return'}:
            lines[0].append((-1.2, 0))
        elif path in {'scrub', 'seam'}:
            lines[0] *= 2
            if path == 'seam':
                bpy.context.object.use_mesh_mirror_y = True
                bpy.context.tool_settings.sculpt.use_symmetry_feather = True
        elif path == 'lifted':
            lines += [lines[0][::-1], lines[0]]
        elif path == 'cut':
            # Cross the first ridge with one continuous subtractive return stroke.
            lines.append([(0, -1.2), (0, 1.2), (0, -1.2)])
        elif path == 'repeat':
            lines *= 3
        elapsed = 0
        for index, line in enumerate(lines):
            points = [line[0]]
            for a, b in zip(line, line[1:]):
                count = round((Vector(b) - Vector(a)).length / (radius * brush.spacing / 50))
                points.extend(np.linspace(a, b, count + 1)[1:])
            if path == 'hold':
                points = [(-.3, 0)] * 12
            elif path == 'tap':
                points = [(-.3, 0)]
            pressures = np.full(len(points), pressure)
            if path == 'ramp':
                pressures = np.linspace(0., 1., len(points))
            elif path == 'light_return':
                pressures[len(points) // 2 + 1:] = .15
            elif path == 'swell':
                pressures = .75 - np.abs(np.linspace(-.5, .5, len(points)))
            stroke = [dict(name="dab", mouse_event=project(p), mouse=project(p), is_start=i == 0,
                           location=(*p, 0), pressure=pressures[i],
                           size=brush.size, time=i / 100, x_tilt=0., y_tilt=0.) for i, p in enumerate(points)]
            start = time.perf_counter()
            subtract = invert != (path == 'cut' and index == 1)
            status = bpy.ops.sculpt.brush_stroke(stroke=stroke, override_location=True,
                                                 mode='INVERT' if subtract else 'NORMAL')
            assert status == {'FINISHED'}, (name, surface, path, index, status)
            elapsed += time.perf_counter() - start
    result = np.empty((len(mesh.vertices), 3), dtype=np.float32)
    mesh.vertices.foreach_get('co', result.ravel())
    height = result[:n * n, 2].reshape(n, n) - xyz[:, :, 2]
    assert np.isfinite(result).all(), (name, surface, path, brush.size)
    if np.any(pressures):
        assert np.any(height), (name, surface, path, brush.size)
    area = np.gradient(xyz[:, :, 0], axis=1) * np.gradient(xyz[:, :, 1], axis=0)
    mid = n // 2
    curvature = np.diff(height, 2, axis=1)[1:-1] + np.diff(height, 2, axis=0)[:, 1:-1]
    metrics = dict(brush=name, surface=surface, path=path, spacing=brush.spacing, strength=brush.strength,
                   volume=float((height * area).sum()), peak=float(height.max()), trough=float(height.min()),
                   crossing=float(height[mid, mid]), ridge=float(height[mid, round(.4 * (n - 1))]),
                   valley=float(height[mid, round(.6 * (n - 1))]), roughness=float(np.sqrt(np.mean(curvature**2))),
                   milliseconds=elapsed * 1000)
    if surface.startswith('thin'):
        rear = rear_surface(xyz, surface)
        metrics["back_max"] = float(np.linalg.norm(result[n * n:].reshape(xyz.shape) - rear, axis=2).max())
    return metrics, height


def main(directory, *names):
    out = Path(directory)
    out.mkdir(exist_ok=True, parents=True)
    names = names or ('Clay', 'Clay Strips')
    for name in names:
        for surface, path in [('flat', p) for p in ('cross', 'parallel', 'reverse', 'repeat', 'ramp')] + [
                ('sphere', 'cross'), ('uneven', 'parallel'), ('relief', 'single')]:
            metrics, height = run(name, surface, path)
            base = out / f"{name}-{surface}-{path}"
            base.with_suffix('.json').write_text(json.dumps(metrics, indent=2))
            np.savetxt(base.with_suffix('.csv'), height[len(height) // 2])
            dy, dx = np.gradient(height * ((len(height) - 1) / 4))
            shade = (.72 - .55 * dx + .42 * dy) / np.sqrt(1 + dx * dx + dy * dy)
            image = bpy.data.images.new("Relief", len(height), len(height))
            image.pixels.foreach_set(np.stack((shade, shade, shade, np.ones_like(shade)), axis=-1).ravel())
            image.filepath_raw = str(base.with_suffix('.png'))
            image.save()
            print(metrics, flush=True)

    # Time the same number of dabs on a denser grid. Interleave brushes to limit drift.
    timings = {name: [] for name in names}
    for _ in range(5):
        for name in names:
            metrics, _ = run(name, n=513, spacing=4)
            timings[name].append(metrics['milliseconds'])
    medians = {name: statistics.median(times) for name, times in timings.items()}
    (out / 'median_ms.json').write_text(json.dumps(medians, indent=2))


if __name__ == "__main__":
    main(*sys.argv[sys.argv.index('--') + 1:])
