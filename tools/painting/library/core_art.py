# SPDX-License-Identifier: GPL-2.0-or-later
"""Original continuous surface studies and stamp silhouettes for the local offline pack."""
from math import pi, tau

import numpy as np


def grid(size):
    axis = (np.arange(size, dtype=np.float32)+.5)/size
    return np.meshgrid(axis, axis)


def sat(value):
    return np.clip(value, 0, 1)


def noise(rng, size, x, y=None):
    """Periodic Gaussian field. Widths are standard deviations in 512 px texels."""
    y = x if y is None else y
    u = np.fft.fftfreq(size)*size/512
    kernel = np.exp(-2*pi*pi*((y*u[:, None])**2+(x*u[None, :])**2))
    base = np.fft.fft2(rng.standard_normal((size, size), dtype=np.float32))
    field = np.fft.ifft2(kernel*base).real.astype(np.float32)
    return (field-field.mean())/max(field.std(), 1e-6)


def cells(u, v, n, seed):
    """Distance gap between closest and next-closest site in a repeating Voronoi domain."""
    offsets = np.random.default_rng(seed).uniform(.12, .88, (n, n, 2)).astype(np.float32)
    x, y = u*n, v*n
    a, b = np.floor(x).astype(int), np.floor(y).astype(int)
    low = high = np.full_like(u, 100.)
    for j in range(-1, 2):
        for i in range(-1, 2):
            c = offsets[(b+j) % n, (a+i) % n]
            dist = ((x-a-i)-c[:, :, 0])**2 + ((y-b-j)-c[:, :, 1])**2
            high = np.minimum(high, np.maximum(low, dist))
            low = np.minimum(low, dist)
    return (np.sqrt(high)-np.sqrt(low)).astype(np.float32)


# Linear tint, base roughness, metallic response and swatch width in meters.
SURFACES = (
    ((.35, .39, .43), .3, 1., .25), ((.73, .42, .105), .23, 1., .2), ((.68, .69, .68), .41, 1., .25),
    ((.36, .166, .05), .48, 0., .45), ((.68, .42, .18), .53, 0., .36),
    ((.58, .50, .385), .77, 0., .55), ((.30, .30, .29), .86, 0., .8),
    ((.45, .123, .058), .71, 0., .26), ((.745, .79, .76), .14, 0., .18),
    ((.155, .046, .021), .49, 0., .14), ((.59, .43, .255), .84, 0., .085), ((.034, .04, .047), .7, 0., .18),
)


def surface(i, size=512, seed=7):
    """Fixed map set. Each surface has a distinct relief construction and response."""
    tint, rough, metallic, width = SURFACES[i-1]
    u, v = grid(size)
    rng = np.random.default_rng(501*i + seed)
    fine = noise(rng, size, .32)
    broad = noise(rng, size, 22)
    grain = noise(rng, size, 2.3)
    if i == 1:  # rolled steel
        streak = noise(rng, size, 33, .45)
        detail = .045*streak + .016*fine + .018*broad
        height = .044*streak + .02*fine
    elif i == 2:  # lathe-cut brass
        radius = np.hypot(u-.5, v-.5)
        rings = np.sin(radius*tau*109 + np.sin(radius*tau*13))
        detail = .065*rings + .028*broad + .026*fine
        height = .055*rings + .025*grain
    elif i == 3:  # bead-blasted aluminum
        detail = .066*fine + .032*grain + .026*broad
        height = .072*fine + .025*grain
    elif i == 4:
        ripple = np.sin(tau*u)*np.cos(tau*v)
        annual = np.cos(tau*11*v + 5.3*ripple + 3*np.sin(tau*(u+v)) + broad*.28)
        pores = sat((noise(rng, size, 5, .6)-1.4)*1.6)
        detail = .085*annual - .3*pores - .35*sat(annual)**8 + .09*broad
        height = .44*detail + .047*grain
    elif i == 5:
        knot = np.sin(tau*(u-.2))**2 + .33*np.sin(tau*(v-.2))**2
        rings = np.cos(18*np.sqrt(knot+.005)+tau*9*u+.34*broad)
        detail = .052*noise(rng, size, .5, 17) - .31*sat(rings)**3 - .59*np.exp(-41*knot)
        height = .32*detail + .018*fine
    elif i == 6:
        fossils = np.exp(-40*(noise(rng, size, 6)-1.78)**2)
        detail = .081*broad + .067*grain + .158*fossils - .135*sat(1.7*fine-2.2)
        height = .071*grain - .037*fossils + .026*fine
    elif i == 7:
        pits = sat(2.4*(grain-1.42))
        aggregate = sat(noise(rng, size, .78)-1.)
        detail = .14*broad + .095*fine + .26*aggregate - .47*pits
        height = .052*grain + .033*fine - .22*pits
    elif i == 8:
        fines = .28*sat((grain+fine*.27-1.5)*3)
        ridges = np.sin(tau*21*v + broad*.7)
        detail = .086*broad + .06*grain + .045*fine + fines
        height = .027*ridges + .062*grain + .16*fines
    elif i == 9:
        gap = cells(u+.002*grain, v+.004*broad, 8, seed)
        craze = np.exp(-46*gap)
        detail = .027*broad - .32*craze + .01*grain
        height = .011*broad - .051*craze
    elif i == 10:
        gap = cells(u+grain*.002, v+.012*broad, 41, seed)
        hide = np.sqrt(sat(gap*3))
        detail = .23*(hide-.75) + .086*broad + .075*fine
        height = .29*(hide-.7) + .032*grain + .023*fine
    elif i == 11:
        x = (u+.001*grain)*48
        y = (v-.001*grain)*48
        over = np.cos(pi*(x-.5))*np.cos(pi*(y-.5)) > 0
        weave = np.where(over, np.sin(pi*(x % 1)), np.sin(pi*(y % 1)))
        fibers = np.where(over, np.cos(x*tau*3), np.cos(y*tau*3))
        height = .32*(weave-.6) + .042*fibers + .018*fine
        detail = 1.07*height + .041*broad
    else:
        grip = sat(7*(.64 - np.abs(np.sin(tau*5*(u+v)))))
        height = .28*(grip-.5) + .023*grain
        detail = .26*grip + .08*grain + .04*fine
    color = np.clip(np.asarray(tint, np.float32)*(1 + np.clip(detail, -.82, .35))[..., None], .003, .98)
    return dict(color=color, metallic=metallic, height=np.clip(.5+height, .03, .97),
                roughness=np.clip(rough-.29*detail + .025*fine, .08, .93), width=width)


