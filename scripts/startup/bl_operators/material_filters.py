# SPDX-License-Identifier: GPL-2.0-or-later
"""Plan pointwise, finite-neighborhood and whole-image material operations."""
from dataclasses import dataclass
from typing import Callable

import numpy as np


@dataclass(frozen=True)
class Op:
    """A pure image operation. Neighborhood callbacks clamp at their input edges."""

    fn: Callable
    radius: int = 0
    global_pass: bool = False

    def __post_init__(self):
        if not isinstance(self.radius, int) or self.radius < 0 or (self.global_pass and self.radius):
            raise ValueError("Specify a nonnegative radius or a whole-image operation")


@dataclass(frozen=True)
class Pass:
    operations: tuple
    # Number of source pixels required outside the destination at each boundary.
    halos: tuple
    global_pass: bool


def plan(operations):
    """Expand neighborhood dependencies backwards. A global pass is a scheduling barrier."""
    pending = []

    def local():
        halo = [0]
        for op in reversed(pending):
            halo.append(halo[-1] + op.radius)
        return Pass(tuple(pending), tuple(reversed(halo)), False)

    for op in operations:
        if op.global_pass:
            if pending:
                yield local()
                pending.clear()
            yield Pass((op,), (0, 0), True)
        else:
            pending.append(op)
    if pending:
        yield local()


def _run(op, pixels):
    pixels = pixels.view()
    pixels.setflags(write=False)
    result = np.asarray(op.fn(pixels), np.float32)
    if result.shape != pixels.shape or not np.isfinite(result).all():
        raise ValueError("A material filter returned an invalid image")
    return result


def _region(start, stop, size, halo, wrap):
    if wrap:
        return start-halo, stop+halo
    return max(0, start-halo), min(size, stop+halo)


def _local(pixels, step, tile_size, wrap):
    h, w = pixels.shape[:2]
    output = np.empty_like(pixels)
    for y in range(0, h, tile_size):
        for x in range(0, w, tile_size):
            end_y, end_x = min(y+tile_size, h), min(x+tile_size, w)
            y0, y1 = _region(y, end_y, h, step.halos[0], wrap)
            x0, x1 = _region(x, end_x, w, step.halos[0], wrap)
            if wrap and step.halos[0]:
                block = pixels[np.arange(y0, y1)[:, None] % h, np.arange(x0, x1) % w]
            else:
                block = pixels[y0:y1, x0:x1]
            for op, remaining in zip(step.operations, step.halos[1:]):
                block = _run(op, block)
                if op.radius:
                    # Crop only consumed halo. Re-clamp at the real image boundary on
                    # the next pass instead of propagating fictitious out-of-bounds pixels.
                    top, bottom = _region(y, end_y, h, remaining, wrap)
                    left, right = _region(x, end_x, w, remaining, wrap)
                    block = block[top-y0:bottom-y0, left-x0:right-x0]
                    y0, x0 = top, left
            output[y:end_y, x:end_x] = block
    return output


def apply(pixels, operations, *, wrap=False, tile_size=256):
    """Return a float32 image. Callbacks run in input order without mutating their input."""
    result = np.asarray(pixels, np.float32).view()
    if result.ndim not in {2, 3} or not result.size or tile_size < 1:
        raise ValueError("Expected a nonempty image and positive tile size")
    for step in plan(operations):
        result.setflags(write=False)
        if step.global_pass:
            result = _run(step.operations[0], result).view()
        else:
            result = _local(result, step, tile_size, wrap)
    return result if result.flags.writeable else result.copy()


def box_blur(pixels, radius):
    """Separable uniform blur. The scheduler handles wrap and inter-block boundaries."""
    if not isinstance(radius, int) or radius < 0:
        raise ValueError("Expected a nonnegative blur radius")
    if not radius:
        return pixels
    size = 2*radius+1
    result = pixels
    for axis in (0, 1):
        widths = [(0, 0)]*pixels.ndim
        widths[axis] = radius+1, radius
        sums = np.pad(result, widths, mode='edge').cumsum(axis=axis, dtype=np.float64)
        sums = np.moveaxis(sums, axis, 0)
        result = np.moveaxis((sums[size:]-sums[:-size])/size, 0, axis)
    return result.astype(np.float32)
