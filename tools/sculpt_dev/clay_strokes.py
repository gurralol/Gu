# SPDX-License-Identifier: GPL-2.0-or-later
"""Deterministic clay benchmark inputs in object-space XY, viewed from +Z."""

import numpy as np


def cases(radius=.32, spacing=4.0):
    """Return gestures as lists of pen-down strokes of [x, y, pressure, seconds].

    Spacing is a percentage of brush diameter. Each stroke starts at time zero.
    Keep the reference speed (2.4 units in 0.94 seconds) independent of sampling.
    """
    if not (np.isfinite(radius) and radius > 0 and np.isfinite(spacing) and spacing > 0):
        raise ValueError("Radius and spacing must be finite and positive")
    step = radius * spacing / 50

    def segments(length):
        return max(1, round(length / step))

    def distances(path):
        return np.r_[0., np.linalg.norm(np.diff(path, axis=0), axis=1).cumsum()]

    def stroke(path, pressure=1., speed=1., flick=False):
        distance = distances(path)
        t = distance / distance[-1]
        seconds = distance * (.94 / 2.4) / speed
        if flick:
            # Accelerate to four times the base speed and release in the last quarter.
            seconds *= 1 - .375 * t
            pressure = np.minimum(1., 4 * (1 - t))
        elif callable(pressure):
            pressure = pressure(t)
        return np.column_stack((path, np.broadcast_to(pressure, t.shape), seconds)).tolist()

    def case(*strokes, surface="flat", invert=False):
        return dict(surface=surface, invert=invert, strokes=list(strokes))

    line = np.linspace((-1.2, 0), (1.2, 0), segments(2.4) + 1)
    short = np.linspace((-radius / 2, 0), (radius / 2, 0), segments(radius) + 1)
    arm = np.linspace((0, 0), (1.2, 0), segments(1.2) + 1)
    turn = np.vstack((-arm[::-1], arm[1:, ::-1]))
    reverse = np.vstack((line, line[-2::-1]))
    scrub = np.vstack((reverse, line[1:]))
    angle = np.linspace(0, 2 * np.pi, segments(2 * np.pi * .8) + 1)
    circle = .8 * np.column_stack((np.cos(angle), np.sin(angle)))
    circle[-1] = circle[0]

    # Resample the S by arc length so its steep sections have the same dab density.
    u = np.linspace(-1, 1, 2049)
    curve = np.column_stack((1.2 * u, .45 * np.sin(np.pi * u)))
    arc = distances(curve)
    samples = np.linspace(0, arc[-1], segments(arc[-1]) + 1)
    s_curve = np.column_stack([np.interp(samples, arc, axis) for axis in curve.T])

    result = {
        "single": case(stroke(line)),
        "short": case(stroke(short)),
        "slow": case(stroke(line, speed=.5)),
        "fast": case(stroke(line, speed=2.)),
        "light": case(stroke(line, pressure=.25)),
        "medium": case(stroke(line, pressure=.5)),
        "ramp_up": case(stroke(line, pressure=lambda t: t)),
        "ramp_down": case(stroke(line, pressure=lambda t: 1 - t)),
        "swell": case(stroke(line, pressure=lambda t: 1 - .75 * abs(2 * t - 1))),
        "tap": case([[0., 0., 1., 0.]]),
        "hold": case([[0., 0., 1., i / 100] for i in range(101)]),
        "turn": case(stroke(turn)),
        "circle": case(stroke(circle)),
        "s_curve": case(stroke(s_curve)),
        "reverse": case(stroke(reverse)),
        "scrub": case(stroke(scrub)),
        "repeat": case(stroke(line), stroke(line), stroke(line)),
        "cross": case(stroke(line), stroke(line[:, ::-1])),
        "parallel": case(stroke(line), stroke(line + (0, .75 * radius))),
        "invert": case(stroke(line), invert=True),
        "flick": case(stroke(line, flick=True)),
    }
    for surface in ("relief", "sphere", "cylinder", "step", "noisy", "uneven", "thin"):
        result[surface] = case(stroke(line), surface=surface)
    return result
