# SPDX-License-Identifier: GPL-2.0-or-later
"""Periodic analytic relief profiles for machining, ornament and woven surfaces."""

import numpy as np
from .material_nodes import operation, param
from .material_sources import SCALAR, stripes

# Enum order is serialized in .blend files. Append only.
PROFILES = (
    'DISC', 'RING', 'HEXAGON', 'DIAMOND', 'SLOT', 'PANEL', 'CROSS', 'STAR', 'SPROCKET', 'STUD',
    'RIB', 'THREAD', 'CHEVRON', 'HERRINGBONE', 'LATTICE', 'BRAID', 'LINKS', 'TRUSS', 'CIRCUIT',
    'SINE', 'FAN', 'CONCENTRIC', 'SUNBURST', 'SPIRAL', 'SCALLOP', 'SCALE', 'ARCH', 'LEAF',
    'FERN', 'NEEDLE', 'FEATHER', 'FUR', 'FLAME', 'PETALS', 'FLOWER', 'FROND', 'WAVES', 'CLOUD',
    'PAISLEY', 'KNOT', 'FRET', 'LOOP', 'TWILL', 'WEAVE', 'CABLE', 'TARTAN', 'LACE', 'STITCH',
    'ZIPPER', 'BUTTON', 'TOOTH', 'PAW', 'TENDRIL', 'PEBBLE', 'BURST', 'DROP', 'BLADES', 'CHIP',
)


def band(value, radius):
    return np.clip(1.-np.abs(value)/radius, 0., 1.)


def profile(key, u, v, width):
    """Return a continuous height or rounded relief in [0, 1] over one repeat."""
    x = u - np.floor(u) - .5
    y = v - np.floor(v) - .5
    a, b = np.abs(x), np.abs(y)
    r = np.hypot(x, y)
    angle = np.arctan2(y, x)
    w = width
    pi = np.pi
    tau = 2*pi
    sin, cos = np.sin, np.cos

    def inside(d, edge):
        return np.clip(.5 - d/edge, 0., 1.)

    def stripe(distance):
        return band(distance, w)

    def wave(phase):
        return .5 + .5*cos(tau*phase)

    def petal(n):
        return .27+.119*cos(n*angle)

    def lozenge(dx, dy, length):
        return band(np.hypot(np.maximum(0., np.abs(dx)-length), dy), w)

    match key:
        case 'DISC':
            return inside(r-.1-w, w*.5)
        case 'RING':
            return stripe(r-.31)
        case 'HEXAGON':
            return inside(np.maximum(a, a*.5+b*.8660254)-.25-w*.55, w*.42)
        case 'DIAMOND':
            return inside(1.63*a+b-.32-w*.6, w)
        case 'SLOT':
            return lozenge(x, y, .28)
        case 'PANEL':
            return inside(np.maximum(a, b)-.44+w*.45, w*.65)
        case 'CROSS':
            return inside(np.maximum(np.minimum(a, b)-w, np.maximum(a, b)-.38), w*.45)
        case 'STAR':
            return inside(r-.26-.12*cos(5*angle), w)
        case 'SPROCKET':
            return inside(r-.38-.047*np.tanh(5*cos(12*angle)), w*.3)*inside(.18-r, w*.4)
        case 'STUD':
            return np.sqrt(np.maximum(0., 1.-(r/(.16+w))**2))
        case 'RIB':
            return stripe(y)
        case 'THREAD':
            return ((v-u) % 1.)**(.5+6*w)
        case 'CHEVRON':
            return stripe((y+a+.25) % 1.-.5)
        case 'HERRINGBONE':
            return np.maximum(stripe((2*y+2*a+.5) % 1.-.5), stripe(a-.49)*.6)
        case 'LATTICE':
            return stripe(a-b)
        case 'BRAID':
            return np.maximum(stripe(y-.24*sin(tau*x))*(.8+.2*cos(tau*x)),
                              stripe(y+.24*sin(tau*x))*(.8-.2*cos(tau*x)))
        case 'LINKS':
            return np.maximum(stripe(np.hypot(np.maximum(0., a-.18), b)-.18),
                              .72*stripe(np.hypot(np.maximum(0., .32-a), b)-.095))
        case 'TRUSS':
            return np.maximum(stripe(b-.35), stripe(.7-1.4*a-b-.35))
        case 'CIRCUIT':
            line = np.maximum(0., y-.12)-np.maximum(0., y-.34)
            return np.maximum(stripe(a-.14-line), stripe(np.hypot(a-.14, y+.22)-.1))
        case 'SINE':
            return wave(y+.32*sin(tau*x))**(.4+10*w)
        case 'FAN':
            return np.maximum(0., cos(13*angle))*inside(r-.44, w)*inside(.06-r, w)
        case 'CONCENTRIC':
            return wave(r*5)**(.5+6*w)
        case 'SUNBURST':
            return inside(cos(16*angle)-.04, w*3)
        case 'SPIRAL':
            return inside(r-.43, w)*wave(r*5-angle/tau)
        case 'SCALLOP':
            return stripe(y+.18-1.35*x*x)
        case 'SCALE':
            return inside(r+.35*y-.29, w)*np.clip(.65-y*1.6, 0., 1.)
        case 'ARCH':
            return stripe(np.hypot(x, np.maximum(y, 0.))-.32)
        case 'LEAF':
            return inside(a-.24+.26*(y*2.35)**2, w*.6)*(.62+.38*stripe(x))
        case 'FERN':
            return np.maximum(stripe(x), stripe((6*y-3*a+.5) % 1.-.5)*inside(a-.39+.6*b, w))
        case 'NEEDLE':
            return lozenge(.8*x+.6*y, .6*x-.8*y, .35)
        case 'FEATHER':
            return inside(np.hypot(1.8*x, y)-.4, w)*np.maximum(stripe(x), .33+.58*wave(y*8.-a*5))
        case 'FUR':
            return stripe(np.abs(x-.16*sin(4*y)))*inside(a+b*.44-.28, w)*(y+.5)
        case 'FLAME':
            return inside(np.abs(x-.12*sin(9*y))+.64*(y+.17)**2+.13*y-.19, w)
        case 'PETALS':
            return stripe(r-petal(6))
        case 'FLOWER':
            return np.maximum(inside(r-petal(8), w)*.69, stripe(r-.105))
        case 'FROND':
            return stripe(y+.3*cos(x*8))*inside(a-.4, w)
        case 'WAVES':
            return np.maximum(stripe(y+.23*cos(tau*x)), stripe(y+.21*cos(tau*x)-.15)*.64)
        case 'CLOUD':
            return inside(y+.06-.31*cos(x*4)-.06*cos(x*21), w)*inside(b-.33, w)
        case 'PAISLEY':
            return stripe(np.hypot(x-.147*sin(y*5), y+.078)+.41*y-.251)
        case 'KNOT':
            return stripe(np.abs(y)-.27*np.abs(sin(tau*x)))
        case 'FRET':
            return stripe(np.maximum(a, b)-.24)*inside(np.minimum(x, y)-.14, w)
        case 'LOOP':
            return stripe(np.hypot(x+.045*sin(y*8), y*.58)-.23)
        case 'TWILL':
            return np.where((np.floor(u)+np.floor(v)) % 3 < 1, wave(x), wave(y))**(.3+6*w)
        case 'WEAVE':
            return np.where((np.floor(u)+np.floor(v)) % 2 < 1, wave(y), wave(x))**(.5+5*w)
        case 'CABLE':
            return np.maximum(stripe(x-.21*cos(tau*y))*(.73+.27*sin(tau*y)),
                              stripe(x+.21*cos(tau*y))*(.73-.27*sin(tau*y)))
        case 'TARTAN':
            return .48*(stripe(x)+stripe(y))+.25*(band(a-.3, w*.4)+band(b-.3, w*.4))
        case 'LACE':
            return np.maximum(stripe(r-.47), stripe(np.hypot(.5-a, .5-b)-.21))
        case 'STITCH':
            return lozenge(x, y-.15*x, .29)*(1.-.63*a)
        case 'ZIPPER':
            return np.maximum(lozenge(x-.14, y, .17), lozenge(x+.14, b-.5, .17))
        case 'BUTTON':
            return np.maximum(stripe(r-.36), inside(r-.34, w)*.59*inside(.069-np.hypot(a-.102, b-.102), w*.3))
        case 'TOOTH':
            return inside(np.maximum(a+.29*y-.155, b-.36), w)
        case 'PAW':
            pads = np.minimum(np.hypot(a-.126, y-.27), np.hypot(a-.344, y-.13))
            return inside(np.minimum(np.hypot(x, y+.16)-.211, pads-.096), w)
        case 'TENDRIL':
            return np.maximum(stripe(x+.24*cos(y*6.283)), stripe(a-.09-.19*cos(y*12))*.67)
        case 'PEBBLE':
            return inside(r+.028*sin(3*angle)+.024*cos(5*angle)-.37, w)*np.clip(1.2-1.6*r, 0., 1.)
        case 'BURST':
            return inside(r-.195-.111*cos(angle*8)-.052*sin(angle*13), w*.47)
        case 'DROP':
            return inside(np.hypot(x, y+.1)+.47*y-.21, w)
        case 'BLADES':
            return stripe(np.abs(x)-(.15+.3*y))*(.5-y)
        case 'CHIP':
            return inside(np.maximum(a, b)-.28+.079*sin(angle*6)+.041*sin(angle*11), w)
    raise ValueError("Choose a supported motif")


