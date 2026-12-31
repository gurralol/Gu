# SPDX-License-Identifier: GPL-2.0-or-later
from math import cos, sin, pi, tau
from cutouts import radial

def render(pen, i):
    c, e, r, a = (pen.disc, pen.ellipse, pen.box, pen.arc)
    l, p, s = (pen.line, pen.path, pen.star)
    f, g, h = (pen.leaf, pen.scatter, pen.rays)
    rand = pen.rand.uniform
    if i == 0:
        for k in range(-32, 33, 8):
            l(3, 0.68, k, -37, k, 38)
            l(3, 0.94, -37, k, 37, k)
    elif i == 1:
        r(77, 12, 0.87, 0, -16)
        for k in range(-36, 37, 3):
            l(1.7, rand(0.48, 1), k, -13, k + rand(-8, 8), rand(5, 38))
    elif i == 2:
        for k in range(-28, 29, 6):
            l(3, 0.78, -37, k, rand(-18, -2), k + 2)
            l(3, 0.92, rand(5, 22), k - 1, 39, k)
    elif i == 3:
        for k in range(31):
            l(3, 0.13 + 0.028 * k, k - 19, -39, k - 8, 39)
    elif i == 4:
        a(21, 0.88, 0, 5.48, 10, -8, -3)
        a(21, 0.69, 2.3, 8.48, 8, 7, 1)
        l(8, 0.95, -10, 9, 38, 32)
    elif i == 5:
        for x, y, z in radial(21, 33):
            e(10, 6, 0.86, x, y, z + 0.9, 3)
    elif i == 6:
        for x in range(-30, 34, 15):
            a(8, 0.91, 0, pi, 3, x, -7)
            c(3, 0.63, x, 10)
        l(2, 0.67, -40, -7, 42, -7)
    elif i == 7:
        l(2, 0.81, -34, 19, -9, 5, 18, -12, 39, -9)
        l(1, 0.56, 4, -3, 6, 8, 18, 11)
        g(29, 32, 14, 1, 0.75)
    elif i == 8:
        for x, y, t in radial(8, 22):
            f(x, y, 17, 10, t, 0.84)
        c(8, 0.74)
        c(4, 0.99)
    elif i == 9:
        for j in range(-8, 9):
            l(2.5, rand(0.42, 1), 0, -11, j * 3, rand(22, 41))
        c(9, 0.72, 0, -28, 5)
        r(18, 9, 1, 0, -12)
