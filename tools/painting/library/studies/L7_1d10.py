# SPDX-License-Identifier: GPL-2.0-or-later
from math import cos, sin, pi, tau
from cutouts import radial

def render(pen, i):
    c, e, r, a = (pen.disc, pen.ellipse, pen.box, pen.arc)
    l, p, s = (pen.line, pen.path, pen.star)
    f, g, h = (pen.leaf, pen.scatter, pen.rays)
    rand = pen.rand.uniform
    if i == 0:
        l(3, 1, -41, 16, 41, 16)
        for k in range(-8, 9):
            l(2, 1, k * 5, 16, k * 5, -17 if k % 4 == 0 else -2)
    elif i == 1:
        r(88, 31, 0.6)
        for k in range(-9, 10):
            l(1.5, 0.2, k * 4.5, -15, k * 4.5, 9 if k % 3 == 0 else -3)
    elif i == 2:
        c(44, 0.6)
        c(34, 0.2)
        c(30, 0.8)
        l(6, 1, -15, 0, 15, 0)
    elif i == 3:
        p(0.2, -27, -12, 14, -12, 14, 25, -27, 25, -41, -1)
        l(6, 0.2, 11, -9, 36, -21)
        e(4, 7, 0.8, 38, -8)
        l(3, 1, -12, -25, 2, -25)
        l(4, 0.2, -6, -24, -6, -9)
    elif i == 4:
        r(74, 78, 0.6)
        h(3, 5, 27, 7, 0.2, -pi / 2)
        c(10, 0.2, 0, 15, 6)
    elif i == 5:
        c(41, 0.4)
        c(23, 0.2)
        for x, y, _ in radial(8, 32):
            c(6, 1, x, y)
            c(2, 0.2, x, y)
    elif i == 6:
        r(71, 73, 0.2)
        r(63, 65, 0.4)
        r(29, 28, 1)
        for i in (-1, 1):
            r(9, 40, 0.6, 21 * i)
    elif i == 7:
        c(44, 0.2)
        c(39, 0.4)
        for y in range(-24, 27, 12):
            l(6, 0.2, -26 + abs(y) * 0.44, y, 26 - abs(y) * 0.44, y)
    elif i == 8:
        r(80, 60, 0.2)
        r(73, 53, 0.4)
        r(25, 10, 0.2, 16, 0)
        for x in (-30, 30):
            for y in (-20, 20):
                c(3, 1, x, y)
    elif i == 9:
        for x in range(-36, 40, 8):
            e(11, 9, 0.2, x)
            e(9, 8, 0.4, x)
            a(7, 1, 1.9, 4.24, 2, x)
