# SPDX-License-Identifier: GPL-2.0-or-later
from math import cos, sin, pi, tau
from cutouts import radial

def render(pen, i):
    c, e, r, a = (pen.disc, pen.ellipse, pen.box, pen.arc)
    l, p, s = (pen.line, pen.path, pen.star)
    f, g, h = (pen.leaf, pen.scatter, pen.rays)
    rand = pen.rand.uniform
    if i == 0:
        c(44, 0.42)
        c(40, 0.95)
        p(0.13, -7, -31, 7, -31, 5, -6, 30, -7, 30, 7, 5, 6, 7, 31, -7, 31, -5, 6, -30, 7, -30, -7, -5, -6)
    elif i == 1:
        c(42, 0.65)
        h(36, 36, 41, 2)
        c(32, 1)
        s(6, 23, 20, 0.17)
    elif i == 2:
        c(43, 0.45)
        c(37, 0.86)
        s(6, 30, 12, 0.1)
        c(6, 0.42)
    elif i == 3:
        p(0.74, -44, -29, -17, -22, 0, -1, 17, -22, 44, -29, 36, 8, 0, 19, -36, 8)
        c(17, 1)
        c(10, 0.1)
    elif i == 4:
        for x in (-30, 0, 30):
            p(0.2, x - 16, -23, x, -23, x + 15, 0, x, 23, x - 16, 23, x, 0)
            l(6, 0.6, x - 9, -18, x + 5, 0, x - 9, 18)
    elif i == 5:
        r(74, 76, 0.2)
        r(68, 70, 1)
        l(5, 0.2, -26, 26, 26, 26)
        for x in (-15, 15):
            l(8, 0.2, x, 15, x, -17)
            p(0.2, x - 12, -9, x, -27, x + 12, -9)
    elif i == 6:
        for y in (-15, 15):
            p(0.8, -42, y - 6, 9, y - 6, 9, y - 13, 42, y, 9, y + 13, 9, y + 6, -42, y + 6)
