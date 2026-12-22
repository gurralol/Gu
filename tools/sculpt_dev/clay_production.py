# SPDX-License-Identifier: GPL-2.0-or-later
"""Check layered gallery projects in background Gu.

Run with an isolated BLENDER_USER_RESOURCES directory and
-b --factory-startup --offline-mode --disable-autoexec -noaudio -t 4 --python-exit-code 1
-P tools/sculpt_dev/clay_production.py -- "Sculpt Gallery" NEW_OUTPUT_DIRECTORY
"""
import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import sys
from time import perf_counter

import bpy
from bpy_extras.view3d_utils import location_3d_to_region_2d
from mathutils import Quaternion, Vector
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests/python/sculpt_paint"))
from native_sculpt import activate, positions, set_view3d_context_override

STACK = "_bp_sculpt_layers"
# Projection guides in the local coordinates used to build the gallery.
STUDIES = {
    "Sunstone": ((.31, -.75, -.175), (.50, -.75, -.12), .13),
    "Sienna": ((.32, -.75, -.04), (.55, -.75, .08), .13),
    "Palm": ((-.22, -.22, -.72), (-.38, -.22, -.31), .16),
}


def load(path):
    assert bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False) == {'FINISHED'}
    assert bpy.ops.ed.undo_push(message="Gallery project") == {'FINISHED'}
    obj = bpy.context.object
    assert obj.type == 'MESH' and obj.mode == 'OBJECT' and STACK in obj.data, path
    return obj


def layer_snapshot(mesh, count):
    # Older gallery stacks acquire a topology key on first edit. Compare the
    # original channels themselves, including indices, offsets and metadata.
    stack = mesh[STACK]
    layers = []
    for index in list(stack["order"])[:count]:
        item = stack[f"layer_{index}"]
        fields = {key: sha256(value).hexdigest() if hasattr(value, "typecode") else value
                  for key, value in item.items()}
        layers.append((index, fields))
    return sha256(stack["basis"]).hexdigest(), layers


def paint_snapshot(obj):
    paint = []
    if obj.active_material:
        for layer in obj.active_material.paint_stack.layers:
            image = layer.coverage
            assert image and image.packed_file, layer.name
            pixels = np.empty(len(image.pixels), np.float32)
            image.pixels.foreach_get(pixels)
            assert np.isfinite(pixels).all() and pixels.size, image.name
            paint.append(dict(name=layer.name, color=tuple(layer.color), opacity=layer.opacity,
                              coverage=image.name, packed_sha256=sha256(image.packed_file.data).hexdigest(),
                              pixels_sha256=sha256(pixels).hexdigest()))
    uv = {}
    for layer in obj.data.uv_layers:
        coords = np.empty(len(layer.uv) * 2, np.float32)
        layer.uv.foreach_get("vector", coords)
        uv[layer.name] = sha256(coords).hexdigest()
    return paint, uv


def other_layers(obj):
    return {o.name: layer_snapshot(o.data, len(o.data[STACK]["order"]))
            for o in bpy.data.objects if o != obj and o.type == 'MESH' and STACK in o.data}


def check_mesh(expected):
    np.testing.assert_allclose(positions(bpy.context.object.data), expected, atol=1e-6, rtol=0)


def stroke(name, start, end, radius):
    obj = bpy.context.object
    layer = obj.data[STACK]["active"]
    brush = activate(name)
    assert Path(brush.library.filepath).name == "blendphys_sculpt.blend"
    assert brush.use_pressure_size and brush.use_pressure_strength
    assert brush.sculpt_settings.clay_stroke_limit == 0
    if name == "Clay Buildup":
        assert brush.sculpt_settings.use_clay_initial_dab
    brush.use_unified_size = False
    ctx = bpy.context.copy()
    set_view3d_context_override(ctx)
    view = ctx["area"].spaces.active.region_3d

    def project(p):
        return location_3d_to_region_2d(ctx["region"], view, obj.matrix_world @ Vector(p))

    brush.size = round(2 * (project(Vector(start) + Vector((radius, 0, 0))) - project(start)).length)
    steps = round((Vector(end) - Vector(start)).length / (radius * brush.spacing / 50))
    dabs = []
    for i, point in enumerate(np.linspace(start, end, steps + 1)):
        mouse = project(point)
        dabs.append(dict(name="dab", mouse=mouse, mouse_event=mouse, location=point, size=brush.size,
                         pressure=.25 + .75 * i / steps, time=i / 120, x_tilt=0., y_tilt=0., is_start=i == 0))
    result = dict(brush="Gu " + name, layer=layer, strength=brush.strength, spacing=brush.spacing,
                  diameter_px=brush.size, dabs=len(dabs))
    before = positions(obj.data)
    with bpy.context.temp_override(area=ctx["area"], region=ctx["region"]):
        start_time = perf_counter()
        # Native stroke undo and ray casting against the live, layered surface.
        assert bpy.ops.sculpt.brush_stroke('EXEC_DEFAULT', True, stroke=dabs,
                                           override_location=True) == {'FINISHED'}
        result["stroke_ms"] = round((perf_counter() - start_time) * 1000, 2)
        after = positions(obj.data)
        distance = np.linalg.norm(after - before, axis=1)
        assert np.isfinite(distance).all() and distance.max() > 1e-5, name
        result.update(peak=float(distance.max()), points_moved=int(np.count_nonzero(distance)))
        assert bpy.ops.ed.undo() == {'FINISHED'}
        assert bpy.context.object.data[STACK]["active"] == layer
        check_mesh(before)
        assert bpy.ops.ed.redo() == {'FINISHED'}
        assert bpy.context.object.data[STACK]["active"] == layer
        check_mesh(after)
    return result, after


