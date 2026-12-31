# SPDX-License-Identifier: GPL-2.0-or-later
from math import cos, sin, pi, tau
from cutouts import radial

def render(pen, i):
    c, e, r, a = (pen.disc, pen.ellipse, pen.box, pen.arc)
    l, p, s = (pen.line, pen.path, pen.star)
    f, g, h = (pen.leaf, pen.scatter, pen.rays)
    rand = pen.rand.uniform
    if i == 0:
        p(0.94, 0, -45, 10, -23, 21, -29, 18, -6, 40, -14, 34, 2, 43, 9, 10, 26, -10, 26, -43, 9, -34, 2, -40, -14, -18, -6, -21, -29, -10, -23)
        l(3, 0.4, 0, 44, 0, -32)
        l(2, 0.32, -31, 1, 0, 21, 32, 1)
    elif i == 1:
        a(30, 0.83, 3.54, 5.9, 27, 0, 10)
        p(0.9, -39, -9, 0, 14, 39, -9)
        p(0, -5, -42, 0, -12, 7, -42)
        for i in range(-4, 5):
            l(1.7, 0.35, 0, 13, i * 8, -23 + abs(i) * 3)
        l(3, 0.7, 0, 11, -4, 40)
    elif i == 2:
        f(0, -7, 38, 33, -1.45)
        l(2, 0.4, -6, 41, 2, -27)
        for y in range(-15, 23, 8):
            l(1.4, 0.33, -17, y - 11, 0, y, 16, y - 10)
    elif i == 3:
        l(3, 0.5, -4, 43, 3, -41)
        for i in range(10):
            f(-15 + i * 0.9, 26 - i * 6, 20 - i, 4, 0.4, 1 - i * 0.04)
            f(15, 26 - i * 6, 20 - i, 4, -0.4, 0.87)
    elif i == 4:
        l(3, 0.4, -31, 42, 26, -38)
        for i in range(9):
            f(-32 + 6 * i, 20 - i * 6, 14, 5, 1.3, 0.6)
            f(-12 + 6 * i, 31 - i * 6, 14, 5, -0.35, 0.8)
    elif i == 5:
        c(40, 0.4)
        c(36, 0.8)
        for i in range(95):
            a(3 + i * 0.37, 0.2, i * 0.22, i * 0.22 + 0.28, 2.4)
        h(16, 28, 37, 2, 1)
    elif i == 6:
        l(6, 0.4, -43, 26, 9, -6, 40, -29)
        l(3, 0.2, -6, 4, -4, -27, 10, -36)
        f(20, 0, 17, 10, 0.4, 0.6)
        f(-15, -19, 16, 10, 0.8, 0.8)
