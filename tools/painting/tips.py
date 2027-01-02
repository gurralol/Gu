# SPDX-License-Identifier: GPL-2.0-or-later
"""Original normalized brush footprints. Generate with Blender's bundled NumPy."""
import numpy as np


def tips(n=256):
    rng = np.random.default_rng(59104)
    axis = np.linspace(-1, 1, n)
    x, y = np.meshgrid(axis, axis)

    def smooth(k):
        source = rng.normal(size=(k, k))
        knots = np.linspace(-1, 1, k)
        rows = [np.interp(axis, knots, row) for row in source]
        return np.array([np.interp(axis, knots, col) for col in np.transpose(rows)]).T

    def edge(distance, width=.026):
        return np.clip(.5-distance/width, 0, 1)

    def scatter(count, lo, hi):
        mask = np.zeros_like(x)
        for i in range(count):
            angle = rng.uniform(0, 2*np.pi)
            r = .82*np.sqrt(rng.random())
            u, v = r*np.cos(angle), r*np.sin(angle)
            radius = rng.uniform(lo, hi)
            dot = edge(np.hypot(x-u, (y-v)*rng.uniform(.8, 1.4))-radius, .012)
            mask = np.maximum(mask, dot*rng.uniform(.4, 1))
        return mask

    grain = smooth(92)
    noise = .041*smooth(12) + .019*smooth(36) + .012*grain
    lines = np.interp(y + .012*np.sin(6*x+4*y), np.linspace(-1, 1, 129), rng.random(129))
    radius = np.hypot(x, y)
    oval = np.hypot(1.6*x, y)
    fibers = edge(np.abs(x)-.27-.18*lines+noise)*edge(np.abs(y)-.81+noise)
    block = (x**4 + y**4)**.25
    return {
        'Gouache': edge(block-.74+noise, .065)*(.91+.08*grain),
        'Flat Bristle': fibers*(.32+.68*lines),
        'Dry Brush': fibers*edge(.65-lines+.12*grain, .19),
        'Filbert': edge(oval-.89+noise*.32, .19)*(.84+.16*lines),
        'Chalk': edge(radius-.79+noise, .31)*(.58+.48*grain),
        'Palette Knife': edge(np.maximum(abs(y)-.74, abs(x-.28*y)-.33+.21*y)+.29*noise),
        'Oil Paint': edge(oval-.83+noise, .09)*(.32+.45*lines+.21*smooth(9)),
        'Watercolor': edge(radius-.79+noise, .13)*(.53+.2*smooth(7)+.4*radius**6),
        'Soft Glaze': np.maximum(1-radius**2, 0)**3,
        'Chisel': edge(np.maximum(abs(x+.44*y)-.155, abs(y)-.75)),
        'Tapered Ink': edge(radius-.89, .055),
        'Edge Highlight': edge(np.hypot(.84*x, 3*y)-.69+noise, .12),
        'Crosshatch': edge(block-.77)*edge(abs(np.sin(10*(x+.48*y)))-.26, .12),
        'Stipple': scatter(93, .018, .078),
        'Speckle': scatter(37, .007, .054),
        'Soft Blender': edge(radius-.7, .55)*(.98-.15*radius),
        'Wet Filbert': edge(oval-.85+noise*.3, .15)*(.72+.28*lines),
        'Loaded Bristle': fibers*(.24+.76*lines),
        'Dry Scumble': edge(block-.74+noise, .09)*(.51+.31*grain+.2*lines),
        'Textured Smudge': edge(oval-.86+noise, .22)*(.28+.72*lines),
    }


