# SPDX-License-Identifier: GPL-2.0-or-later
from math import cos, sin, pi, tau
from cutouts import radial

def render(pen, i):
    c, e, r, a = (pen.disc, pen.ellipse, pen.box, pen.arc)
    l, p, s = (pen.line, pen.path, pen.star)
    f, g, h = (pen.leaf, pen.scatter, pen.rays)
    rand = pen.rand.uniform
    if i == 0:
        f(0, 0, 44, 27, -1.23)
        for y in range(-18, 29, 6):
            l(1, 0.31, -14, y - 11, 0, y, 16, y - 9)
    elif i == 1:
        f(0, 0, 42, 38, 1.6)
        a(20, 0.44, 0.44, 2.6, 4)
    elif i == 2:
        l(3, 0.97, -31, 39, 23, -34)
        f(8, -14, 31, 9, -0.9, 0.75)
    elif i == 3:
        s(6, 37, 32, 1)
        s(6, 32, 28, 0.76)
        l(4, 0.98, -28, 0, 29, 0)
    elif i == 4:
        for i in range(-1, 2):
            for j in range(-1, 2):
                p(0.86, i * 26 - 12, j * 25 - 10, i * 26 + 11, j * 25 - 10, i * 26 + 5, j * 25 + 9, i * 26, j * 25 + 5, i * 26 - 7, j * 25 + 10)
    elif i == 5:
        p(0.92, -32, -31, 0, -13, 32, -31, 20, 13, 0, 44, -20, 13)
        p(0.43, -26, -21, 0, -8, 0, 36)
    elif i == 6:
        e(27, 21, 0.88, 0, 12)
        e(11, 14, 0.86, -24, -14, -0.3)
        e(11, 14, 0.81, 0, -23)
        e(11, 14, 0.87, 24, -14, 0.3)
    elif i == 7:
        for j in (-1, 0, 1):
            p(0.87, j * 15 - 13, 41, j * 15 - 10, 15, j * 15 + 6, -39, j * 15, 18)
    elif i == 8:
        for x in range(4):
            e(41 - x * 7, 24 - x * 4, 0.94 - 0.15 * x, 0, 0, 0.32, 4)
    elif i == 9:
        a(35, 0.94, 0.33, 2.87, 7, 0, -17)
        a(35, 0.6, 0.83, 2.33, 4, 0, -6)
