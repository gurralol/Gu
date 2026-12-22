# SPDX-License-Identifier: GPL-2.0-or-later
"""Synthetic OBJ round trips for clay_reference.py. Requires only NumPy."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import numpy as np

if __package__:
    from . import clay_reference
    from .clay_strokes import cases
else:
    import clay_reference
    from clay_strokes import cases


class BenchmarkTest(unittest.TestCase):
    def test_signed_measures(self):
        x, y = np.meshgrid([-2., -.5, 0., 1., 2.], np.linspace(-2., 2., 5))
        grid = np.stack((x, y, .1 * x), axis=-1)
        sculpt = grid.copy()
        sculpt[:, :, 2] -= 1 - abs(y) / 2
        m = clay_reference.measure(grid, sculpt, .5)
        # A triangular trench of width four and depth one on a sloping plane.
        self.assertAlmostEqual(m["width_half"], 2.)
        self.assertAlmostEqual(m["width_75"], 1.)
        self.assertAlmostEqual(m["volume"], -8.)
        self.assertAlmostEqual(m["center_per_radius"], -2.)
        self.assertAlmostEqual(m["shoulder_slope"], .5)
        self.assertEqual(clay_reference.measure(grid, grid, .5)["width_half"], 0.)

    def test_inputs(self):
        for radius, spacing in ((.32, 4), (.16, 8), (.4, 2)):
            paths = cases(radius, spacing)
            self.assertEqual(len(paths), 28)
            self.assertEqual(len(paths["scrub"]["strokes"]), 1)
            self.assertEqual(len(paths["repeat"]["strokes"]), 3)
            single = np.asarray(paths["single"]["strokes"][0])
            self.assertAlmostEqual(single[-1, 3], .94)
            self.assertAlmostEqual(single[1, 0] - single[0, 0], radius * spacing / 50, delta=.002)
            for name, case in paths.items():
                for stroke in case["strokes"]:
                    points = np.asarray(stroke)
                    self.assertTrue(np.all(np.diff(points[:, 3]) > 0), name)
                    self.assertTrue(np.all((points[:, 2] >= 0) & (points[:, 2] <= 1)), name)
                    self.assertLessEqual(np.abs(points[:, :2]).max() + radius, 2., name)


def write_grid(path, vertices, triangles=False):
    n = len(vertices)
    with path.open("w", encoding="utf-8") as file:
        for x, y, z in vertices.reshape(-1, 3):
            file.write(f"v {x:.9f} {y:.9f} {z:.9f}\n")
        for y in range(n - 1):
            for x in range(n - 1):
                i = y * n + x + 1
                if triangles:
                    file.write(f"f {i} {i+1} {i+n+1}\nf {i} {i+n+1} {i+n}\n")
                else:
                    file.write(f"f {i} {i+1} {i+n+1} {i+n}\n")


class CompareTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.data = self.root / "gu"
        (self.data / "fixtures").mkdir(parents=True)
        self.n, self.radius = 17, .4
        x, y = np.meshgrid(*[np.linspace(-2., 2., self.n)] * 2)
        self.grid = np.stack((x, y, np.zeros_like(x)), axis=-1)
        self.sculpt = self.grid.copy()
        self.sculpt[7:10, 4:13, 2] += .125
        write_grid(self.data / "fixtures/flat.obj", self.grid)
        write_grid(self.root / "a.obj", self.sculpt)
        run = dict(brush="Gu Clay", case="single", surface="flat",
                   metrics=clay_reference.measure(self.grid, self.sculpt, self.radius))
        (self.data / "baseline.json").write_text(json.dumps(dict(n=self.n, radius=self.radius, runs=[run])))
        self.row = dict(app="Synthetic", version="1", brush="Test", gu_brush="Gu Clay",
                        case="single", surface="flat", mode="factory", settings="unit test", obj="a.obj")

    def compare(self, *rows, **options):
        manifest = self.root / "captures.json"
        data = dict(n=self.n, radius=self.radius, captures=list(rows))
        data.update(options)
        manifest.write_text(json.dumps(data))
        report = clay_reference.compare(self.data, manifest)
        json.dumps(report, allow_nan=False)
        return report["comparisons"]

    def test_repeat_and_mode(self):
        b = self.sculpt.copy()
        b[:, :, 2] *= 2
        write_grid(self.root / "b.obj", b)
        first, second = self.compare(self.row, dict(self.row, obj="b.obj"),
                                     dict(self.row, mode="strength_matched"))
        self.assertEqual(first["repeats"], 2)
        self.assertEqual(second["repeats"], 1)
        center = first["metrics"]["center"]
        self.assertEqual(center["median"], .1875)
        self.assertEqual((center["min"], center["max"]), (.125, .25))
        self.assertEqual(center["error"], .0625)
        self.assertEqual(center["error_percent"], 50)
        self.assertIsNone(first["metrics"]["trough"]["error_percent"])
        self.assertEqual(second["metrics"]["center"]["error_percent"], 0)

    def test_signed_and_near_zero_errors(self):
        samples = [dict(center=-.1, valley=.001)]
        result = clay_reference.summarize(samples, dict(center=-.2, valley=1e-8), self.radius)
        self.assertEqual(result["center"]["error_percent"], 50)
        self.assertIsNone(result["valley"]["error_percent"])
        self.assertEqual(result["valley"]["error"], .001 - 1e-8)

    def test_cli_report(self):
        expected = self.compare(self.row)
        output = self.root / "report.json"
        subprocess.run([sys.executable, "-B", clay_reference.__file__, self.data, self.root / "captures.json",
                        "--output", output], check=True)
        self.assertEqual(json.loads(output.read_text())["comparisons"], expected)

    def test_coordinate_conversion_and_triangulation(self):
        def export(v):
            return 5 * v[..., [1, 2, 0]] + [8., -3., 1.]

        write_grid(self.root / "clean.obj", export(self.grid), triangles=True)
        write_grid(self.root / "a.obj", export(self.sculpt), triangles=True)
        result, = self.compare(dict(self.row, untouched="clean.obj"))
        for key, stats in result["metrics"].items():
            self.assertAlmostEqual(stats["error"], 0, places=7, msg=key)
        with self.assertRaisesRegex(ValueError, "topology"):
            self.compare(self.row)

    def test_coordinate_errors(self):
        write_grid(self.root / "a.obj", self.grid)
        with self.assertRaisesRegex(ValueError, "no measurable stroke"):
            self.compare(self.row)
        write_grid(self.root / "a.obj", self.sculpt * 2)
        with self.assertRaisesRegex(ValueError, "border"):
            self.compare(self.row)
        write_grid(self.root / "clean.obj", self.grid * [1, 2, 1])
        with self.assertRaisesRegex(ValueError, "uniform scale"):
            self.compare(dict(self.row, untouched="clean.obj"))
        write_grid(self.root / "a.obj", self.sculpt[::-1])
        with self.assertRaisesRegex(ValueError, "vertex order"):
            self.compare(self.row)

    def test_invalid_obj(self):
        obj = self.root / "a.obj"
        source = obj.read_text()
        for old, new in (("v -2.000000000", "v nan"), ("f 1 2 19 18", ""), ("f 1 2 19 18", "f 2 1 19 18"),
                         ("f 1 2 19 18", "f 1 2 20 18"), ("f 1 2 19 18", "f 1 2 19\nf 1 2 18")):
            with self.subTest(new=new), self.assertRaises(ValueError):
                obj.write_text(source.replace(old, new, 1))
                self.compare(self.row)

    def test_metadata_checks(self):
        for field, value in (("surface", "thin"), ("settings", ""), ("case", "unknown"), ("mode", "other")):
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.compare(dict(self.row, **{field: value}))
        for field, value in (("n", self.n + 1), ("radius", .32)):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "n or radius"):
                self.compare(self.row, **{field: value})
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.compare(self.row, self.row)


if __name__ == "__main__":
    unittest.main()
