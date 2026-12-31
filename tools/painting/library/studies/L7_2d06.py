# SPDX-License-Identifier: GPL-2.0-or-later
from math import cos, sin, pi, tau
from cutouts import radial

def render(pen, i):
    c, e, r, a = (pen.disc, pen.ellipse, pen.box, pen.arc)
    l, p, s = (pen.line, pen.path, pen.star)
    f, g, h = (pen.leaf, pen.scatter, pen.rays)
    rand = pen.rand.uniform
    if i == 0:
        g(122, 40, 34, 4)
        s(16, 39, 13, 0.83)
        c(17, 1)
    elif i == 1:
        s(8, 41, 33, 0.82)
        l(2, 0.33, -26, -10, -1, -5, 21, 21)
        l(3, 0.56, -1, -5, 11, -34)
    elif i == 2:
        for i in range(14):
            l(4, 0.97 - i * 0.062, -42, 10 + i, -7, -13 + i * 2, 38, -6 + i * 2)
    elif i == 3:
        for i in range(24):
            y = rand(-25, 29)
            x = rand(-40, -20)
            l(rand(1, 3), rand(0.41, 0.95), x, y, 1, y / 2, rand(14, 41), y - 8)
    elif i == 4:
        for i in range(6):
            e(41 - i * 6, 7 - i, 0.9 - i * 0.09, 0, i * 10 - 25, -0.11, 2)
    elif i == 5:
        p(0.75, -24, 2, 0, -41, 24, 2)
        c(26, 0.75, 0, 10)
        a(19, 1, 1.4, 2.7, 4, 0, 10)
        e(3, 7, 0.25, -11, -3, 0.41)
    elif i == 6:
        for i in range(22):
            c(rand(2, 9), rand(0.5, 1), -39 + i * 3.5, rand(-14, 14), 2)
    elif i == 7:
        l(2, 1, -25, 41, 19, -41)
        for i in range(10):
            x = -22 + i * 4
            y = 33 - i * 7
            l(2, 0.76, x - 12, y - 19, x, y, x + 26, y)
            l(1, 0.95, x + 8, y - 7, x + 14, y, x + 6, y + 5)