def grunge(i, size=512, seed=7):
    rng = np.random.default_rng(seed+i*11)
    u, v = grid(size)
    fine = noise(rng, size, .35)
    patches = noise(rng, size, 15)
    if i == 1:
        f = (.23+.12*patches)*sat(fine*2-1.) + .6*sat(fine-1.7)
    elif i == 2:
        f = (patches + noise(rng, size, 3)*.65 + fine*.4)*.43+.06
    elif i == 3:
        drops = noise(rng, size, 6)+.07*fine
        f = np.exp(-9*(drops-1.47)**2) + .2*sat(drops-1.47)
    elif i == 4:
        scratches = noise(rng, size, 29, .45)
        f = sat((scratches-1.15)*1.5) * sat(1.6-np.abs(patches))
    elif i == 5:
        fibers = noise(rng, size, .43, 9)
        crossing = noise(rng, size, 7, .65)
        f = sat(fibers-.46)*.72 + sat(crossing-.9)*.58
    elif i == 6:
        gaps = cells(u+fine*.003, v+patches*.012, 8, seed)
        f = sat(.87-6*gaps + .155*fine)*sat(.8+.55*patches)
    elif i == 7:
        f = .44 + .184*patches + .095*noise(rng, size, 5) + .044*fine
    else:
        f = .22 + .24*noise(rng, size, 3, 58) + .11*noise(rng, size, .55, 27) + .035*fine
    return sat(f).astype(np.float32)


