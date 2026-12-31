# SPDX-License-Identifier: GPL-2.0-or-later
from math import cos, sin, pi, tau
from cutouts import radial

def render(pen, i):
    c, e, r, a = (pen.disc, pen.ellipse, pen.box, pen.arc)
    l, p, s = (pen.line, pen.path, pen.star)
    f, g, h = (pen.leaf, pen.scatter, pen.rays)
    rand = pen.rand.uniform
    if i == 0:
        r(87, 37, 0.4)
        l(16, 0.2, -25, 0, 25, 0)
        l(3, 1, -24, 6, 23, 6)
    elif i == 1:
        s(6, 43, 37, 0.2)
        s(6, 39, 34, 1)
        s(6, 35, 30, 0.4)
    elif i == 2:
        c(44, 0.2)
        c(38, 0.4)
        c(32, 0.2)
        for x, y, _ in radial(5, 19):
            c(5, 0.6, x, y)
    elif i == 3:
        r(81, 56, 0.2)
        for y in range(-19, 21, 10):
            l(5, 0.4, -31, y, 31, y)
            l(1, 1, -28, y - 2, 28, y - 2)
    elif i == 4:
        r(83, 61, 0.4)
        for y in (-21, 0, 21):
            r(15, 18, 0.2, 0, y)
            r(4, 17, 1, 3, y)
        for x in (-27, 27):
            c(5, 0.2, x)
    elif i == 5:
        c(43, 0.4)
        c(34, 0.2)
        c(28, 0.8)
        r(8, 52, 0.2)
        r(3, 44, 1, -2)
    elif i == 6:
        c(42, 0.2)
        h(24, 33, 40, 3, 0.6)
        c(29, 0.4)
        r(5, 21, 1, 0, -14)
        c(6, 0.2)
    elif i == 7:
        r(83, 45, 1)
        for i in range(25):
            r(rand(0.7, 3), 36, 0.2, -36 + i * 3)
        p(0, -25, 29, -17, 5, 9, -8, 23, -25, 14, 9)
    elif i == 8:
        p(1, -39, -25, 44, -25, 41, 24, 10, 24, 7, 8, -3, 17, -16, 6, -24, 29, -41, 25)
        r(51, 5, 0.2, 1, -12)
        r(31, 4, 0.4, -8, -3)
    elif i == 9:
        r(86, 28, 0.8)
        for i in range(-34, 36, 13):
            l(5, 1, i - 5, 10, i + 4, -11)
        r(7, 83, 0.6)
