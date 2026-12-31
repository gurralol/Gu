# SPDX-License-Identifier: GPL-2.0-or-later
from math import cos, sin, pi, tau
from cutouts import radial

def render(pen, i):
    c, e, r, a = (pen.disc, pen.ellipse, pen.box, pen.arc)
    l, p, s = (pen.line, pen.path, pen.star)
    f, g, h = (pen.leaf, pen.scatter, pen.rays)
    rand = pen.rand.uniform
    if i == 0:
        e(38, 28, 0.54, 0, 0, 0.64)
        e(33, 22, 0.86, 0, 1, 0.64)
        l(2, 0.35, -23, -17, 3, -4, -11, 12)
    elif i == 1:
        h(6, 0, 44, 4)
        for x, y, t in radial(6, 24):
            for k in (-0.74, 0.74):
                l(3, 0.82, x, y, x + 17 * cos(t + k), y + 17 * sin(t + k))
    elif i == 2:
        for x in range(-34, 37, 14):
            p(rand(0.56, 1), x - 7, -27, x + 8, -27, x + 1, rand(5, 41))
            l(2, 0.98, x, -25, x, -1)
    elif i == 3:
        e(32, 27, 0.56)
        a(26, 1, 3.8, 5.4, 6)
        a(28, 0.22, 0.5, 2.9, 5)
        g(21, 37, 29, 4, 0.57)
    elif i == 4:
        e(23, 16, 0.91, 0, 17)
        for x in (-30, -11, 11, 30):
            e(9, 13, 0.83, x, -27 + abs(x) * 0.49, x * 0.013)
    elif i == 5:
        e(15, 35, 0.89, -15, 0, 0.2)
        e(15, 35, 0.76, 15, 0, -0.2)
        c(8, 0.56, -23, 36)
        c(8, 0.52, 23, 36)
    elif i == 6:
        for x, y in ((-17, 21), (14, -18)):
            l(4, 0.8, x, y + 14, x, y - 18)
            l(4, 0.93, x - 18, y - 16, x, y, x + 18, y - 16)
    elif i == 7:
        e(41, 32, 0.91, 0, 9)
        e(32, 25, 0.15, 0, 14)
        g(44, 40, 13, 5, 0.65, 0, 27)
    elif i == 8:
        for i in range(11):
            x = 11 * sin(i * 0.56)
            y = i * 7 - 35
            l(2, 0.92, x - 9, y - 4, x - 2, y + 2)
            l(2, 0.72, x + 9, y - 4, x + 2, y + 2)