def stamp(i, size=512, seed=7):
    u, v = grid(size)
    x, y = 2*u-1, 2*v-1
    r, a = np.hypot(x, y), np.arctan2(y, x)
    rng = np.random.default_rng(seed+i*11)

    def form(distance, feather=.012):
        return sat(.5-distance/feather)

    def line(x1, y1, x2, y2, width):
        dx, dy = x2-x1, y2-y1
        t = sat(((x-x1)*dx+(y-y1)*dy)/(dx*dx+dy*dy))
        return form(np.hypot(x-x1-t*dx, y-y1-t*dy)-width)

    if i == 1:
        d = r*np.cos((a+pi/6) % (pi/3) - pi/6)
        field = form(d-.68)*(.67+.33*form(d-.59)) - .47*form(r-.31)
    elif i == 2:
        field = np.maximum(.44*form(r-.79), np.sqrt(sat(1.-(r/.71)**2)))
    elif i == 3:
        field = form(r-.73)*(.42+.51*form(r-.65))*(1-line(-.36, -.31, .36, .31, .078))
    elif i == 4:
        field = np.maximum.reduce((form(abs(np.hypot(x, y-.5)-.223)-.066), line(-.08, .3, -.08, -.76, .058),
                                   line(.08, .3, .08, -.47, .058), line(.08, -.47, .28, -.66, .058)))
    elif i == 5:
        d = np.hypot(x*.88, y*1.35) + .086*np.sin(5*a) + .046*noise(rng, size, 6)
        field = form(d-.61, .09)*(.58+.33*form(d-.43, .14)+.08*np.cos(8*a))
    elif i == 6:
        d = r+.04*noise(rng, size, 9)
        field = .51*form(d-.47, .26) + .66*np.exp(-56*(d-.545)**2)
    elif i == 7:
        field = sat(1.-np.abs(y-.23*np.cos(x*3.1)+.09*x+.016*noise(rng, size, 4))/.16)*sat((.87-abs(x))/.28)
    elif i == 8:
        field = np.zeros_like(x)
        for k in range(7):
            angle = tau*k/7+.22*rng.random()
            dx, dy = .12*np.cos(angle), .12*np.sin(angle)
            px, py = 0., 0.
            for j in range(6):
                qx, qy = px+dx+rng.uniform(-.06,.06), py+dy+rng.uniform(-.06,.06)
                field = np.maximum(field, line(px, py, qx, qy, .019-.0025*j))
                if j == 2:
                    field = np.maximum(field, line(qx, qy, qx+dy, qy-dx, .009))
                px, py = qx, qy
    elif i < 13:
        field = np.zeros_like(x)
        for k in (-.6, -.2, .2, .6):
            if i == 9:
                st = line(k-.127, 0, k+.127, 0, .051)
            elif i == 10:
                st = np.maximum(line(k-.115, -.18, k+.115, .18, .043), line(k-.115, .18, k+.115, -.18, .043)*.8)
            elif i == 11:
                st = np.maximum(line(k-.18, -.23, k+.17, -.23, .046), line(k-.16, -.23, k-.105, .21, .046))
            else:
                st = line(k-.146, -.066, k+.165, .066, .078)*(.81+.19*np.cos(tau*(x-2*y)*12))
            field = np.maximum(field, st)
    elif i < 17:
        field = np.zeros_like(x)
        for _ in range((180, 34, 11, 0)[i-13]):
            theta, radius = rng.uniform(0, tau), np.sqrt(rng.random())*.76
            dx, dy = x-radius*np.cos(theta), y-radius*np.sin(theta)
            length = rng.uniform(.7, 1.28) * (.023, .074, .089, 0)[i-13]
            z = np.hypot(dx, dy*(1.46 if i == 14 else 1.)) / length
            value = np.exp(-z*z) if i < 15 else np.exp(-3*(z-.64)**2)*.7+np.exp(-24*z*z)
            field = np.maximum(field, value)
        if i == 16:
            field = sat(noise(rng, size, 6)-.55) * sat((.84-r)*10)
    elif i in {17, 20}:
        stem = line(0, -.81, 0, .68, .017)
        if i == 17:
            wd = .405+.099*np.cos((y-.06)*22)
            silhouette = form(np.hypot(x/wd, (y-.077)/.728)-1)
        else:
            silhouette = form(r-.54-.19*np.cos(5*(a-pi/2))-.074*np.cos(3*(a-pi/2)))
        veins = np.zeros_like(x)
        for h in np.arange(-.46, .46, .145):
            veins = np.maximum(veins, form(abs(y-h-abs(x)*.63)-.009))
        field = np.maximum(stem, silhouette*(.68+.21*veins+.08*np.cos(32*y-17*abs(x))))
    elif i in {18, 19}:
        field = line(0, -.82, 0, .77, .025)
        for h in np.linspace(-.61, .66, 10 if i == 18 else 24):
            for side in (-1, 1):
                length = (.82-h)*.34+.072 if i == 18 else (.82-h)*.224+.08
                t = x*side/length
                width = .052*np.sin(t*pi) if i == 18 else .011
                needle = form(abs(y-h-(t*length*.46+.074*t*t))-width)
                field = np.maximum(field, needle*(t > 0)*(t < 1))
    elif i == 21:
        z = np.abs((x+.2) % .4-.2) + abs(y)*.76
        field = form(abs(z-.184)-.024)*form(abs(x)-.804)
    elif i == 22:
        field = np.maximum(form(r-.255), form(.33-r)*form(r-.72-.11*np.cos(8*a))*sat(5*np.cos(16*a)))
    elif i == 23:
        d = r*np.cos((a+pi/4) % (pi/2)-pi/4)
        field = form(d-.54) + form(.08-abs(d-.54))*.1
        field = np.maximum(field, form(r*np.cos(a % (pi/2)-pi/4)-.54))*(1-.8*form(r-.32))
    else:
        s = np.abs(r-.54-.137*np.sin(a*4))
        t = np.abs(r-.54+.137*np.sin(a*4))
        over = np.where(np.cos(a*4)>0, s, t)
        field = np.where(over < .089, form(over-.053), form(np.minimum(s,t)-.053)*.84)
    return (sat(field)*sat((.96-np.maximum(abs(x), abs(y)))*16)).astype(np.float32)


