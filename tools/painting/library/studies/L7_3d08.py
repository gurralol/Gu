# SPDX-License-Identifier: GPL-2.0-or-later
from math import cos, sin, pi, tau
from cutouts import radial

def render(pen, i):
    c, e, r, a = (pen.disc, pen.ellipse, pen.box, pen.arc)
    l, p, s = (pen.line, pen.path, pen.star)
    f, g, h = (pen.leaf, pen.scatter, pen.rays)
    rand = pen.rand.uniform
    if i == 0:
        p(0.2, -45, -18, -18, -6, 9, -9, 41, 4, 3, 0, -19, 8)
    elif i == 1:
        e(35, 11, 0.8)
        p(0.8, -35, -1, -11, -15, 0, -10, 11, -15, 35, -1)
        l(2, 0.2, -29, 0, 29, 0)
    elif i == 2:
        s(3, 38, 13, 0.6)
        s(3, 22, 8, 1, angle=1.57)
        c(6, 0.2)
    elif i == 3:
        g(210, 35, 21, 3, 0.43)
        for j in range(-26, 30, 5):
            l(2, 0.2, j, 0, j + 2, 11)
    elif i == 4:
        for n in (-17, 0, 17):
            p(0.8, n - 8, 35, n - 9, 11, n + 16, -37, n + 3, 8)
            l(2, 0.2, n - 6, 21, n + 4, -8)
    elif i == 5:
        for j in range(-2, 3):
            f(j * 16, 0, 24, 10, 1.2, 0.6 if j % 2 else 0.8)
        r(84, 9, 0.4, 0, -17)
    elif i == 6:
        for j in range(29):
            x = rand(-31, 27)
            y = rand(-25, 25)
            s(6, 10, 8, 0.6, x, y)
            s(6, 8, 6, 1, x, y)
    elif i == 7:
        s(6, 42, 37, 0.2)
        s(6, 36, 32, 0.6)
        s(5, 25, 11, 1)
        c(7, 0.4)
