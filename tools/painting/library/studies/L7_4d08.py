# SPDX-License-Identifier: GPL-2.0-or-later
from math import cos, sin, pi, tau
from cutouts import radial

def render(pen, i):
    c, e, r, a = (pen.disc, pen.ellipse, pen.box, pen.arc)
    l, p, s = (pen.line, pen.path, pen.star)
    f, g, h = (pen.leaf, pen.scatter, pen.rays)
    rand = pen.rand.uniform
    if i == 0:
        s(6, 44, 38, 1)
        s(6, 38, 33, 0.2)
        s(6, 30, 26, 0.6)
        p(1, -23, -10, 0, -25, 21, -12, 0, 2)
    elif i == 1:
        e(36, 41, 1)
        e(32, 37, 0.4)
        r(80, 21, 0.8)
        s(4, 25, 7, 1)
        c(7, 0.2)
    elif i == 2:
        c(36, 1, 0, 0, 3)
        s(8, 44, 8, 0.8)
        s(4, 43, 11, 1)
        c(7, 0.2)
    elif i == 3:
        for x, y, t in radial(10, 25):
            f(x, y, 17, 11, t, 0.8)
        c(15, 0.2)
        s(6, 13, 7, 1)
    elif i == 4:
        f(-5, 0, 38, 28, 0, 0.6)
        p(1, 22, 0, 43, -19, 43, 19)
        c(5, 0.2, -25)
        a(19, 1, -0.87, 0.87, 3, -24)
    elif i == 5:
        for x in (-26, 0, 26):
            a(14, 1, 0.01, 5.33, 4, x)
            c(5, 0.8, x)
        l(3, 0.6, -42, 21, 41, 21)
    elif i == 6:
        s(13, 47, 24, 0.2)
        s(13, 40, 22, 1)
        s(13, 29, 16, 0.8)
        e(21, 11, 1)
    elif i == 7:
        for j in range(16):
            l(rand(0.8, 2), 1, rand(-45, -28), rand(5, 16), -4, rand(-2, 4), rand(24, 45), rand(2, 7))
    elif i == 8:
        c(42, 0.6, 0, 0, 3)
        c(31, 1, 0, 0, 2)
        for x, y, t in radial(9, 36):
            s(4, 6, 3, 1, x, y, t)
        s(5, 29, 11, 0.6)
        s(5, 21, 8, 0.2)
        c(6, 1)