def decal(i, size=512):
    u, v = grid(size)
    x, y = u*2-1, v*2-1
    color = np.zeros((size, size, 3), np.float32)
    color[:] = (.43, .49, .51)
    if i == 1:
        alpha = sat((.88-np.maximum(abs(x), abs(y)*1.6))*128)
        d = np.hypot(abs(x)-.73, abs(y)-.41)
        color[d < .07] = (.099, .11, .13)
        color[d < .047] = (.79, .58, .26)
        color[(np.abs(y) < .18) & (np.abs(x) < .65)] = (.11, .12, .13)
        color[(np.abs(y) < .1) & (np.abs(x) < .55) & ((x+.09) % .18 < .09)] = (.95, .63, .18)
    elif i == 2:
        depth = np.hypot((x+.17) % .34-.17, y)
        alpha = sat((.88-np.maximum(abs(x), abs(y)*4))*128)
        color *= (.46+.67*np.sqrt(sat(1-(depth/.109)**2)))[..., None]
    elif i == 3:
        alpha = sat((.86-np.maximum(abs(x), abs(y)*1.49))*128)
        slots = np.hypot(np.maximum(abs(x)-.592, 0), (y+.098) % .196-.098)
        color[:] = (.17, .24, .26)
        color[slots < .064] = (.54, .62, .69)
        color[(slots < .054) & (abs(y) < .424)] = (.018, .025, .04)
    elif i in {4, 5}:
        stitch = stamp(11 if i == 4 else 10, size)
        alpha = np.maximum(stitch, sat((.86-np.maximum(abs(x), abs(y)*1.34))*128) if i == 4 else 0)
        color[:] = (.21, .088, .027)
        color += stitch[:, :, None]*np.array([.59, .54, .32])
        color *= (.93+.05*np.sin(tau*x*71)*np.cos(tau*y*67))[:, :, None]
    elif i == 6:
        d = abs(y-.12*np.sin(x*5))
        alpha = np.exp(-72*d*d)*sat((.84-abs(x))*4)
        color[:] = (.67, .23, .17)
        color[d < .027] = (.29, .039, .017)
    elif i == 7:
        alpha = stamp(17, size)
        color[:] = (.22, .39, .061)
        color += (alpha**4)[:, :, None]*np.array([.42, .37, .1])
    else:
        r, a = np.hypot(x, y), np.arctan2(y, x)
        petals = np.exp(-130*(r-.48-.21*np.cos(6*a))**2)
        alpha = np.maximum(petals, stamp(22, size)*.9)
        color[:] = (.057, .326, .33)
        color[petals > .1] = (.91, .55, .108)
    return np.dstack((color, alpha)).astype(np.float32)


def lighting(i, size=512):
    u, v = np.meshgrid((np.arange(size*2)+.5)/(size*2), (np.arange(size)+.5)/size)
    elevation, azimuth = (v-.5)*pi, (u-.5)*tau
    z = np.sin(elevation)
    key = np.cos(azimuth-.8)*np.cos(elevation)*np.cos(.64)+z*np.sin(.64)
    if i == 1:
        base = .06 + .15*sat(z+.4)
        panel = sat((.52-abs(azimuth-.8))*39)*sat((.34-abs(elevation-.64))*39)
        rim = sat((.155-abs(azimuth+1.57))*43)*sat((.73-abs(elevation-.28))*34)
        rgb = (base + panel*7.75 + rim*2.7)[..., None]*np.array([1., .984, .961])
    else:
        ground = np.array([.105, .116, .106])
        sky = np.array([.54, .675, .87]) + (np.exp(12*(key-1))*2.7)[..., None]*np.array([1., .92, .8])
        clouds = np.sin(7*azimuth+.5*np.cos(19*elevation))*np.sin(16*elevation)
        t = sat((z+.025)*19)
        rgb = ground + t[..., None]*(sky*(1.+.18*clouds[..., None]*np.cos(elevation[..., None]))-ground)
    return rgb.astype(np.float32)
