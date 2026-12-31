# SPDX-License-Identifier: GPL-2.0-or-later
from math import cos, sin, pi, tau
from cutouts import radial

def render(pen, i):
    c, e, r, a = (pen.disc, pen.ellipse, pen.box, pen.arc)
    l, p, s = (pen.line, pen.path, pen.star)
    f, g, h = (pen.leaf, pen.scatter, pen.rays)
    rand = pen.rand.uniform
    if i == 0:
        for j in range(-2, 3):
            l(2, 0.9, -36, 3, -7, j * 6, 39, j * 14)
    elif i == 1:
        for i in range(-7, 8):
            l(rand(1, 3), rand(0.35, 0.9), i * 5, rand(-18, -5), i * 5 + 3, 0, i * 5, rand(6, 23))
    elif i == 2:
        for i in range(34):
            e(19 - 0.48 * i, 30 - 0.65 * i, 0.05 + 0.027 * i, 0, 0, 0.51)
    elif i == 3:
        g(43, 38, 28, 5)
    elif i == 4:
        g(44, 23, 18, 10, 0.81)
        g(19, 17, 13, 9, 0.96, 13, 8)
        c(3, 0.67, -27, 23)
    elif i == 5:
        a(57, 0.92, 0.79, 2.38, 3, 1, -46)
        a(59, 0.72, 2.54, 3.54, 3, 43, -5)
        l(2, 0.54, -34, 23, 4, 0, 37, -12)
    elif i == 6:
        for i in range(10):
            a(6 + i * 3.6, 0.82, -1 + i * 0.36, 4.52 + i * 0.15, 1.8)
        a(3, 0.57, 1.2, 6)
    elif i == 7:
        for i in range(4):
            a(46 + i * 6, 0.86 - i * 0.13, 3.89, 5.51, 2, 0, 42)
    elif i == 8:
        for i in range(-2, 3):
            a(35, 0.81, 4.04, 5.4, 1.7, -1, 35 + i * 6)
        g(17, 30, 24, 1.5, 0.51)
