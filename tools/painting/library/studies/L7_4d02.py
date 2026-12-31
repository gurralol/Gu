# SPDX-License-Identifier: GPL-2.0-or-later
from math import cos, sin, pi, tau
from cutouts import radial

def render(pen, i):
    c, e, r, a = (pen.disc, pen.ellipse, pen.box, pen.arc)
    l, p, s = (pen.line, pen.path, pen.star)
    f, g, h = (pen.leaf, pen.scatter, pen.rays)
    rand = pen.rand.uniform
    if i == 0:
        c(28, 0.96)
        h(16, 33, 45, 4, 0.72)
        a(21, 0.33, 1.3, 3.8, 2)
    elif i == 1:
        for x, y, k in ((-19, 4, 22), (3, -11, 24), (26, 4, 17)):
            c(k, 0.93, x, y)
        r(45, 28, 0.93, 2, 11)
        a(14, 0.31, 0.8, 5.9, 4, -4, 4)
        c(6, 0.48, -2, 6)
    elif i == 2:
        p(1, 6, -45, -34, 5, -4, 5, -21, 44, 37, -12, 7, -12, 21, -45)
    elif i == 3:
        for j in range(-3, 4):
            f(j * 11, j % 2 * 13 - 4, 17, 6, 2.0, 1 - 0.1 * abs(j))
    elif i == 4:
        p(0.9, -29, 21, -36, -13, -18, -3, 3, -44, 7, -14, 22, 0, 33, -16, 27, 22, 0, 42)
        f(1, 16, 22, 17, 1.4, 0.33)
    elif i == 5:
        p(0.9, -45, 29, -17, 1, 1, -29, 31, -31, 45, -8, 24, -17, 7, -6, 16, 19, 41, 23, 9, 37)
        a(17, 0.5, 0.7, 3.93, 4, 9, 5)
    elif i == 6:
        for j in range(3):
            a(11 + 4 * j, 0.95, -3.48, 1.1, 4, 10 * j - 4, j * 18 - 16)
            l(4, 0.95, -41, 18 * j - 16, 10 * j - 15 - j * 4, 18 * j - 16)
    elif i == 7:
        s(6, 23, 17, 0.66)
        h(6, 0, 43, 5)
        for x, y, t in radial(6, 31):
            e(7, 7, 0.82, x, y, 0, 2)
        c(8, 0.33)
