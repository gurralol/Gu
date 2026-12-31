# SPDX-License-Identifier: GPL-2.0-or-later
from math import cos, sin, pi, tau
from cutouts import radial

def render(pen, i):
    c, e, r, a = (pen.disc, pen.ellipse, pen.box, pen.arc)
    l, p, s = (pen.line, pen.path, pen.star)
    f, g, h = (pen.leaf, pen.scatter, pen.rays)
    rand = pen.rand.uniform
    if i == 0:
        c(43, 1)
        c(39, 0.8)
        r(55, 12, 1)
    elif i == 1:
        s(3, 46, 23, 0.2, 0, 7)
        s(3, 37, 18.5, 0.6, 0, 7)
        l(7, 0.2, 0, -12, 0, 6)
        c(4, 0.2, 0, 17)
    elif i == 2:
        c(44, 0.2)
        l(4, 0.6, 0, -30, 0, 5)
        for k in range(3):
            r(57 - 15 * k, 4, 0.6, 0, k * 9 + 5)
    elif i == 3:
        c(42, 0.2)
        a(27, 1, -1, 4.14, 6)
        l(7, 0.8, 0, -32, 0, -3)
    elif i == 4:
        c(45, 0.2)
        c(39, 1)
        for i in range(9):
            a(32, 0.2, -3.93 + i * 0.57, -3.87 + i * 0.57, 6)
        l(4, 0.8, 0, 6, 15, -19)
        c(6, 0.2, 0, 6)
    elif i == 5:
        p(0.6, 6, -44, -28, 5, -4, 5, -10, 44, 28, -9, 6, -9)
        l(3, 0.2, 5, -36, -21, 2, -1, 2)
    elif i == 6:
        c(42, 0.6)
        for x, y, t in radial(4, 20):
            e(15, 9, 0.2, x, y, t + 0.4)
        c(6, 0.8)
    elif i == 7:
        r(84, 62, 1)
        for y in (-20, 0, 20):
            for x in (-29, -10, 10, 29):
                r(18, 19, 0.2, x, y, 2)
        l(4, 0.8, -35, -22, -30, -16, -23, -25)
    elif i == 8:
        r(83, 45, 0.2)
        r(74, 35, 1)
        r(59, 6, 0.4, 0, -8)
        for x in range(-29, 32, 5):
            r(rand(1, 4), 12, 0.2, x, 6)
