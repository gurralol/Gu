# SPDX-License-Identifier: GPL-2.0-or-later
from math import cos, sin, pi, tau
from cutouts import radial

def render(pen, i):
    c, e, r, a = (pen.disc, pen.ellipse, pen.box, pen.arc)
    l, p, s = (pen.line, pen.path, pen.star)
    f, g, h = (pen.leaf, pen.scatter, pen.rays)
    rand = pen.rand.uniform
    if i == 0:
        g(175, 26, 38, 3)
    elif i == 1:
        g(110, 40, 28, 2.6, 0.96, 0, 0, 1.6)
        g(44, 19, 18, 3, 0.6, -16, 11)
    elif i == 2:
        for y in (-21, -9, 0, 15, 23):
            l(2, 0.67, -40, y + 6, -12, y, 21, y + 2, 37, y - 3)
    elif i == 3:
        a(42, 0.92, 2.54, 3.87, 3.5, 31, 0)
        a(46, 0.6, 2.8, 3.7, 2, 22, -7)
        a(48, 0.45, 2.76, 3.5, 1, 13, -8)
    elif i == 4:
        p(0.8, -43, -8, 37, -25, 19, -5, -36, 17)
        p(0.6, -28, 23, 37, 0, 1, 22)
    elif i == 5:
        l(10, 0.2, -38, 4, -13, -5, 10, -6, 37, 3)
        l(8, 0, -5, -23, 6, 21)
        l(3, 0.8, -5, -19, 6, 18)
    elif i == 6:
        e(44, 14, 1)
        r(41, 26, 0.8)
        for x in (-34, -26, 26, 34):
            c(2, 0.4, x, -4)
            c(2, 0.4, x, 4)
