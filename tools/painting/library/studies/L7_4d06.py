# SPDX-License-Identifier: GPL-2.0-or-later
from math import cos, sin, pi, tau
from cutouts import radial

def render(pen, i):
    c, e, r, a = (pen.disc, pen.ellipse, pen.box, pen.arc)
    l, p, s = (pen.line, pen.path, pen.star)
    f, g, h = (pen.leaf, pen.scatter, pen.rays)
    rand = pen.rand.uniform
    if i == 0:
        r(78, 78, 0.39)
        l(6, 0.94, -32, 30, -32, -31, 31, -31, 31, 31, -15, 31, -15, -13, 13, -13, 13, 12, 2, 12)
    elif i == 1:
        for x in (-26, 0, 26):
            a(13, 1, pi, tau, 4, x)
            l(4, 0.82, x - 13, 0, x - 13, 29)
        l(4, 0.9, -42, 29, 42, 29)
    elif i == 2:
        g(64, 39, 37, 6)
        g(44, 23, 21, 12, 0.98)
    elif i == 3:
        for i in range(39):
            l(1.7, rand(0.24, 1), rand(-6, 6), 25, rand(-43, 43), rand(-38, 6))
    elif i == 4:
        p(0.93, -42, -26, 42, -26, 42, 27, 34, 16, 25, 27, 13, 19, 0, 31, -11, 16, -24, 36, -34, 17, -42, 28)
    elif i == 5:
        for j in range(8):
            e(21, 7, rand(0.36, 1), rand(-19, 20), rand(-29, 27), rand(-1, 0.8))
    elif i == 6:
        for j in range(-6, 7):
            l(rand(1, 4), rand(0.52, 1), rand(-42, -17), j * 5, rand(14, 43), j * 5)
    elif i == 7:
        s(13, 42, 18)
        s(8, 24, 16, 0.47, angle=0.41)
        c(12, 0)
    elif i == 8:
        e(42, 29, 0.92, 0, -6)
        p(0.92, -19, 16, -27, 39, 3, 16)
        for i in (-1, 0, 1):
            c(4, 0.23, 15 * i, -4)
