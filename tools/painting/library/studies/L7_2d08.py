# SPDX-License-Identifier: GPL-2.0-or-later
from math import cos, sin, pi, tau
from cutouts import radial

def render(pen, i):
    c, e, r, a = (pen.disc, pen.ellipse, pen.box, pen.arc)
    l, p, s = (pen.line, pen.path, pen.star)
    f, g, h = (pen.leaf, pen.scatter, pen.rays)
    rand = pen.rand.uniform
    if i == 0:
        l(4, 0.4, -37, 23, 0, -18, 37, 23)
        for n in (-1, 1):
            f(n * 24, 7, 22, 13, n * 0.81, 0.8)
            e(7, 5, 0.4, n * 6, -15)
    elif i == 1:
        for j in (1, 0, -1):
            e(39 - abs(j) * 8, 13, 0.4, j * 6, j * 23)
            e(37 - abs(j) * 8, 9, 0.8, j * 6, j * 23 - 4)
            e(33 - abs(j) * 8, 6, 1, j * 6, j * 23 - 5)
    elif i == 2:
        g(94, 35, 34, 10, 0.69)
        g(138, 29, 30, 5, 0.99)
    elif i == 3:
        l(3, 0.4, 0, -44, -11, -17, 9, 12, -5, 41)
        for k in range(7):
            f((-1) ** k * 16, -35 + 11 * k, 16, 12, (-1) ** k * 0.44, 0.6)
    elif i == 4:
        for x in range(-4, 5):
            l(5, 0.4, 0, -37, 5 * x, -5, x * 6, 8, x * 10, 33)
            l(1.5, 1, 0, -37, 5 * x, -5, x * 6, 8, x * 10, 33)
    elif i == 5:
        for i in range(6):
            e(42 - i * 7, 25 - i * 4, 0.4 if i % 2 else 0.8, 0, 0, -0.6, 3.5)
    elif i == 6:
        g(113, 44, 17, 3, 1)
        l(3, 1, -43, 10, -16, 13, 21, 1, 43, 6)
    elif i == 7:
        for x, y, t in radial(7, 28):
            e(14, 11, 0.2, x, y, t)
            e(12, 9, 0.4, x, y, t)
            e(5, 2, 1, x - 3, y - 4, t)
        e(16, 12, 0.8)
