# SPDX-License-Identifier: GPL-2.0-or-later
from math import cos, sin, pi, tau
from cutouts import radial

def render(pen, i):
    c, e, r, a = (pen.disc, pen.ellipse, pen.box, pen.arc)
    l, p, s = (pen.line, pen.path, pen.star)
    f, g, h = (pen.leaf, pen.scatter, pen.rays)
    rand = pen.rand.uniform
    if i == 0:
        e(35, 43, 0.4)
        e(30, 38, 0.8)
        for x, y, t in radial(23, 1):
            l(2, 1, x * 27, y * 35, x * 32, y * 39)
    elif i == 1:
        p(0.6, -29, -32, 29, -32, 29, 20, 0, 37, -29, 20)
        l(3, 1, -24, -27, -24, 16, 0, 30, 24, 16, 24, -27)
        r(59, 12, 0.2, 0, -24)
        c(4, 1, 0, -22)
    elif i == 2:
        r(34, 88, 0.2)
        for j in range(-36, 41, 8):
            r(14, 5, 1, (-1) ** (j // 8) * 6, j)
        r(24, 17, 0.4, 0, -17)
        r(8, 23, 1, 0, -7)
    elif i == 3:
        r(84, 45, 0.4)
        r(55, 51, 1, 0, 0, 7)
        r(41, 6, 0.8, -7, 0)
        c(4, 0.2, 30)
    elif i == 4:
        r(34, 82, 0.2)
        for y in range(-32, 38, 15):
            c(5, 1, -15, y)
            c(5, 1, 15, y)
            l(3, 0.8, -15, y, 15, y + 9)
            l(3, 0.8, 15, y, -15, y + 9)
    elif i == 5:
        for x in (-21, 21):
            c(19, 0.2, x)
            c(15, 0.6, x)
            l(3, 1, x - 5, -4, x + 5, 4)
            l(3, 1, x - 5, 4, x + 5, -4)
    elif i == 6:
        for x in range(-34, 36, 10):
            e(14, 6, 1, x, -5, 0.5)
            e(14, 6, 0.4, x, 6, -0.5)
    elif i == 7:
        r(73, 39, 0.2)
        for j in range(-27, 32, 7):
            l(4, 0.8, j, -19, j + 6, 21)
        for j in range(-12, 13, 8):
            l(2, 1, -40, j, 42, j + 3)
    elif i == 8:
        c(42, 0.2)
        c(38, 0.4)
        c(31, 0.8)
        s(8, 30, 15, 0.2)
        s(8, 22, 9, 1)
        c(6, 0.4)
