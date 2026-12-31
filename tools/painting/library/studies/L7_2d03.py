# SPDX-License-Identifier: GPL-2.0-or-later
from math import cos, sin, pi, tau
from cutouts import radial

def render(pen, i):
    c, e, r, a = (pen.disc, pen.ellipse, pen.box, pen.arc)
    l, p, s = (pen.line, pen.path, pen.star)
    f, g, h = (pen.leaf, pen.scatter, pen.rays)
    rand = pen.rand.uniform
    if i == 0:
        e(40, 34, 0.68)
        e(37, 30, 0.97, 0, -3)
        g(32, 31, 23, 4, 0.34)
    elif i == 1:
        p(0.74, -26, -39, 25, -35, 18, -20, 32, 27, 24, 40, -23, 34, -32, -12)
        for j in range(16):
            x = rand(-23, 4)
            y = rand(-32, 33)
            l(2, 0.26, x, y, x + rand(5, 20), y - 3)
    elif i == 2:
        s(9, 38, 24, 0.87)
        for x in (-19, -8, 3, 15):
            l(3, 0.36, x, 19, x + 7, -7, x + 4, -23)
    elif i == 3:
        for j in range(5):
            e(29 - j * 6, 41 - j * 8, 0.42 + j * 0.14, 0, 0, 0.26, 3)
    elif i == 4:
        p(0.62, -37, 34, -6, -5, 2, -38, 11, -22, 27, -37, 24, -15, 43, -6, 16, -2, -18, 43)
        l(5, 0.9, -21, 28, 12, -15)
    elif i == 5:
        for j in range(-4, 5):
            l(5, 0.8, 0, -38, j * 3, 0, j * 7, 16, j * 10, 37)
            l(2, 0.51, j * 7, 16, j * 10, 21)
    elif i == 6:
        l(7, 0.94, -23, -39, 12, -21, -9, 6, 21, 24, 4, 41)
        l(3, 0.61, -9, 6, -34, 29, -25, 38)
    elif i == 7:
        g(260, 42, 30, 6)
        g(120, 31, 24, 4, 0.96)
    elif i == 8:
        g(72, 32, 31, 10, 0.65)
        for x, y, t in radial(13, 31):
            e(9, 6, 0.86, x, y, t)
            e(6, 3, 0.14, x, y, t)
