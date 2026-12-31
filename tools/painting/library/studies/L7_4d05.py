# SPDX-License-Identifier: GPL-2.0-or-later
from math import cos, sin, pi, tau
from cutouts import radial

def render(pen, i):
    c, e, r, a = (pen.disc, pen.ellipse, pen.box, pen.arc)
    l, p, s = (pen.line, pen.path, pen.star)
    f, g, h = (pen.leaf, pen.scatter, pen.rays)
    rand = pen.rand.uniform
    if i == 0:
        s(17, 44, 36, 0.76)
        c(32, 0.97)
        c(25, 0.65)
        s(3, 19, 7, 1)
    elif i == 1:
        c(17, 1, -22, -12, 7)
        l(7, 0.97, -10, -5, 38, 27)
        l(6, 0.84, 30, 19, 39, 7)
        l(5, 0.9, 19, 10, 25, 2)
    elif i == 2:
        e(25, 27, 0.82, 0, -5)
        p(0.96, -22, -6, 22, -6, 35, 22, -35, 22)
        c(9, 0.57, 0, 31)
        c(7, 0.64, 0, -33, 5)
    elif i == 3:
        p(0.53, -42, 5, 2, -23, 41, 0, 35, 25, 2, 0, -33, 24)
        p(0.97, -42, -20, 41, -17, 41, 2, -42, 6)
    elif i == 4:
        c(19, 0.94, -15, -9)
        c(19, 0.94, 15, -9)
        p(0.94, -33, -2, 33, -2, 0, 37)
        s(4, 13, 6, 0.35)
        c(7, 0.51, 0, -34, 4)
    elif i == 5:
        s(3, 46, 23)
        s(3, 31, 15.5, 0)
    elif i == 6:
        for x, y, t in radial(3, 12):
            e(27, 14, 0.9, x, y, t, 5)
        c(9, 0.47)
    elif i == 7:
        l(7, 0.97, -39, 36, -39, -38, 37, -38, 37, 2, -9, 2, -9, -17, 15, -17)
        l(5, 0.75, -19, 36, -19, 19, 37, 19)
