# SPDX-License-Identifier: GPL-2.0-or-later
from math import cos, sin, pi, tau
from cutouts import radial

def render(pen, i):
    c, e, r, a = (pen.disc, pen.ellipse, pen.box, pen.arc)
    l, p, s = (pen.line, pen.path, pen.star)
    f, g, h = (pen.leaf, pen.scatter, pen.rays)
    rand = pen.rand.uniform
    if i == 0:
        c(38, 1)
        c(36, 0, 19, -14)
    elif i == 1:
        s(5, 21, 10, 1, 22, -18)
        l(4, 0.62, -39, 29, -1, 0)
        l(2, 0.91, -18, 32, 12, 5)
        l(2, 0.81, -41, 12, -4, -8)
    elif i == 2:
        s(4, 44, 9)
        s(4, 26, 4, 0.6, angle=pi / 4)
        c(7, 1)
    elif i == 3:
        p(0.62, -42, 31, 4, -23, 21, 1)
        p(0.98, -33, 34, 17, -18, 27, 3)
        c(17, 0.83, 24, -14)
        c(9, 1, 21, -16)
    elif i == 4:
        c(43, 0.2)
        c(40, 1)
        c(36, 0.4)
        c(28, 1)
        c(27, 0.4, 11, -8)
        s(4, 10, 3, 1, 16, -7)
    elif i == 5:
        s(12, 46, 34, 0.8)
        c(31, 0.2)
        h(12, 21, 27, 3, 1)
        c(17, 1)
        s(4, 13, 6, 0.8)
    elif i == 6:
        for x in (-1, 1):
            p(1, 0, 0, 46 * x, -31, 35 * x, -4, 11 * x, 14)
            l(2, 0.8, 0, 7, x * 38, -18)
        p(0.2, -24, -23, 0, -31, 24, -23, 19, 18, 0, 39, -19, 18)
        s(5, 17, 8, 1)
