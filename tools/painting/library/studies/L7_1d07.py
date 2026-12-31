# SPDX-License-Identifier: GPL-2.0-or-later
from math import cos, sin, pi, tau
from cutouts import radial

def render(pen, i):
    c, e, r, a = (pen.disc, pen.ellipse, pen.box, pen.arc)
    l, p, s = (pen.line, pen.path, pen.star)
    f, g, h = (pen.leaf, pen.scatter, pen.rays)
    rand = pen.rand.uniform
    if i == 0:
        e(40, 31, 0.46, 0, 0, -0.55)
        e(34, 28, 0.76, -1, 2, -0.55)
        l(4, 0.96, -9, -23, 24, 2)
    elif i == 1:
        p(0.78, -39, -9, 39, -19, 32, 9, -38, 17)
        l(4, 0.31, -26, 13, 39, -18)
    elif i == 2:
        a(27, 0.95, 2.4, 5.3, 7, 2, 6)
        a(31, 0.42, 2, 4.35, 3, 2, 6)
        l(3, 0.83, -29, -7, -40, -10)
    elif i == 3:
        p(0.85, -41, -3, -15, 2, -4, -1, 11, 3, 41, 0, 15, 8, 0, 6, -18, 10)
        l(2, 0.29, -39, 0, -8, 6, 26, 4)
    elif i == 4:
        l(4, 1, -42, -14, -18, -9, -4, 8, 19, -7, 42, -5)
        l(2, 0.83, -5, 7, -11, 17, 6, 26, 2, 42)
        l(2, 0.62, 19, -7, 16, -24, 30, -34)
    elif i == 5:
        s(9, 24, 17, 0.42)
        for x, y, t in radial(9, 42):
            l(1.7, 0.93, 0, 0, x * 0.6 + 4, y * 0.63 - 4, x, y)
    elif i == 6:
        s(7, 38, 15, 0.82)
        s(7, 29, 11, 0.33)
        c(10, 0.12)
    elif i == 7:
        c(24, 0.61)
        g(28, 36, 37, 5.6)
        s(8, 19, 7, 1)
    elif i == 8:
        for x in (-23, -8, 8, 23):
            for y in range(-38, 37, 13):
                l(6, rand(0.55, 1), x - 4, y, x + 5, y + 6)
