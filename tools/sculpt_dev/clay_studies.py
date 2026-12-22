# SPDX-License-Identifier: GPL-2.0-or-later
"""Replay Gu clay on flattened gallery meshes in a dedicated background process."""

import math
from pathlib import Path
import sys

import bpy
from bpy_extras.view3d_utils import location_3d_to_region_2d
from mathutils import Quaternion, Vector
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests/python/sculpt_paint"))
from native_sculpt import activate, positions, set_view3d_context_override


def _replay(basis, faces, brush_name, start, end, radius):
    # Discard the source scene and give each brush a fresh, layer-free mesh.
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.ed.undo_push(message="Clay study")
    mesh = bpy.data.meshes.new("Study")
    mesh.from_pydata(basis.tolist(), [], faces)
    mesh.update()
    obj = bpy.data.objects.new("Study", mesh)
    bpy.context.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    ctx = bpy.context.copy()
    set_view3d_context_override(ctx)
    view = ctx["area"].spaces.active.region_3d
    obj.rotation_mode = 'QUATERNION'
    obj.rotation_quaternion = view.view_rotation @ Quaternion((1, 0, 0), -math.pi / 2)
    obj.use_mesh_mirror_x = False
    bpy.context.view_layer.update()
    bpy.ops.sculpt.sculptmode_toggle()
    brush = activate(brush_name)
    brush.use_unified_size = False

    def project(p):
        return location_3d_to_region_2d(ctx["region"], view, obj.matrix_world @ Vector(p))

    brush.size = round(2 * (project(Vector(start) + Vector((radius, 0, 0))) - project(start)).length)
    steps = round((Vector(end) - Vector(start)).length / (radius * brush.spacing / 50))
    dabs = []
    for i, point in enumerate(np.linspace(start, end, steps + 1)):
        mouse = project(point)
        dabs.append(dict(name="dab", mouse=mouse, mouse_event=mouse, location=point,
                         pressure=.25 + .75 * i / steps, size=brush.size, time=i / 120,
                         x_tilt=0., y_tilt=0., is_start=i == 0))
    # The input line is a projection guide. Gu ray casts against the evolving surface.
    with bpy.context.temp_override(**ctx):
        status = bpy.ops.sculpt.brush_stroke(stroke=dabs, override_location=True)
    distance = np.linalg.norm(positions(mesh) - basis, axis=1)
    if status != {'FINISHED'} or not np.isfinite(distance).all() or not distance.any():
        raise RuntimeError(f"{brush_name} failed to produce a finite study stroke")
    return dict(brush="Gu " + brush_name, strength=brush.strength, spacing=brush.spacing,
                diameter_px=brush.size, dabs=len(dabs), peak=float(distance.max()),
                points_moved=int(np.count_nonzero(distance)))


def run_studies(source: Path, output: Path):
    """Write untouched local OBJ fixtures and return JSON-compatible stroke summaries."""
    if not bpy.app.background or output.resolve() == source.resolve():
        raise ValueError("Use a separate output directory and background Blender")
    output.mkdir(parents=True, exist_ok=True)
    result = {}
    for name, start, end, radius in (
        ("Sienna", (.32, -.75, -.04), (.55, -.75, .08), .13),
        ("Palm", (-.22, -.22, -.72), (-.38, -.22, -.31), .16),
    ):
        path = source / f"{name}.blend"
        status = bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)
        obj = bpy.context.object
        if status != {'FINISHED'} or not obj or obj.type != 'MESH':
            raise RuntimeError(f"Expected an active body mesh in {path.name}")
        mesh = obj.data
        basis = positions(mesh)
        faces = [tuple(face.vertices) for face in mesh.polygons]
        with (output / f"{name}.obj").open("x", encoding="ascii") as file:
            np.savetxt(file, basis, fmt="v %.9g %.9g %.9g")
            for face in faces:
                file.write("f " + " ".join(str(i + 1) for i in face) + "\n")
        runs = [_replay(basis, faces, brush, start, end, radius) for brush in ("Clay", "Clay Buildup")]
        result[name] = dict(vertices=len(basis), faces=len(faces), start=start, end=end,
                            radius=radius, pressure=[.25, 1.], hz=120, runs=runs)
    return result
