# SPDX-License-Identifier: GPL-2.0-or-later
from math import cos, sin, pi, tau
from cutouts import radial

def render(pen, i):
    c, e, r, a = (pen.disc, pen.ellipse, pen.box, pen.arc)
    l, p, s = (pen.line, pen.path, pen.star)
    f, g, h = (pen.leaf, pen.scatter, pen.rays)
    rand = pen.rand.uniform
    if i == 0:
        s(6, 43, 37, 0.53)
        s(6, 34, 30, 0.76)
        s(6, 22, 19, 1)
        l(2, 0.23, 0, -31, 8, -17)
    elif i == 1:
        c(39, 0.83)
        for j in range(43):
            t = j * tau / 43
            l(1.7, rand(0.33, 1), cos(t) * 18, sin(t) * 18, cos(t) * rand(29, 38), sin(t) * rand(29, 38))
        c(15, 0)
    elif i == 2:
        f(0, 0, 42, 14, 1.57)
        e(3, 10, 0.26, -3, -9)
    elif i == 3:
        p(0.73, -16, -34, 18, -34, 23, -8, 3, 39, -17, -3)
        l(4, 1, -3, -26, 4, 32)
    elif i == 4:
        for x in (-1, 1):
            for y in (-1, 1):
                e(22, 18, 0.81, x * 16, y * 16, 0.5 * x * y)
        l(5, 0.42, -27, -13, 0, 0, 23, 17)
        l(3, 0.32, 19, -14, -5, 2, -23, 18)
    elif i == 5:
        for x in (-17, 0, 17):
            a(43, 0.94, 2.47, 3.88, 5, 39 + x, 0)
    elif i == 6:
        c(42, 0.6)
        c(33, 0.93)
        c(22, 0.74)
        c(16, 0.15)
        c(12, 0)
    elif i == 7:
        for j in range(-6, 7):
            l(3, 0.72, 0, 35, 6 * j, abs(j) * 3 - 37)
        a(35, 1, 3.94, 5.42, 3, 0, 5)
    elif i == 8:
        l(18, 0.76, -31, 0, 31, 0)
        l(6, 0.12, -30, 0, 30, 0)
        for j in range(-30, 32, 4):
            l(1, 1, j, -3, j + 2, -10)
            l(1, 1, j, 3, j + 2, 10)
