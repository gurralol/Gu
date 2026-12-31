# SPDX-License-Identifier: GPL-2.0-or-later
from math import cos, sin, pi, tau
from cutouts import radial

def render(pen, i):
    c, e, r, a = (pen.disc, pen.ellipse, pen.box, pen.arc)
    l, p, s = (pen.line, pen.path, pen.star)
    f, g, h = (pen.leaf, pen.scatter, pen.rays)
    rand = pen.rand.uniform
    if i == 0:
        c(44, 0.46)
        c(36, 0.88)
        r(39, 9, 0.2)
        c(4, 0.25, 0, -23)
    elif i == 1:
        r(27, 69, 0.65, 0, 3)
        r(43, 9, 1, 0, -35)
        for x in (-7, 7):
            l(3, 0.19, x, 0, x, 36)
        r(35, 7, 0.82, 0, 19)
    elif i == 2:
        c(42, 0.8)
        c(34, 0.54)
        c(26, 0.29)
        c(18, 0.06)
    elif i == 3:
        for i in range(38):
            c(42 - i, 0.12 + i * 0.023)
        a(37, 0.85, 3.8, 5.6)
    elif i == 4:
        c(25, 0.8, 0, -12)
        r(23, 44, 0.8, 0, 15)
        c(18, 0.18, 0, -12)
        r(11, 42, 0.18, 0, 10)
    elif i == 5:
        c(43, 0.72)
        c(34, 0.26)
        c(29, 0)
        for x, y, t in radial(6, 22):
            l(4, 0.69, x, y, 0, 0)
    elif i == 6:
        c(40, 0.78)
        a(34, 0.22, 0.21, 5.6, 4)
        a(26, 0.21, 3.32, 8.74, 4)
    elif i == 7:
        l(22, 0.72, -31, 0, 31, 0)
        l(13, 0.13, -31, 0, 31, 0)
        l(2, 1, -29, 9, 30, 9)
    elif i == 8:
        c(42, 0.41)
        c(35, 0.7)
        c(28, 1)
        c(11, 0.75)
        c(6, 0.17)
