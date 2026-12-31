# SPDX-License-Identifier: GPL-2.0-or-later
from math import cos, sin, pi, tau
from cutouts import radial

def render(pen, i):
    c, e, r, a = (pen.disc, pen.ellipse, pen.box, pen.arc)
    l, p, s = (pen.line, pen.path, pen.star)
    f, g, h = (pen.leaf, pen.scatter, pen.rays)
    rand = pen.rand.uniform
    if i == 0:
        for j in range(-8, 9):
            l(2, 0.91, 0, 41, j * 2, 15, j * 4, -5, j * 5, -32 + abs(j) * 2)
            l(1, 0.63, j * 4, -5, j * 4 + 9, -25)
        l(4, 0.78, 0, 43, 0, -43)
    elif i == 1:
        g(95, 40, 38, 5)
        g(90, 38, 36, 2, 0.48)
    elif i == 2:
        p(0.91, -37, 24, -15, -33, 34, -20, 41, 0, 10, 34)
        p(0.37, -37, 24, -15, -33, 2, -1)
        p(0.64, 41, 0, 2, -1, 10, 34)
    elif i == 3:
        for j in (1, -1, 0):
            x = j * 28
            p(0.85, x - 11, 23, x - 10, -24 + abs(x) * 0.68, x, -44 + abs(x) * 0.63, x + 11, -23 + abs(x) * 0.66, x + 13, 33, x - 7, 35)
            l(3, 0.36, x, -35 + abs(x) * 0.63, x, -13 + abs(x) * 0.57, x + 5, 28)
    elif i == 4:
        p(0.84, -41, -11, 11, -25, 41, -5, 17, 22, -31, 31)
        l(5, 0.39, -33, 21, 17, 11, 34, -5)
        l(2, 0.55, -30, 10, 19, 1)
    elif i == 5:
        s(7, 39, 32, 0.73, angle=0.22)
        g(82, 31, 27, 4, 0.97)
        p(0.28, -39, 12, -14, 19, 22, 10, 10, 32, -21, 34)
    elif i == 6:
        for x, y, t in radial(9, 30):
            e(13, 9, rand(0.6, 1), x, y, t + 1.57)
        e(16, 12, 0.97, 0, 0, 0.4)
    elif i == 7:
        h(31, 2, 33, 1.6, 0.6)
        g(135, 38, 36, 5)
        c(10, 0.65)
    elif i == 8:
        p(0.74, -42, -14, -6, -28, 31, -13, 36, 18, 12, 35, -24, 23)
        e(34, 8, 0.95, -6, -15, 0.08)
        e(27, 4, 0.3, -9, -18, 0.08)
