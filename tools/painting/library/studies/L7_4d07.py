# SPDX-License-Identifier: GPL-2.0-or-later
from math import cos, sin, pi, tau
from cutouts import radial

def render(pen, i):
    c, e, r, a = (pen.disc, pen.ellipse, pen.box, pen.arc)
    l, p, s = (pen.line, pen.path, pen.star)
    f, g, h = (pen.leaf, pen.scatter, pen.rays)
    rand = pen.rand.uniform
    if i == 0:
        a(34, 1, -0.9, 4.1, 3)
        for x, y, z in radial(24, 36):
            if y > -26:
                f(x, y, 10, 6, z + (0.87 if x < 0 else -0.87), 1)
        s(5, 15, 7, 0.8)
    elif i == 1:
        l(6, 1, -38, 38, -38, -38, 38, -38)
        a(51, 1, 0, 1.57, 3, -37, -37)
        s(4, 20, 7, 0.8, -14, -14)
    elif i == 2:
        r(82, 60, 0.2)
        r(75, 53, 1, 0, 0, 3)
        r(59, 32, 0.4)
        s(4, 12, 6, 1, 0, -16)
    elif i == 3:
        p(0.4, -47, -9, 47, -9, 40, 3, 48, 18, -46, 18, -40, 4)
        r(69, 26, 0.8, 0, -4)
        r(61, 14, 1, 0, -4, 2)
    elif i == 4:
        s(21, 43, 38, 0.4)
        c(35, 0.8)
        c(26, 0.2)
        s(6, 23, 9, 1)
        c(8, 0.8)
    elif i == 5:
        c(43, 0.2)
        s(8, 39, 17, 0.6)
        s(4, 30, 10, 0.8)
        s(4, 22, 7, 1, angle=0.79)
        c(7, 0.2)
    elif i == 6:
        r(91, 26, 0.6)
        for x in range(-33, 37, 22):
            s(4, 11, 7, 1, x)
            c(3, 0.4, x)
    elif i == 7:
        p(0.6, -31, 37, -15, 5, 14, -9, 1, -23, -22, -13, -4, -38, 38, -37, 24, -19, 39, 6, 2, 19)
        s(4, 14, 7, 1, 7, -18)
        l(3, 0.2, -20, 37, 16, 9, 34, 12)