def toggle(layer, expected):
    assert bpy.ops.sculpt.layer_edit(action='VISIBILITY', layer=layer) == {'FINISHED'}
    check_mesh(expected)


def study(path, output):
    start_time = perf_counter()
    source_hash = sha256(path.read_bytes()).hexdigest()
    obj = load(path)
    target = obj.name
    mesh = obj.data
    count = len(mesh[STACK]["order"])
    assert count > 0
    initial = layer_snapshot(mesh, count)
    others = other_layers(obj)
    paint, uv = paint_snapshot(obj)
    assert len(paint) == {"Sunstone": 3, "Sienna": 4, "Palm": 0}[path.stem]
    start, end, radius = STUDIES[path.stem]
    result = dict(source_sha256=source_hash, object=target, vertices=len(mesh.vertices),
                  original_layers=count, other_layers={k: len(v[1]) for k, v in others.items()},
                  paint=paint, uv_sha256=uv, start=start, end=end, radius=radius,
                  mirror_x=obj.use_mesh_mirror_x, runs=[])
    surfaces = [positions(mesh)]
    transform = obj.matrix_world.copy()
    rotation_mode = obj.rotation_mode
    ctx = bpy.context.copy()
    set_view3d_context_override(ctx)
    obj.rotation_mode = 'QUATERNION'
    view = ctx["area"].spaces.active.region_3d
    obj.rotation_quaternion = view.view_rotation @ Quaternion((1, 0, 0), -math.pi / 2)
    bpy.context.view_layer.update()
    assert bpy.ops.sculpt.sculptmode_toggle() == {'FINISHED'}
    for name in ("Clay", "Clay Buildup"):
        # Give layer creation its own undo step. The stroke must undo on an intact layer.
        assert bpy.ops.sculpt.layer_edit('EXEC_DEFAULT', True, action='ADD', name="Gu " + name) == {'FINISHED'}
        check_mesh(surfaces[-1])
        run, after = stroke(name, start, end, radius)
        layer = run["layer"]
        toggle(layer, surfaces[-1])
        toggle(layer, after)
        item = bpy.context.object.data[STACK][f"layer_{layer}"]
        assert item["name"] == run["brush"] and len(item["indices"]) == run["points_moved"]
        surfaces.append(after)
        result["runs"].append(run)
    assert bpy.ops.sculpt.sculptmode_toggle() == {'FINISHED'}
    obj = bpy.context.object
    obj.rotation_mode = rotation_mode
    obj.matrix_world = transform
    bpy.context.view_layer.update()
    assert len(obj.data[STACK]["order"]) == count + 2
    assert layer_snapshot(obj.data, count) == initial and other_layers(obj) == others
    assert paint_snapshot(obj) == (paint, uv)
    expected = layer_snapshot(obj.data, count + 2)
    # Recombining sparse float offsets may round a few coordinates. Saving and
    # reopening that composite must preserve every coordinate exactly.
    composite = positions(obj.data)
    check_mesh(surfaces[-1])
    result["recomposition_max_abs"] = float(np.max(np.abs(composite - surfaces[-1])))
    scratch = output / f"{path.stem}-clay.blend"
    assert bpy.ops.wm.save_as_mainfile(filepath=str(scratch), copy=True, compress=True) == {'FINISHED'}
    obj = load(scratch)
    assert obj.name == target and len(obj.data[STACK]["order"]) == count + 2
    assert obj.use_mesh_mirror_x == result["mirror_x"]
    np.testing.assert_allclose(obj.matrix_world, transform, atol=1e-6, rtol=0)
    assert layer_snapshot(obj.data, count + 2) == expected and other_layers(obj) == others
    assert paint_snapshot(obj) == (paint, uv)
    np.testing.assert_array_equal(positions(obj.data), composite)
    assert bpy.ops.sculpt.sculptmode_toggle() == {'FINISHED'}
    for i in (1, 0):
        toggle(result["runs"][i]["layer"], surfaces[i])
    for i in (0, 1):
        toggle(result["runs"][i]["layer"], surfaces[i + 1])
    assert sha256(path.read_bytes()).hexdigest() == source_hash
    result["seconds"] = round(perf_counter() - start_time, 3)
    print("PASS", path.stem, result["runs"], flush=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gallery", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    source, output = args.gallery.resolve(strict=True), args.output.resolve()
    if not bpy.app.background or output.is_relative_to(source):
        raise ValueError("Use background Gu and a new directory outside the gallery")
    output.mkdir(parents=True, exist_ok=False)
    start = perf_counter()
    library = Path(bpy.utils.system_resource('DATAFILES')) / 'assets/brushes/blendphys_sculpt.blend'
    studies = {name: study(source / f"{name}.blend", output) for name in STUDIES}
    report = dict(build=bpy.app.build_hash.decode(), version=bpy.app.version_string,
                  library_sha256=sha256(library.read_bytes()).hexdigest(),
                  pressure=[.25, 1.], hz=120, studies=studies, seconds=round(perf_counter() - start, 3),
                  passed=["undo_redo", "layer_visibility", "original_layers", "uv", "packed_paint",
                          "reloaded_positions", "reloaded_layers", "source_unchanged"])
    (output / "summary.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print("PASS layered gallery clay", report["seconds"], "seconds", flush=True)


if __name__ == "__main__":
    main()
