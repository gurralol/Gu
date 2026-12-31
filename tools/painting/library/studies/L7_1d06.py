# SPDX-License-Identifier: GPL-2.0-or-later
from math import cos, sin, pi, tau
from cutouts import radial

def render(pen, i):
    c, e, r, a = (pen.disc, pen.ellipse, pen.box, pen.arc)
    l, p, s = (pen.line, pen.path, pen.star)
    f, g, h = (pen.leaf, pen.scatter, pen.rays)
    rand = pen.rand.uniform
    if i == 0:
        c(32, 0.56)
        c(26, 0.82)
        c(17, 0.23)
        g(38, 33, 32, 3.4, 0.74)
    elif i == 1:
        g(100, 40, 38, 5.6)
        g(22, 12, 16, 6)
    elif i == 2:
        l(11, 0.55, -39, 19, -12, 7, -19, -9, 34, -23)
        for i in range(20):
            x = i * 2.7 - 17
            l(2, 0.96, x, -8 - i * 0.8, x + 4, -13 - i * 0.8 - rand(3, 14))
    elif i == 3:
        p(0.82, -38, 9, 30, -21, 40, -7, -36, 19)
        p(0.24, -32, 7, 28, -19, 32, -13)
    elif i == 4:
        p(0.62, -42, -23, 5, -27, 36, -11, 42, 38, 15, 15, -18, 10)
        l(5, 1, -36, -20, 8, -9, 22, 10, 37, 29)
    elif i == 5:
        l(4, 0.53, -38, 24, 39, -24)
        for i in range(18):
            l(2, 0.97, -39 + i * 4, 24 - i * 2.5, -35 + i * 4, 10 - i * 2.5)
    elif i == 6:
        for k in range(9):
            a(34 + k * 1.6, rand(0.3, 0.96), 3.3 + k * 0.07, 5.7 - k * 0.02, 1.1, 0, 14)
    elif i == 7:
        c(16, 0.72, -19, 11, 5)
        l(5, 0.82, -24, 24, 39, -21)
        l(2, 0.46, -14, 22, 38, -15)
    elif i == 8:
        g(75, 34, 33, 10, 0.5)
        g(32, 23, 21, 6, 0.87)
