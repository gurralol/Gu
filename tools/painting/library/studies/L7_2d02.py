# SPDX-License-Identifier: GPL-2.0-or-later
from math import cos, sin, pi, tau
from cutouts import radial

def render(pen, i):
    c, e, r, a = (pen.disc, pen.ellipse, pen.box, pen.arc)
    l, p, s = (pen.line, pen.path, pen.star)
    f, g, h = (pen.leaf, pen.scatter, pen.rays)
    rand = pen.rand.uniform
    if i == 0:
        l(3, 0.63, 0, 0, 11, 45)
        for ang in (0, -1.57, -3.14):
            for m in (-0.35, 0.35):
                e(19, 12, 0.9, 21 * cos(ang + m), 20 * sin(ang + m), ang + m)
    elif i == 1:
        l(2, 0.76, -27, -37, 7, 9, 16, 43)
        for j in range(6):
            f(-27 + j * 6, -15 + j * 8, 18, 6, 1.66 if j % 2 == 0 else 0.7)
    elif i == 2:
        l(3, 0.47, -35, 38, 5, -11)
        f(15, -19, 30, 9, -0.6)
        f(-11, -17, 26, 10, 1.15, 0.84)
        f(14, 11, 26, 9, 0.14, 0.67)
    elif i == 3:
        l(2, 0.81, 4, 43, -5, -34)
        for j in range(26):
            f(-3 + (-1) ** j * 6, 10 - j * 1.55, 13 - j * 0.19, 2, 1.5 + (-1) ** j * 0.67, rand(0.3, 1))
    elif i == 4:
        l(2, 0.67, 0, 45, 0, -38)
        for j in range(20):
            e(3, 8, rand(0.52, 1), (-1) ** j * 5, 18 - j * 2.9, (-1) ** j * 0.59)
    elif i == 5:
        e(25, 41, 0.34)
        for j in range(-2, 3):
            for k in range(-3, 4):
                e(6, 10, rand(0.6, 1), j * 10 + k % 2 * 3, k * 10, 0.15 * j) if abs(k) + abs(j) < 5 else None
    elif i == 6:
        l(4, 0.57, -17, 41, 12, -38)
        for i in range(14):
            for n in (-1, 1):
                l(2, rand(0.44, 1), -13 + i * 1.9, 35 - i * 4.5, -11 + i * 2 + n * (20 - i * 0.85), 17 - i * 4.5)
    elif i == 7:
        for x, y, t in radial(32, 38):
            l(1, 0.59, 0, 0, x, y)
            g(5, 4, 3, 2, 1, x, y)
        c(8, 0.95)
