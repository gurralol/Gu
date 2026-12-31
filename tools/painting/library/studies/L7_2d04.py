# SPDX-License-Identifier: GPL-2.0-or-later
from math import cos, sin, pi, tau
from cutouts import radial

def render(pen, i):
    c, e, r, a = (pen.disc, pen.ellipse, pen.box, pen.arc)
    l, p, s = (pen.line, pen.path, pen.star)
    f, g, h = (pen.leaf, pen.scatter, pen.rays)
    rand = pen.rand.uniform
    if i == 0:
        for x, y, z in radial(6, 24):
            e(16, 12, 0.93, x, y, z)
            e(12, 9, 0.43, x, y, z)
    elif i == 1:
        l(9, 0.83, -8, 43, 0, 7, -4, -27)
        for x in (-1, 1):
            l(6, 0.9, -2, 16, x * 25, -2, x * 29, -20)
            l(4, 0.65, x * 25, -2, x * 39, -5, x * 42, -16)
            l(4, 0.72, 0, -9, 18 * x, -27, 14 * x, -39)
    elif i == 2:
        c(42, 0.56)
        h(28, 19, 40, 2, 0.81)
        for i in range(103):
            a(3 + 0.34 * i, 0.22, 0.21 * i, 0.21 * i + 0.31, 2, 0, 2)
    elif i == 3:
        for j in range(-6, 7):
            l(7, 0.95 - abs(j) * 0.077, 0, 32, 45 * sin(0.21 * j), 21 - 62 * cos(0.21 * j))
        p(0.6, -21, 40, 0, 17, 21, 40)
    elif i == 4:
        c(39, 0.89)
        for x, y, t in radial(5, 21):
            e(12, 3, 0, x, y, t)
            e(9, 4, 0.61, x * 0.59, y * 0.59, t + 0.64)
    elif i == 5:
        for x, y, t in radial(7, 28):
            s(7, 17, 12, 0.7, x, y)
            c(10, 0.94, x, y)
            c(6, 0.12, x, y)
        c(15, 0.83)
        c(9, 0.21)
    elif i == 6:
        h(40, 12, 43, 2, 0.73)
        c(28, 0.45)
        h(22, 4, 29, 3, 0.93, 0.1)
        c(8, 0.34)
    elif i == 7:
        s(5, 46, 16, 0.91)
        for x, y, t in radial(5, 1, -1.57):
            for k in range(7, 40, 6):
                c(2.4, 0.46, k * x, k * y)
