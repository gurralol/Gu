# SPDX-License-Identifier: GPL-2.0-or-later
"""Measure Gu's native brushes with explicit dabs. See CLAY_BENCHMARK.md."""
import argparse
import csv
import json
from pathlib import Path
import statistics
import sys
import time
import zipfile

import bpy
import numpy as np
from bpy_extras.view3d_utils import location_3d_to_region_2d
from mathutils import Vector

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "tests/python/sculpt_paint"))
import clay_compare
from bl_ui.sculpt_preset_settings import values
from clay_metrics import measure
from clay_report import write_report
from clay_strokes import cases

GU = "blendphys_sculpt.blend"
BRUSHES = {
    "Gu Clay": (GU, "Clay"),
    "Gu Clay Buildup": (GU, "Clay Buildup"),
    "Gu Soft Clay": (GU, "Soft Clay"),
    "Gu Crisp Strips": (GU, "Crisp Strips"),
    "Essentials Clay": (clay_compare.ESSENTIALS, "Clay"),
    "Essentials Clay Strips": (clay_compare.ESSENTIALS, "Clay Strips"),
}


def dump(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n", encoding="utf-8")


def settings(brush):
    data = values(brush)
    data.update(brush_type=brush.sculpt_brush_type, use_offset_pressure=brush.use_offset_pressure,
                asset=Path(brush.library.filepath).name + "/Brush/" + brush.name,
                texture=brush.texture.name if brush.texture else None)
    for name in ("curve_distance_falloff", "curve_strength", "curve_size"):
        mapping = getattr(brush, name)
        if mapping:
            data[name] = [[*p.location, p.handle_type] for p in mapping.curves[0].points]
    return data


def write_obj(path, grids):
    n = len(grids[0])
    with path.open("w", encoding="utf-8") as file:
        for sheet, grid in enumerate(grids):
            np.savetxt(file, grid.reshape(-1, 3), fmt="v %.9g %.9g %.9g")
            for row in range(n - 1):
                for col in range(n - 1):
                    i = sheet * n * n + row * n + col + 1
                    file.write(f"f {i} {i+1} {i+n+1} {i+n}\n")


def capture_kit(folder, n, radius):
    template = []
    for app, brush, gu in (("Nomad Sculpt", "Clay", "Gu Clay"), ("ZBrush", "Clay", "Gu Clay"),
                           ("ZBrush", "ClayBuildup", "Gu Clay Buildup")):
        template.append(dict(app=app, version="", brush=brush, gu_brush=gu, case="single",
                             surface="flat", mode="factory", settings="", untouched=f"{app}-clean.obj",
                             obj=f"{app}-{brush}-single.obj"))
    dump(folder / "captures.example.json", dict(n=n, radius=radius, captures=template))
    # Include only synthetic single-sheet grids. Keep character studies local.
    with zipfile.ZipFile(folder / "capture-kit.zip", "x", zipfile.ZIP_DEFLATED) as kit:
        for surface in ("flat", "relief", "sphere", "cylinder", "step", "noisy", "uneven"):
            name = f"fixtures/{surface}.obj"
            kit.write(folder / name, name)
        for name in ("captures.example.json", "strokes.json", "baseline.json"):
            kit.write(folder / name, name)
        kit.write(folder / "geometry.csv", "clay_baseline.csv")
        for name in ("CLAY_BENCHMARK.md", "clay_reference.py", "clay_metrics.py"):
            kit.write(HERE / name, name)


def shade(path, basis, result):
    # A common light on the actual resulting surface, no per-image normalization.
    n = len(basis)
    dy, dx = np.gradient(result[:, :, 2], basis[:, 0, 1], basis[0, :, 0])
    diffuse = np.clip((.78 + .48 * dx - .40 * dy) / np.sqrt(1 + dx * dx + dy * dy), 0, 1)
    rgb = (.12 + .85 * diffuse[:, :, None]) * np.array([1., .815, .664])
    image = bpy.data.images.new("Clay relief", n, n)
    image.colorspace_settings.name = 'Non-Color'
    image.pixels.foreach_set(np.dstack((rgb, np.ones_like(dx))).astype(np.float32).ravel())
    image.filepath_raw = str(path)
    image.file_format = 'PNG'
    image.save()
    bpy.data.images.remove(image)


def replay(label, gesture, n, radius, metadata):
    library, name = BRUSHES[label]
    mesh, basis, brush, ctx = clay_compare.setup(name, gesture["surface"], n, library=library)
    if label not in metadata:
        metadata[label] = settings(brush)
    # Use coordinates from the active mesh to check the ordering of joined sheets.
    before = np.empty((len(mesh.vertices), 3), np.float32)
    mesh.vertices.foreach_get('co', before.ravel())
    grids = before.reshape(-1, n, n, 3)
    np.testing.assert_array_equal(grids[0], basis)
    if gesture["surface"].startswith("thin"):
        distance = 1. if gesture["surface"] == "thin_far" else .04
        assert len(grids) == 2 and np.allclose(grids[1, :, :, 2], -distance)
    with bpy.context.temp_override(**ctx):
        view = bpy.context.region_data
        matrix = bpy.context.object.matrix_world

        def project(x, y):
            return location_3d_to_region_2d(ctx["region"], view, matrix @ Vector((x, y, 0)))

        brush.use_unified_size = False
        brush.size = round(2 * (project(radius, 0) - project(0, 0)).length)
        elapsed = 0.
        for points in gesture["strokes"]:
            dabs = []
            for x, y, p, seconds in points:
                mouse = project(x, y)
                dabs.append(dict(name="dab", mouse=mouse, mouse_event=mouse, location=(x, y, 0),
                                 pressure=p, size=brush.size, is_start=not dabs, time=seconds,
                                 x_tilt=0., y_tilt=0.))
            start = time.perf_counter()
            status = bpy.ops.sculpt.brush_stroke(stroke=dabs, override_location=True,
                                                 mode='INVERT' if gesture["invert"] else 'NORMAL')
            elapsed += time.perf_counter() - start
            if status != {'FINISHED'}:
                raise RuntimeError(f"{label} stroke failed: {status}")
    after = np.empty_like(grids)
    mesh.vertices.foreach_get('co', after.ravel())
    if not np.isfinite(after).all() or np.array_equal(after[0], basis):
        raise RuntimeError(f"{label} missing or invalid deformation on {gesture['surface']}")
    metrics = measure(basis, after[0], radius)
    if len(grids) == 2:
        metrics["back_max"] = float(np.linalg.norm(after[1] - grids[1], axis=-1).max())
    return grids, after[0], metrics, brush.size, elapsed * 1000


def sweep(path):
    """Vary one input at a time around the standard baseline."""
    metadata, rows = {}, []
    for label in ("Gu Clay", "Gu Clay Buildup"):
        for n, radius, spacing in ((193, .32, 4), (385, .32, 4), (193, .16, 4),
                                   (193, .48, 4), (193, .32, 2), (193, .32, 8)):
            gestures = cases(radius, spacing)
            for case in ("single", "light", "reverse", "relief", "thin", "thin_reversed", "thin_far"):
                gesture = dict(gestures["thin"], surface=case) if case.startswith("thin") else gestures[case]
                _, _, metrics, size, _ = replay(label, gesture, n, radius, metadata)
                rows.append(dict(brush=label, case=case, n=n, radius=radius, spacing=spacing,
                                 size_px=size, **metrics))
    with path.open("x", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=rows[-1].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def benchmark(folder, args):
    n, radius = args.n, args.radius
    folder.mkdir(parents=True, exist_ok=False)
    (folder / "fixtures").mkdir()
    (folder / "images").mkdir()
    (folder / "geometry").mkdir()
    metadata, runs = {}, []
    gestures = cases(radius, args.spacing)
    dump(folder / "strokes.json", gestures)
    for index, label in enumerate(BRUSHES):
        for case, gesture in gestures.items():
            samples = [replay(label, gesture, n, radius, metadata) for _ in range(args.repeats)]
            # Keep the actual run nearest the median volume for the image, section and scores.
            grids, result, metrics, size, _ = sorted(samples, key=lambda s: s[2]["volume"])[len(samples) // 2]
            basis = grids[0]
            surface = gesture["surface"]
            obj = folder / "fixtures" / f"{surface}.obj"
            if not obj.exists():
                write_obj(obj, grids)
            image = f"images/{index}-{case}.png"
            shade(folder / image, basis, result)
            geometry = f"geometry/{index}-{case}.npz"
            np.savez_compressed(folder / geometry, result=result)
            profile = result[:, n // 2, 2] - basis[:, n // 2, 2]
            runs.append(dict(brush=label, case=case, surface=surface, image=image, geometry=geometry, size_px=size,
                             profile=profile.tolist(), metrics=metrics,
                             milliseconds=statistics.median(s[-1] for s in samples),
                             trials=[s[2] for s in samples] if len(samples) > 1 else []))
            if case in {"single", "reverse", "scrub", "thin"}:
                print(label, case, metrics, flush=True)
    data = dict(build=f"{bpy.app.version_string} / {bpy.app.build_hash.decode()}",
                n=n, radius=radius, spacing=args.spacing, repeats=args.repeats, brushes=metadata, runs=runs)
    dump(folder / "baseline.json", data)
    with (folder / "geometry.csv").open("w", newline="", encoding="utf-8") as file:
        fields = ["brush", "case", "surface", *runs[0]["metrics"], "back_max"]
        writer = csv.DictWriter(file, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for row in runs:
            writer.writerow(dict(brush=row["brush"], case=row["case"], surface=row["surface"],
                                 **{k: f"{v:.7g}" for k, v in row["metrics"].items()}))
    capture_kit(folder, n, radius)
    write_report(folder, data)
    if args.sweep:
        sweep(folder / "sweep.csv")
    if args.studies:
        from clay_studies import run_studies
        dump(folder / "studies.json", run_studies(args.studies, folder / "fixtures"))
    print(f"Recorded {len(runs)} clay cases x {args.repeats} in {folder}", flush=True)


if __name__ == "__main__":
    if not bpy.app.background:
        raise RuntimeError("Run in a separate background process with factory startup")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="Fresh output directory")
    parser.add_argument("--n", type=int, default=193)
    parser.add_argument("--radius", type=float, default=.32)
    parser.add_argument("--spacing", type=float, default=4.)
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--sweep", action="store_true", help="Also vary density, size, spacing and rear sheet")
    parser.add_argument("--studies", type=Path, help="Optional directory containing Sienna.blend and Palm.blend")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    if args.n < 33 or not args.n % 2 or args.repeats < 1:
        parser.error("Use an odd grid size of at least 33 and positive repeat count")
    if not .05 <= args.radius <= .5 or not 1 <= args.spacing <= 25:
        parser.error("Use radius 0.05–0.5 and spacing 1–25%")
    benchmark(args.folder.resolve(), args)
