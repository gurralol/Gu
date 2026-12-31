# SPDX-License-Identifier: GPL-2.0-or-later
from math import cos, sin, pi, tau
from cutouts import radial

def render(pen, i):
    c, e, r, a = (pen.disc, pen.ellipse, pen.box, pen.arc)
    l, p, s = (pen.line, pen.path, pen.star)
    f, g, h = (pen.leaf, pen.scatter, pen.rays)
    rand = pen.rand.uniform
    if i == 0:
        e(28, 38, 0.85)
        r(48, 37, 0.9, 0, 9)
        a(23, 0.36, 0.25, 2.94, 3, 0, 4)
    elif i == 1:
        a(36, 0.97, 3.34, 6.11, 4, 0, 17)
        a(38, 0.51, 3.9, 5.5, 2, 1, 13)
    elif i == 2:
        p(0.77, -41, 21, -4, -1, 28, -9, 41, -22, 27, -16, 9, -14, -2, -5)
        l(1, 0.96, -27, 14, 24, -14)
    elif i == 3:
        for j in range(80):
            x = rand(-31, 31)
            y = rand(-25, 25)
            l(2, rand(0.39, 1), x, y, x + rand(-2, 6), y - 6)
    elif i == 4:
        for x, y, t in radial(22, 1):
            a(24, rand(0.42, 0.94), t, t + 1.62, 1.8, -y * 15, x * 15)
    elif i == 5:
        for i in range(26):
            x = rand(-15, 16)
            l(2, rand(0.32, 0.96), x, -37, x - 11, rand(1, 14), x - 7, rand(26, 41))
    elif i == 6:
        for j in range(-7, 8):
            f(4 * j, abs(j) ** 1.35, 15, 3, 0.39 + j * 0.07, rand(0.62, 1))
    elif i == 7:
        for j in range(-5, 6):
            a(34, 1 - j * 0.04, 2.9 + j * 0.03, 4.14 + j * 0.13, 1.9, 17 + j * 4, 20)
        l(3, 0.59, -24, 24, 24, 24)
    elif i == 8:
        for x, y, t in radial(38, 28):
            f(x, y, rand(9, 18), 4, t + 0.41, rand(0.46, 1))