@operation('MOTIF', "Repeating Motif", "Distribution", inputs={'Warp': SCALAR}, outputs={'Height': 'HEIGHT'},
           params=dict(Profile=PROFILES, Columns=param(6, 1, 512), Rows=param(6, 1, 512),
                       Width=param(.085, .005, .25), Stagger=param(0., 0., 1.), Bend=param(0., -1., 1.),
                       Twist=param(0., -1., 1.), Direction=('HORIZONTAL', 'VERTICAL', 'RISING', 'FALLING')),
           description="Repeat a relief profile with a warped grid. Warp displaces the repeat in cell units")
def motif(ctx, inputs, params):
    data = np.empty((ctx.height, ctx.width, 1), np.float32)
    u = (np.arange(ctx.width, dtype=np.float32)+.5)/ctx.width
    for rows in stripes(ctx, 4, 192):
        v = (np.arange(rows.start, rows.stop, dtype=np.float32)[:, None]+.5)/ctx.height
        x, y = u, v
        match params['Direction']:
            case 'VERTICAL':
                x, y = y, x
            case 'RISING':
                y = v-u
            case 'FALLING':
                y = v+u
        cols, nrows = params['Columns'], params['Rows']
        warp = inputs['Warp'][rows, :, 0]
        x, y = x*cols+warp, y*nrows+warp*.74
        x += params['Bend']*np.sin(np.pi*2*y)
        y += params['Twist']*np.cos(np.pi*2*x)
        # Alternating rows remain periodic for odd counts too.
        shift = .5-.5*np.cos((np.floor(y) % nrows)*(np.pi*2*(nrows//2)/nrows))
        x += shift*params['Stagger']
        data[rows, :, 0] = profile(params['Profile'], x % cols, y % nrows, params['Width'])
    return {'Height': data}
