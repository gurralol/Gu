# SPDX-License-Identifier: GPL-2.0-or-later
from math import cos, sin, pi, tau
from cutouts import radial

def render(pen, i):
    c, e, r, a = (pen.disc, pen.ellipse, pen.box, pen.arc)
    l, p, s = (pen.line, pen.path, pen.star)
    f, g, h = (pen.leaf, pen.scatter, pen.rays)
    rand = pen.rand.uniform
    if i == 0:
        s(6, 43, 37, 0.58)
        h(6, 17, 33, 12, 0.94, 0.52)
        c(14, 0)
    elif i == 1:
        c(39, 0.86)
        c(23, 0)
        p(0, 12, -16, 27, -36, 38, -27, 20, -7)
        l(5, 0.42, 35, -22, 19, -6)
    elif i == 2:
        l(6, 0.77, -17, 40, -3, 13, -3, -23, 3, -23, 3, 17, 11, 39)
        c(10, 1, 0, -31, 6)
    elif i == 3:
        c(37, 0.62)
        c(29, 0.9)
        c(11, 0.35)
        c(6, 0)
    elif i == 4:
        r(52, 52, 0.52)
        c(39, 0.81)
        c(29, 0.98, -3, -3)
        e(11, 5, 0.72, -10, -14, -0.4)
    elif i == 5:
        r(36, 78, 0.56)
        for y in range(-32, 40, 9):
            l(5, 0.95, -21, y + 3, 21, y - 4)
    elif i == 6:
        r(73, 73, 0.61)
        r(61, 61, 0.96)
        c(22, 0.27)
        c(15, 0)
    elif i == 7:
        c(23, 0.91, 0, -17, 11)
        r(15, 38, 0.68, 0, 24)
        r(37, 8, 1, 0, 13)
