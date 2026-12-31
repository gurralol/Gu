# SPDX-License-Identifier: GPL-2.0-or-later
"""Regression checks for image_compare. Run in Blender or Python with NumPy."""

from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from image_compare import assert_image_close


class ImageComparison(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.diff = Path(folder.name) / "failed" / "difference.ppm"

    def test_linear_and_alpha(self):
        image = np.full((67, 3, 4), 2., np.float32)
        other = image.copy()
        other[0, 0, 0] += 1e-6
        other[-1, -1, 3] -= .125
        assert_image_close(other, image, self.diff, alpha_atol=.125)
        self.assertFalse(self.diff.exists())
        with self.assertRaisesRegex(AssertionError, "alpha error 0.125"):
            assert_image_close(other, image, self.diff)
        self.assertTrue(self.diff.read_bytes().startswith(b"P6\n3 67\n255\n"+bytes(6)+b"\x00\xff\x00"))

    def test_flipped_green(self):
        normal = np.array([[[.5, .8, .9, 1.]]])
        other = normal.copy()
        other[..., 1] -= .001
        assert_image_close(other, normal, self.diff, normal=True)
        other[..., 1] = 1-normal[..., 1]
        with self.assertRaisesRegex(AssertionError, r"degrees\) 73\.7"):
            assert_image_close(other, normal, self.diff, normal=True)
        self.assertTrue(self.diff.read_bytes().endswith(b"\xff\x00\x00"))

    def test_tile_shift(self):
        ramp = np.arange(48).reshape(6, 8)
        shifted = ramp.copy()
        shifted[:, 4:] = np.roll(ramp[:, 4:], 1, axis=1)
        for a, b, axis in ((shifted, ramp, 'x'), (shifted.T, ramp.T, 'y')):
            assert_image_close(a, b, self.diff, seam=(axis, 0, 2))
            with self.assertRaisesRegex(AssertionError, "linear error 3"):
                assert_image_close(a, b, self.diff, seam=(axis, 4, 1))
            self.assertEqual(len(self.diff.read_bytes().split(b'\n', 3)[-1]), 6*2*3)

    def test_invalid_inputs(self):
        image = np.zeros((1, 1, 2))
        with self.assertRaisesRegex(AssertionError, "shape mismatch"):
            assert_image_close(image, image[..., 0], self.diff)
        with self.assertRaises(ValueError):
            assert_image_close(image, image, self.diff, seam=('x', 2, 1))
        with self.assertRaises(ValueError):
            assert_image_close(image, image, self.diff, normal=True)
        with self.assertRaises(AssertionError):
            assert_image_close(image+np.nan, image, self.diff)
        zero = np.full((1, 1, 3), .5)
        with self.assertRaises(AssertionError):
            assert_image_close(zero, zero, self.diff, normal=True)


if __name__ == "__main__":
    result = unittest.main(argv=[__file__], exit=False)
    if not result.result.wasSuccessful():
        raise AssertionError("Image comparator regression")
