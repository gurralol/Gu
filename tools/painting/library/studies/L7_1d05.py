# SPDX-License-Identifier: GPL-2.0-or-later
from math import cos, sin, pi, tau
from cutouts import radial

def render(pen, i):
    c, e, r, a = (pen.disc, pen.ellipse, pen.box, pen.arc)
    l, p, s = (pen.line, pen.path, pen.star)
    f, g, h = (pen.leaf, pen.scatter, pen.rays)
    rand = pen.rand.uniform
    if i == 0:
        r(78, 13, 0.67)
        for x in range(-35, 20, 5):
            l(2, 0.32, x, -5, x, 5)
        r(21, 26, 1, 22)
        r(12, 17, 0.4, 22)
    elif i == 1:
        c(32, 0.82, 0, 6, 9)
        r(39, 16, 0.91, 0, -30)
        for x in range(-14, 18, 6):
            l(2, 0.32, x, -37, x + 3, -24)
    elif i == 2:
        c(44, 0.81)
        c(26, 0.41)
        c(20, 0)
        for x, y, _ in radial(8, 35):
            c(5, 0, x, y)
    elif i == 3:
        r(86, 61, 0.6)
        for x in range(-32, 39, 11):
            l(5, 0.09, x, -22, x, 22)
            l(2, 0.95, x + 3, -22, x + 3, 22)
    elif i == 4:
        h(4, 6, 43, 5, 0.65, 0.79)
        for k in range(8, 46, 9):
            c(k, 0.96, 0, 0, 3)
    elif i == 5:
        for y in range(-34, 40, 8):
            l(4, 0.86, -37, y, 37, y)
            l(2, 0.36, -37, y + 2, 37, y + 2)
        r(4, 84, 0.64, 26)
    elif i == 6:
        for x in range(-26, 38, 26):
            for y in range(-31, 34, 21):
                s(4, 11, 6, 1, x, y)
    elif i == 7:
        g(35, 36, 31, 4)
        e(32, 20, 0.61, 1, -1, 0.3)
        e(27, 17, 1, 2, -1, 0.3)
        a(14, 0.46, -1.3, 1.8, 3, 9, 2)
