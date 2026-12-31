# SPDX-License-Identifier: GPL-2.0-or-later
"""Compare bottom-up NumPy image buffers without a display or color transform."""

from pathlib import Path

import numpy as np


def _normal_error(a, b):
    # Decode tangent normals. atan2 is stable for nearly parallel vectors and
    # does not require the encoded values to have survived quantization at unit length.
    a, b = 2*a-1, 2*b-1
    dot = (a*b).sum(axis=-1)
    cross = np.linalg.norm(np.cross(a, b), axis=-1)
    angle = np.degrees(np.arctan2(cross, dot))
    angle[(cross == 0) & (dot == 0)] = np.inf
    return angle


def assert_image_close(actual, expected, diff_path, *, atol=1e-5, normal=False,
                       degrees=1.0, alpha_atol=None, seam=None):
    """Check H×W or H×W×C buffers with optional alpha in channels 2 or 4.

    Use normal=True for RGB normals encoded in [0, 1]. A seam such as ('x', 256, 2)
    checks two columns on either side of x=256 against the matching reference strip.
    Use 'y' for horizontal seams. At image borders only the inner strip is tested.

    On pixel mismatch write a binary PPM marking failing pixels in red (values or
    normal angle), green (alpha) or yellow (both). No image is written on success.
    """
    actual, expected = np.asarray(actual), np.asarray(expected)
    if actual.shape != expected.shape:
        raise AssertionError(f"Image shape mismatch: {actual.shape} versus {expected.shape}")
    if actual.ndim == 2:
        actual, expected = actual[..., None], expected[..., None]
    if actual.ndim != 3 or not actual.size or actual.shape[-1] not in (1, 2, 3, 4):
        raise ValueError(f"Expected nonempty grayscale or RGB with optional alpha, got {actual.shape}")
    h, w, channels = actual.shape
    if normal and channels < 3:
        raise ValueError("Encoded normals need RGB")
    if alpha_atol is None:
        alpha_atol = atol
    if not all(np.isfinite(t) and t >= 0 for t in (atol, alpha_atol, degrees)):
        raise ValueError("Expected finite nonnegative tolerances")
    if seam is not None:
        axis, offset, width = seam
        if axis not in ('x', 'y') or not 0 <= offset <= (w if axis == 'x' else h) or width <= 0:
            raise ValueError(f"Invalid seam: {seam}")
        strip = slice(max(0, offset-width), offset+width)
        roi = (slice(None), strip) if axis == 'x' else (strip, slice(None))
        actual, expected = actual[roi], expected[roi]
        h, w = actual.shape[:2]

    # Bound temporary floating-point storage even when comparing a full 8K map.
    colors = 1 if channels <= 2 else 3
    failures = np.zeros((h, w, 3), dtype=np.uint8)
    peak, alpha_peak = 0., 0.
    for y in range(0, h, 64):
        rows = slice(y, y+64)
        a = actual[rows].astype(np.float64, copy=False)
        b = expected[rows].astype(np.float64, copy=False)
        with np.errstate(invalid='ignore'):
            if normal:
                error = _normal_error(a[..., :3], b[..., :3])
            else:
                error = np.abs(a[..., :colors]-b[..., :colors]).max(axis=-1)
            error[~np.isfinite(error)] = np.inf
            failures[rows, :, 0] = 255*(error > (degrees if normal else atol))
            peak = max(peak, error.max())
            if channels > colors:
                alpha = np.abs(a[..., -1]-b[..., -1])
                alpha[~np.isfinite(alpha)] = np.inf
                failures[rows, :, 1] = 255*(alpha > alpha_atol)
                alpha_peak = max(alpha_peak, alpha.max())

    if failures.any():
        path = Path(diff_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('wb') as out:
            out.write(f"P6\n{w} {h}\n255\n".encode('ascii'))
            for row in failures[::-1]:
                out.write(row)
        metric = "angle (degrees)" if normal else "linear error"
        raise AssertionError(f"Max {metric} {peak:.6g}, alpha error {alpha_peak:.6g}, "
                             f"seam {seam}, diff {path}")
