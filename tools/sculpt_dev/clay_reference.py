# SPDX-License-Identifier: GPL-2.0-or-later
"""Compare external sculpt OBJ exports against a Gu clay benchmark.

Run clay_reference.py DATA_DIR CAPTURES.json [--output REPORT.json].
Example manifest (paths relative to the manifest)

    {"n": 193, "radius": 0.32, "captures": [
      {"app": "ZBrush", "version": "<version>", "brush": "ClayBuildup",
       "gu_brush": "Gu Clay Buildup", "case": "single", "surface": "flat",
       "mode": "factory", "settings": "<strength, pressure, device and replay method>",
       "obj": "stroke.obj", "untouched": "clean.obj"}
    ]}

Use the benchmark radius in fixture units. For strength_matched captures, record
the strength used to match the Gu single-pass volume. The mode records the
operator's choice. Repeat entries with distinct exports and identical metadata
to get the median and range. Errors are external minus Gu. Percentages divide
by absolute Gu values and are null within 1e-5 of zero in radius-based units.

Preserve vertex order and the untouched outer border of a single-sheet fixture.
For changed export coordinates or triangulation, supply an untouched export
from the same import and export settings. No mirroring, reindexing or remeshing.
On a flat grid a mirror cannot be distinguished from flipping the surface over.
"""

import argparse
import json
from pathlib import Path

import numpy as np

if __package__:
    from .clay_metrics import measure
else:
    from clay_metrics import measure


FIELDS = ("app", "version", "brush", "gu_brush", "case", "surface", "mode", "settings")


def read_grid(path, n):
    """Validate row-major grid cells, ignoring face order, UVs and winding."""
    vertices = []
    cells = bytearray((n - 1) ** 2)
    with path.open(encoding="utf-8-sig") as file:
        for line_num, line in enumerate(file, 1):
            fields = line.partition("#")[0].split()
            if not fields or fields[0] not in {"v", "f"}:
                continue
            try:
                if fields[0] == "v":
                    x, y, z = map(float, fields[1:4])
                    vertices.append((x, y, z))
                    continue
                indices = [int(token.partition("/")[0]) for token in fields[1:]]
                if len(indices) not in {3, 4} or 0 in indices:
                    raise ValueError("expected indexed triangles or quads")
                indices = [i - 1 if i > 0 else len(vertices) + i for i in indices]
                rows, cols = zip(*(divmod(i, n) for i in indices))
                row, col = min(rows), min(cols)
                if (row < 0 or max(rows) >= n or max(rows) != row + 1 or max(cols) != col + 1
                        or len(set(indices)) != len(indices)):
                    raise ValueError("face crosses grid cells or vertex order changed")
                # Track the missing corner of each triangle. A complete cell
                # has two opposite missing corners (bits 0+3 or 1+2) or a quad.
                corners = [2 * (r - row) + c - col for r, c in zip(rows, cols)]
                if len(corners) == 4 and corners[0] + corners[2] != 3:
                    raise ValueError("crossed quad")
                bit = 16 if len(corners) == 4 else 1 << (6 - sum(corners))
                cell = row * (n - 1) + col
                if cells[cell] & bit:
                    raise ValueError("duplicate face")
                cells[cell] |= bit
            except ValueError as exc:
                raise ValueError(f"{path}:{line_num} {exc}") from exc
    vertices = np.asarray(vertices)
    if len(vertices) != n * n or not np.isfinite(vertices).all():
        raise ValueError(f"{path} expected {n * n} finite vertices in the original order")
    if any(cell not in (6, 9, 16) for cell in cells):
        raise ValueError(f"{path} incomplete or overlapping grid faces")
    return vertices.reshape(n, n, 3), cells


def align(basis, clean, sculpt, radius):
    """Fit one proper similarity to the clean export only. Transform deltas."""
    tolerance = radius * 1e-4
    if clean is basis:
        result = sculpt
    else:
        x = clean.reshape(-1, 3)
        y = basis.reshape(-1, 3)
        x = x - x.mean(axis=0)
        y = y - y.mean(axis=0)
        u, s, vt = np.linalg.svd(x.T @ y)
        if s[1] == 0:
            raise ValueError("degenerate untouched export")
        if np.linalg.det(u @ vt) < 0:
            u[:, -1] *= -1
        transform = (u @ vt) * np.sqrt((y * y).sum() / (x * x).sum())
        if np.max(np.linalg.norm(x @ transform - y, axis=1)) > tolerance:
            raise ValueError("untouched export does not match fixture by rotation and uniform scale")
        result = basis + (sculpt - clean) @ transform
    movement = np.linalg.norm(result - basis, axis=-1)
    if max(movement[[0, -1]].max(), movement[:, [0, -1]].max()) > tolerance:
        raise ValueError("moved border, check export scale, axes, vertex order and untouched OBJ")
    if movement.max() <= tolerance:
        raise ValueError("no measurable stroke compared to the untouched surface")
    return result


