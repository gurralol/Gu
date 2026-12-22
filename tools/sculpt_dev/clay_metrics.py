# SPDX-License-Identifier: GPL-2.0-or-later
"""Shared measurements on an ordered, rectangular clay test grid."""

import numpy as np


def _width(y, profile, fraction):
    """Total length above a threshold, interpolating both edges of each interval."""
    peak = profile.max()
    if peak < 1e-8:
        return 0.
    h = profile - fraction * peak
    a, b = h[:-1], h[1:]
    above = ((a >= 0) & (b >= 0)).astype(float)
    mixed = (a >= 0) != (b >= 0)
    above[mixed] = np.maximum(a[mixed], b[mixed]) / np.abs(a[mixed] - b[mixed])
    return float(above @ np.diff(y))


def measure(basis, result, radius):
    """Use original XY coordinates and signed Z displacement, including on relief.

    Volume is projected, not an enclosed-mesh volume. Widths measure the
    absolute displacement on the x=0 section, so subtraction works too.
    """
    basis = np.asarray(basis, dtype=np.float64)
    result = np.asarray(result, dtype=np.float64)
    if (basis.ndim != 3 or basis.shape[2] != 3 or basis.shape != result.shape or
            min(basis.shape[:2]) < 3 or not np.isfinite(radius) or radius <= 0):
        raise ValueError("Expected matched XYZ grids and a positive radius")
    if not (np.isfinite(basis).all() and np.isfinite(result).all()):
        raise ValueError("Non-finite grid coordinates")
    x, y = basis[0, :, 0], basis[:, 0, 1]
    if not (np.all(np.diff(x) > 0) and np.all(np.diff(y) > 0)):
        raise ValueError("Grid axes must be increasing")
    h = result[:, :, 2] - basis[:, :, 2]
    i, j = len(y) // 2, len(x) // 2
    section = np.abs(h[:, j])
    # Integrate the four corner values over each original cell. Unlike
    # counting vertices, this also handles the non-uniform density fixture.
    cells = (h[:-1, :-1] + h[1:, :-1] + h[:-1, 1:] + h[1:, 1:]) * .25
    volume = np.diff(y) @ cells @ np.diff(x)
    laplace = np.diff(h, 2, axis=1)[1:-1] + np.diff(h, 2, axis=0)[:, 1:-1]
    return dict(
        center=float(h[i, j]),
        peak=float(h.max()),
        trough=float(h.min()),
        volume=float(volume),
        width_half=_width(y, section, .5),
        width_75=_width(y, section, .75),
        shoulder_slope=float(np.max(np.abs(np.diff(section) / np.diff(y)))),
        ridge=float(np.interp(-.4, x, h[i])),
        valley=float(np.interp(.4, x, h[i])),
        roughness=float(np.sqrt(np.mean(laplace ** 2))),
        center_per_radius=float(h[i, j] / radius),
        volume_per_radius_cubed=float(volume / radius ** 3),
    )
