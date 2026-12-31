# SPDX-License-Identifier: GPL-2.0-or-later
from math import cos, sin, pi, tau
from cutouts import radial

def render(pen, i):
    c, e, r, a = (pen.disc, pen.ellipse, pen.box, pen.arc)
    l, p, s = (pen.line, pen.path, pen.star)
    f, g, h = (pen.leaf, pen.scatter, pen.rays)
    rand = pen.rand.uniform
    if i == 0:
        c(40, 0.81)
        c(32, 0.62)
        for x, y, t in radial(4, 15, 0.785):
            c(6, 0, x, y)
    elif i == 1:
        c(39, 0.92)
        c(31, 0.52)
        c(26, 0.13)
        c(19, 0.9)
        c(6, 0.64)
    elif i == 2:
        r(28, 58, 0.81, -15, 6)
        r(51, 19, 0.86, 0, 0)
        c(16, 0.97, 23, 0)
        c(7, 0.47, 25, 0)
    elif i == 3:
        e(21, 35, 0.52)
        e(16, 28, 0)
        a(18, 0.88, 3.2, 5.95, 3, 0, -11)
    elif i == 4:
        l(8, 0.72, -34, 32, -34, -22, -26, -33, 17, -33)
        l(9, 1, -5, 38, 2, -34, 12, -39)
    elif i == 5:
        c(40, 0.72)
        c(32, 1)
        c(23, 0)
        a(36, 0.36, 0.1, 2.14, 3)
        l(9, 0.93, -37, -20, 31, 21)
    elif i == 6:
        for x in (-28, 0, 28):
            e(13, 5, 0.88, x, 0, -0.25)
            c(3, 0.49, x + 11, -4)
    elif i == 7:
        for x in (-28, 0, 28):
            e(18, 9, 0.98, x, 0, 0, 4)
    elif i == 8:
        for x in (-28, 0, 28):
            l(4, 0.88, x - 16, 15, x + 5, -15, x + 15, -15)
            l(3, 0.68, x - 5, 15, x + 15, -14)