def newer(n=256):
    """Tips of the brushes that were added or changed when the library got its five groups."""
    axis = np.linspace(-1, 1, n)
    x, y = np.meshgrid(axis, axis)
    radius = np.hypot(x, y)

    def noise(seed, size, stretch=1):
        """Smooth values from zero to one in cells of the given size. Stretch makes them longer along X."""
        rng = np.random.default_rng(seed)
        total = np.zeros_like(x)
        for octave, weight in ((1, .6), (2, .4)):
            cells = max(4, int(2/size*octave))
            grid = rng.random((cells+3, cells+3))
            u, v = ((axis+1)/2*cells/k for k in (stretch, 1))
            i, j = u.astype(int), v.astype(int)
            a, b = (t*t*(3-2*t) for t in (u-i, (v-j)[:, None]))
            top = grid[j][:, i]*(1-a) + grid[j][:, i+1]*a
            low = grid[j+1][:, i]*(1-a) + grid[j+1][:, i+1]*a
            total += weight*(top*(1-b) + low*b)
        return total

    def step(lo, hi, value):
        t = np.clip((value-lo)/(hi-lo), 0, 1)
        return t*t*(3-2*t)

    def bristles(seed, count, low=.1):
        """The load of each bristle, the same along the whole direction of the stroke."""
        rng = np.random.default_rng(seed)
        load = np.interp(axis, np.linspace(-1, 1, count), rng.random(count))
        return (low + (1-low)*step(.2, .75, load))[:, None]

    def dots(seed, count, sizes, reach=.85):
        rng = np.random.default_rng(seed)
        mask = np.zeros_like(x)
        for _ in range(count):
            angle, r = rng.uniform(0, 2*np.pi), reach*np.sqrt(rng.random())
            size = sizes[0] + (sizes[1]-sizes[0])*rng.random()**2.5
            distance = np.hypot(x-r*np.cos(angle), (y-r*np.sin(angle))*rng.uniform(.85, 1.2))
            mask = np.maximum(mask, step(.012, -.012, distance-size))
        return mask

    rim = .10*(noise(3, .3)-.5)
    ragged = .22*(noise(5, .05, 8)-.5)
    blob = radius + .5*(noise(21, .45)-.5)
    return {
        'Gouache': step(.05, -.05, (x**4+y**4)**.25-.78+1.2*rim),
        'Filbert': step(.16, -.16, np.hypot(1.5*x, y)-.80+.4*rim)*(.86+.14*bristles(81, 30, 0)),
        'Dry Brush': (step(.05, -.05, np.abs(x)-.30+ragged)*step(.10, -.10, np.abs(y)-.82+rim) *
                      step(.30, .75, bristles(91, 64, 0))),
        'Oil Paint': (step(.05, -.05, np.abs(x)-.34+ragged)*step(.04, -.04, np.abs(y)-.84+rim) *
                      bristles(11, 58, .12)),
        'Palette Knife': (step(.02, -.02, np.abs(x)-.10)*step(.012, -.012, np.abs(y)-.88) *
                          (1-step(.72, .78, noise(14, .035, 200))*step(.2, .5, np.abs(y-.1)))),
        'Watercolor': step(.16, -.16, radius-.76+1.6*rim),
        'Soft Glaze': np.maximum(1-radius**2, 0)**2.2,
        'Ink': step(.05, -.05, radius-.93),
        'Chisel': step(.02, -.02, np.abs(x+.5*y)-.13)*step(.02, -.02, np.abs(y)-.80),
        'Pencil': step(.35, -.25, radius-.66),
        'Edge Highlight': (step(.12, -.12, np.hypot(.9*x, 1.25*y)-.66)*bristles(33, 46, .3)),
        'Chalk': step(.10, -.10, np.maximum(np.abs(x), np.abs(y))**.7*radius**.3-.74+2*rim),
        'Spatter': dots(41, 64, (.008, .085)),
        'Hatching': (step(.018, -.018, np.abs(x-.16*y*y+.06)-.046*np.sqrt(np.clip(1-(y/.92)**2, 0, 1))) *
                     (np.abs(y) < .92)),
        'Sponge': step(.05, -.05, blob-.70)*step(.50, .58, noise(22, .085)+.10*step(.7, .1, radius)),
        'Wet Paint': step(.14, -.10, np.hypot(1.25*x, y)-.84+rim)*(.45+.55*bristles(51, 40, 0)),
        'Bristle Blender': (step(.10, -.10, np.abs(x)-.40+ragged)*step(.06, -.06, np.abs(y)-.84+rim) *
                            bristles(61, 44, .0)),
        'Soft Eraser': np.clip(1-radius**2, 0, 1)**1.3,
        'Dry Eraser': step(.06, -.06, np.abs(x)-.42+ragged)*step(.05, -.05, np.abs(y)-.82+rim)*step(.40, .80, bristles(71, 56, 0)),
    }


def masks(source=tips):
    for name, tip in source().items():
        tip = np.clip(tip, 0, 1).astype(np.float32)
        assert np.isfinite(tip).all() and tip.max() > .75 and .001 < tip.mean() < .9, name
        yield name, tip


if __name__ == '__main__':
    assert len({tip.tobytes() for source in (tips, newer) for _, tip in masks(source)}) == 39
