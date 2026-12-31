# SPDX-License-Identifier: GPL-2.0-or-later
from math import cos, sin, pi, tau
from cutouts import radial

def render(pen, i):
    c, e, r, a = (pen.disc, pen.ellipse, pen.box, pen.arc)
    l, p, s = (pen.line, pen.path, pen.star)
    f, g, h = (pen.leaf, pen.scatter, pen.rays)
    rand = pen.rand.uniform
    if i == 0:
        c(44, 0.48)
        c(40, 1)
        c(33, 0.35)
        c(30, 0.83)
        c(25, 0)
    elif i == 1:
        c(43, 0.76)
        c(36, 0.26)
        for x, y, _ in radial(12, 28):
            c(6, 1, x, y)
        c(21, 0.82)
        c(15, 0)
    elif i == 2:
        r(82, 53, 0.81)
        r(75, 46, 0.18)
        l(9, 0.88, -29, 6, -29, -6, 29, -6, 29, 6)
    elif i == 3:
        r(17, 72, 0.77)
        r(32, 8, 0.95, 0, -37)
        r(25, 7, 0.49, 0, 35)
    elif i == 4:
        e(17, 29, 0.92, -10, -11, -0.54, 8)
        e(17, 29, 0.74, 10, 11, -0.54, 8)
        l(7, 1, -3, 10, 7, 10)
    elif i == 5:
        r(80, 61, 0.79)
        r(13, 75, 1)
        for x in (-24, 24):
            c(6, 0.2, x, 16)
            c(6, 0.2, x, -16)
    elif i == 6:
        r(54, 85, 0.64)
        for y in range(-36, 44, 12):
            r(16, 10, 0.92, 0, y)
        for x in (-17, 17):
            c(4, 0.21, x, 25)
            c(4, 0.21, x, -25)
    elif i == 7:
        r(45, 76, 0.48)
        l(6, 1, -13, -31, -14, 8, 15, 8, 13, -31, -13, -31)
        r(19, 46, 0.84, 0, 15)
    elif i == 8:
        a(20, 0.84, 0.18, 4.96, 7, -13, 0)
        l(7, 0.85, -9, -20, 40, -20, 40, 8)
        c(8, 0.42, 27, -20)
