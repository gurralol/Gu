# SPDX-License-Identifier: GPL-2.0-or-later
from math import cos, sin, pi, tau
from cutouts import radial

def render(pen, i):
    c, e, r, a = (pen.disc, pen.ellipse, pen.box, pen.arc)
    l, p, s = (pen.line, pen.path, pen.star)
    f, g, h = (pen.leaf, pen.scatter, pen.rays)
    rand = pen.rand.uniform
    if i == 0:
        a(37, 1, 0.78, 6.6, 5)
        for x, y, t in radial(44, 37):
            g(6, 6, 6, 2, 1, x, y)
    elif i == 1:
        l(5, 0.2, -39, -18, -10, -8, -4, 12, 8, 10, 37, 24)
        l(2, 0.8, -39, -22, -9, -11, -2, 8, 10, 6, 37, 20)
        l(3, 0.4, -4, 12, -12, 28, -33, 31)
    elif i == 2:
        l(21, 0.4, -21, -40, 14, -10, -9, 21, 12, 40)
        for j in range(-5, 6):
            e(7, 4, 1, rand(-5, 5) + (10 if abs(j) < 3 else -8), j * 7, 0.38)
    elif i == 3:
        for k in range(5):
            e(43 - 7 * k, 19 - 3 * k, 1, 0, k * 2, 0.1, 2)
        e(5, 2, 0.6, 13, -24)
    elif i == 4:
        p(0.4, -39, -15, -19, -41, 31, 17, 34, 40, 18, 31)
        for i in range(9):
            e(9, 4, 0.8, -30 + i * 7, -18 + i * 6, 0.95)
        g(37, 16, 19, 4, 0.6, 17, 20)
    elif i == 5:
        e(15, 19, 0.4, -2, 21)
        e(21, 13, 0.4, 1, -13)
        for x in range(-15, 19, 8):
            c(5, 0.4, x, -33 + abs(x) * 0.31)
        g(40, 34, 38, 3, 0.4)
    elif i == 6:
        l(2, 0.4, 0, -40, -6, -8, 5, 12, 3, 41)
        for x, y in ((-21, -11), (17, -26), (-14, 28), (22, 18)):
            s(5, 10, 5, 0.4, x, y)
    elif i == 7:
        s(10, 44, 25, 1)
        s(10, 34, 17, 0.6)
        h(10, 12, 24, 2, 1)
        c(10, 1)
    elif i == 8:
        for x, y, t in radial(24, 40):
            l(2, 0.6, 0, 13, x, y)
            l(1, 1, 0, 13, x - 2, y + 3)
        e(10, 7, 0.4, 0, 15)
