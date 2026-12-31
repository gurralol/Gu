# SPDX-License-Identifier: GPL-2.0-or-later
from math import cos, sin, pi, tau
from cutouts import radial

def render(pen, i):
    c, e, r, a = (pen.disc, pen.ellipse, pen.box, pen.arc)
    l, p, s = (pen.line, pen.path, pen.star)
    f, g, h = (pen.leaf, pen.scatter, pen.rays)
    rand = pen.rand.uniform
    if i == 0:
        e(21, 24, 0.8, 0, 14)
        for x in range(-18, 20, 12):
            e(4, 20 - abs(x * 0.3), 0.96, x, -20, x * 0.009)
        e(6, 21, 0.69, -27, 4, -0.4)
        g(83, 27, 32, 2)
    elif i == 1:
        a(34, 0.57, 0.6, 6.51, 4)
        a(37, 0.86, 2.9, 5.8, 4)
        g(37, 38, 33, 4, 0.63)
    elif i == 2:
        l(6, 0.75, -40, -34, 41, -32)
        for x in (-31, -14, -7, 9, 30):
            y = rand(-15, 36)
            l(4, 0.78, x, -33, x, y)
            c(5, 0.95, x, y)
    elif i == 3:
        for j in range(37):
            y = rand(-21, 32)
            l(rand(0.8, 3), rand(0.18, 0.96), rand(-41, -15), y, rand(6, 43), y - 13)
    elif i == 4:
        a(29, 0.72, 0.24, 2.9, 6, 0, -26)
        l(4, 0.63, 0, 1, -1, 25)
        e(5, 9, 0.95, -2, 31)
        g(23, 21, 17, 3, 0.62, 3, 13)
    elif i == 5:
        l(6, 0.4, -41, 0, 40, 0)
        l(2, 0.96, -41, 1, 40, 1)
        g(140, 42, 5, 1.6)
    elif i == 6:
        c(33, 0.6)
        c(30, 0.4)
        c(26, 0.71)
        r(6, 32, 0.48, -4, -3)
        r(22, 5, 0.49, -4, -3)
    elif i == 7:
        p(0.86, -42, -9, 6, -9, 6, -25, 44, 0, 6, 25, 6, 10, -42, 10)
        l(3, 0.31, -33, 0, 11, 0)
    elif i == 8:
        c(10, 0.68, 0, -31, 6)
        l(10, 1, 0, -19, 0, -9, 13, 5, 12, 23, -3, 35, -19, 29, -24, 14)
