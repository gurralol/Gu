# SPDX-License-Identifier: GPL-2.0-or-later
from math import cos, sin, pi, tau
from cutouts import radial

def render(pen, i):
    c, e, r, a = (pen.disc, pen.ellipse, pen.box, pen.arc)
    l, p, s = (pen.line, pen.path, pen.star)
    f, g, h = (pen.leaf, pen.scatter, pen.rays)
    rand = pen.rand.uniform
    if i == 0:
        for i in range(9):
            t = i * 2.4
            e(25 - i, 18 - i, 0.47 + i * 0.06, cos(t) * (22 - i * 2.6), sin(t) * (22 - i * 2.6), t + 1)
        a(9, 0.17, -1, 4, 3)
    elif i == 1:
        for x, y, t in radial(11, 28):
            e(16, 6, 0.96, x, y, t)
        c(12, 0.53)
    elif i == 2:
        f(0, 0, 41, 40, 1.57)
        f(0, 4, 30, 22, 1.57, 0.58)
    elif i == 3:
        a(57, 0.79, 0.64, 2.1, 3, -8, -24)
        for j in range(8):
            t = 0.76 + j * 0.18
            f(-8 + cos(t) * 46, -24 + sin(t) * 46, 11, 6, t + 0.6, 0.95)
    elif i == 4:
        e(28, 21, 0.94)
        e(11, 8, 0.27, -10, -6)
        c(5, 0.49, 9, 10)
        c(4, 0.76, 36, -16)
        c(7, 0.8, -28, 20)
    elif i == 5:
        for j in range(5):
            f(3 - j * 3, -19 + j * 9, 43 - j * 5, 10, -0.5, 0.96 - j * 0.13)
    elif i == 6:
        p(0.84, -44, 6, -13, -18, 18, -16, 43, -5, 25, 11, -7, 19)
        e(14, 18, 0.97)
        f(0, 0, 17, 7, 1.57, 0.14)
    elif i == 7:
        p(0.96, -26, 31, -11, 1, 9, 1, 27, 29, 4, 23)
        c(12, 1, 0, 16)
        for j in (-3, -1, 1, 3):
            e(7, 11, 0.83, j * 10, -29 + abs(j) * 4, j * 0.12)