def summarize(samples, gu, radius):
    metrics = {}
    units = {"volume": radius ** 3, "shoulder_slope": 1., "center_per_radius": 1., "volume_per_radius_cubed": 1.}
    for name in samples[0]:
        values = [sample[name] for sample in samples]
        reference = gu[name]
        if not np.isfinite([*values, reference]).all():
            raise ValueError(f"nonfinite metric {name}")
        median = float(np.median(values))
        error = median - reference
        percent = None if abs(reference) <= units.get(name, radius) * 1e-5 else 100 * error / abs(reference)
        metrics[name] = dict(gu=reference, median=median, min=min(values), max=max(values),
                             error=error, error_percent=percent)
    return metrics


def compare(directory, manifest):
    data = json.loads((directory / "baseline.json").read_text(encoding="utf-8"))
    captures = json.loads(manifest.read_text(encoding="utf-8"))
    n, radius = data["n"], data["radius"]
    if not isinstance(n, int) or n < 3 or not n % 2 or not np.isfinite(radius) or radius <= 0:
        raise ValueError("invalid baseline n or radius")
    if not isinstance(captures, dict):
        raise ValueError("the manifest must be a JSON object with a captures list")
    if captures.get("n", n) != n or not np.isclose(captures.get("radius", radius), radius, atol=0, rtol=1e-6):
        raise ValueError("capture n or radius differs from baseline")
    if not isinstance(captures["captures"], list) or not captures["captures"]:
        raise ValueError("expected a nonempty captures list")
    baseline = {}
    for run in data["runs"]:
        key = (run["brush"], run["case"], run["surface"])
        if key in baseline:
            raise ValueError(f"ambiguous baseline for {key}")
        baseline[key] = run["metrics"]

    groups = {}
    fixtures = {}
    for index, capture in enumerate(captures["captures"], 1):
        if not isinstance(capture, dict):
            raise ValueError(f"capture {index} must be a JSON object")
        for field in (*FIELDS, "obj"):
            if not isinstance(capture.get(field), str) or not capture[field].strip():
                raise ValueError(f"capture {index} needs {field}")
        if capture["mode"] not in {"factory", "strength_matched"}:
            raise ValueError("mode must be factory or strength_matched")
        surface = capture["surface"]
        if surface == "thin":
            raise ValueError("thin uses two sheets and is excluded from external OBJ comparisons")
        key = (capture["gu_brush"], capture["case"], surface)
        if key not in baseline:
            raise ValueError(f"no Gu baseline for {key}")
        if surface not in fixtures:
            fixtures[surface] = read_grid(directory / "fixtures" / f"{surface}.obj", n)
        basis, topology = fixtures[surface]
        clean = basis
        if "untouched" in capture:
            clean, topology = read_grid(manifest.parent / capture["untouched"], n)
        obj = (manifest.parent / capture["obj"]).resolve()
        sculpt, faces = read_grid(obj, n)
        if topology != faces:
            raise ValueError(f"{obj} topology differs from the clean mesh")
        try:
            result = align(basis, clean, sculpt, radius)
        except ValueError as exc:
            raise ValueError(f"{obj} {exc}") from exc
        metadata = tuple(capture[field] for field in FIELDS)
        samples = groups.setdefault(metadata, {})
        if obj in samples:
            raise ValueError(f"{obj} duplicate capture in group")
        samples[obj] = measure(basis, result, radius)

    comparisons = []
    for metadata, samples in groups.items():
        entry = dict(zip(FIELDS, metadata))
        gu = baseline[entry["gu_brush"], entry["case"], entry["surface"]]
        entry.update(repeats=len(samples), files=[str(path) for path in samples],
                     metrics=summarize(list(samples.values()), gu, radius))
        comparisons.append(entry)
    return dict(n=n, radius=radius, comparisons=comparisons)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("directory", type=Path)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        report = json.dumps(compare(args.directory, args.manifest), allow_nan=False, indent=2)
        if args.output:
            args.output.write_text(report + "\n", encoding="utf-8")
        else:
            print(report)
    except (OSError, ValueError, KeyError, TypeError, np.linalg.LinAlgError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
