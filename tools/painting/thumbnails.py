# SPDX-License-Identifier: GPL-2.0-or-later
"""Paint the thumbnail of every brush with the brush itself, under a drawing of its tool.

blender -b --factory-startup --python-exit-code 1 -P tools/painting/thumbnails.py -- LIBRARY.blend [BRUSH ...]

Run brushes.py before this to get the library, and again after it to store the pictures in the brushes.
"""
import math
from pathlib import Path
import sys

import bpy
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / 'tests/python/sculpt_paint/stylized')]
from brushes import EARLIER, GROUP, THUMBNAILS, earlier_name
from strokes import pixels, setup

SIZE = 768
axis = (np.arange(SIZE)+.5)/SIZE*2-1
X, Y = np.meshgrid(axis, axis)


def linear(code):
    return np.array([(int(code[i:i+2], 16)/255)**2.2 for i in (1, 3, 5)])


SHEET, TEAL, TEAL_LIGHT = linear('#C6C8CB'), linear('#0B6672'), linear('#5FB6BC')
INK, PENCIL, DARK, HIGHLIGHT = linear('#26314A'), linear('#39445C'), linear('#3C4A66'), linear('#F1D6BE')
HEATHER, HEATHER_LIGHT, CORAL = linear('#87709F'), linear('#C3B2D2'), linear('#DB9F98')
INDIGO, DENIM = linear('#4C4D86'), linear('#48678F')

# Points from -1 to 1 with Y down, where the tool touches the sheet near the start.
SWEEP = [(-.74, .30), (-.60, .60), (-.28, .66), (.06, .50), (.40, .46), (.78, .66)]
SCRIPT = [(-.66, .22), (-.64, .52), (-.36, .66), (-.10, .44), (.14, .44), (.24, .68), (.48, .66), (.78, .40)]
WAVE = [(-.78, .50), (-.44, .66), (-.12, .40), (.18, .66), (.46, .40), (.80, .58)]
SCRIBBLE = [(-.72, .30), (-.70, .62), (-.50, .64), (-.36, .34), (-.18, .66), (.02, .38), (.20, .66), (.40, .42),
            (.56, .64), (.80, .50)]
EDGE = [(-.84, .375), (-.4, .38), (.1, .50), (.55, .44), (.86, .37)]
# Back and forth over the border between two colors, which is a little right of the middle.
ACROSS = [(-.50, .30), (.55, .36), (-.42, .50), (.60, .57), (-.38, .70), (.55, .76)]


def soft(t):
    """Press down, hold, and lift."""
    return max(.04, min(1, 1.25*math.sin(math.pi*min(1, .04+.93*t))**.6))


def swell(t):
    return .12 + .88*abs(math.sin(t*math.pi*2.6+.35))**1.2


def even(_t):
    return 1


# Diameter in parts of the picture, then the path and pressure of each stroke.
STROKES = {
    'Ink': (.085, [(SCRIPT, swell)]),
    'Chisel': (.17, [(WAVE, even)]),
    'Pencil': (.040, [(SCRIBBLE, soft)]),
    'Edge Highlight': (.15, [(EDGE, even)]),
    'Spatter': (.34, [(SWEEP, lambda t: .45+.55*soft(t))]),
    'Hatching': (.24, [(SWEEP, soft), ([(.04, .40), (.40, .56), (.84, .60)], soft)]),
    'Sponge': (.27, [(SWEEP, even)]),
    'Soft Blender': (.26, [(ACROSS, even)]*2),
    'Bristle Blender': (.24, [(ACROSS, even)]),
    'Wet Paint': (.24, [([(-.62, .36), (-.30, .66), (.10, .40), (.42, .66), (.78, .46)], soft)]),
    'Soft Eraser': (.27, [(SWEEP, soft)]),
    'Dry Eraser': (.25, [(SWEEP, soft)]),
    'Watercolor': (.23, [(SWEEP, even)]),
    'Soft Glaze': (.26, [(SWEEP, even)]*2),
    'Paint Soft': (.27, [(SWEEP, soft)]),
    'Paint Soft Pressure': (.34, [(SCRIPT, swell)]),
    'Airbrush': (.34, [(SWEEP, lambda _t: .8)]*2),
    'Paint Hard': (.22, [(SWEEP, even)]),
    'Paint Hard Pressure': (.20, [(SCRIPT, swell)]),
    'Smear': (.20, [(ACROSS, even)]),
    'Blur': (.30, [([(.06, .10), (.05, .5), (.07, .95)], even)]*12),
    'Erase Hard': (.20, [(SWEEP, even)]),
    'Erase Hard Pressure': (.22, [(WAVE, swell)]),
}


def curve(points, count=3000):
    """A smooth line through the points."""
    p = np.array(points, float)
    p = np.vstack([2*p[0]-p[1], p, 2*p[-1]-p[-2]])
    t = np.linspace(0, len(points)-1, count)
    i = np.minimum(t.astype(int), len(points)-2)
    a, b, c, d = (p[i+k] for k in range(4))
    t = (t-i)[:, None]
    return .5*(2*b + (c-a)*t + (2*a-5*b+4*c-d)*t*t + (3*b-a-3*c+d)*t**3)


def dabs(brush, transform, points, pressure, diameter):
    """Events at the distance that a stroke by hand places them."""
    line = curve(points)
    line = [transform((x+1)/2, (1-y)/2) for x, y in line]
    # The view shows the picture smaller than it is, while the size is in pixels of the picture.
    zoom = math.dist(transform(0, 0), transform(1, 0))/SIZE
    events, travel = [], math.inf
    for i, point in enumerate(line):
        if i:
            travel += math.dist(point, line[i-1])
        press = pressure(i/(len(line)-1))
        radius = diameter/2*(press if brush.use_pressure_size else 1)
        if travel < max(1, radius*brush.spacing/50)*zoom:
            continue
        travel = 0
        events.append(dict(name="", mouse=point, mouse_event=point, is_start=not events, location=(0, 0, 0),
                           pressure=press, size=max(.5, radius), time=i/len(line)*1.5, x_tilt=0, y_tilt=0))
    if brush.mask_texture_slot.use_rake:
        # The first dab does not know the direction yet. By hand, the stroke waits for it.
        events[0].update(pressure=0, size=.5)
    return events


def painted(library, name, tool, canvas, color):
    """The canvas after the strokes, with the first row at the top."""
    context, image, transform = setup(SIZE, True, False)
    with bpy.data.libraries.load(str(library)) as (_, target):
        target.brushes = [name]
    image.pixels.foreach_set(canvas[::-1].astype(np.float32).ravel())
    image.update()
    with bpy.context.temp_override(**context):
        assert bpy.ops.brush.asset_activate(
            asset_library_type='LOCAL', relative_asset_identifier='Brush/' + name) == {'FINISHED'}
        paint = bpy.context.tool_settings.image_paint
        brush, unified = paint.brush, paint.unified_paint_settings
        brush.use_unified_color = brush.use_unified_size = True
        unified.color = color
        size, strokes = STROKES.get(tool, (.37, [(SWEEP, soft)]))
        # The tips fill a different part of the brush circle.
        unified.size = round(size*SIZE/2*1.15)
        for seed, (points, pressure) in enumerate(strokes):
            events = dabs(brush, transform, points, pressure, unified.size)
            assert bpy.ops.paint.image_paint(stroke=events, stroke_seed=seed+7) == {'FINISHED'}
    return pixels(image).reshape(SIZE, SIZE, 4)[::-1].astype(float)


def step(lo, hi, value):
    t = np.clip((value-lo)/(hi-lo), 0, 1)
    return t*t*(3-2*t)


def noise(x, y, seed, octaves=3):
    total = 0
    for k in range(octaves):
        grid = np.random.default_rng(seed+k).random((256, 256))
        u, v = x*2**k+17*k, y*2**k
        i, j = np.floor(u).astype(int), np.floor(v).astype(int)
        a, b = (t*t*(3-2*t) for t in (u-i, v-j))
        at = [[grid[(j+q) & 255, (i+p) & 255] for p in (0, 1)] for q in (0, 1)]
        total = total + .5**k*((at[0][0]*(1-a)+at[0][1]*a)*(1-b) + (at[1][0]*(1-a)+at[1][1]*a)*b)
    return total/(2-.5**(octaves-1))


def blur(values, radius):
    for direction in (0, 1)*3:
        pad = [(radius+1, radius) if k == direction else (0, 0) for k in (0, 1)]
        total = np.cumsum(np.pad(values, pad, 'edge'), direction)
        n = values.shape[direction]
        values = (np.take(total, np.arange(n)+2*radius+1, direction) -
                  np.take(total, np.arange(n), direction))/(2*radius+1)
    return values


def mix(a, b, factor):
    return a + (b-a)*factor[..., None]


def light(color, height, gloss):
    """Light the sheet and the relief of the paint from the upper left."""
    gy, gx = np.gradient(height, 2/SIZE)
    normal = np.stack([-gx, -gy, np.ones_like(gx)], -1)
    normal /= np.linalg.norm(normal, axis=-1, keepdims=True)
    key = np.array([-.5, -.6, .66])
    key /= np.linalg.norm(key)
    half = key + [0, 0, 1]
    half /= np.linalg.norm(half)
    diffuse = np.clip((normal@key+.18)/1.18, 0, 1)
    shine = (.015+.13*gloss)*np.clip(normal@half, 0, 1)**46*1.35
    return color*(.36*(1-.35*normal[..., 1]) + 1.05*diffuse)[..., None] + shine[..., None]


def tone(color):
    color = np.clip(color, 0, None)
    return np.clip(color*(1+.10*color)/(1+.32*color)*1.06, 0, 1)**(1/2.2)


def symbol(name):
    """What a tool does, for those that one stroke can not show."""
    base = SHEET*((1.06-.05*(X+Y))*(.975+.05*noise(X*34, Y*34, 91)))[..., None]
    flat = np.zeros_like(X)
    if name == 'Fill':
        pool = np.hypot((X-.02)/.86, (Y-.58)/.30) + .10*(noise(X*3, Y*3, 92)-.5)
        return light(mix(base, TEAL, step(1, .985, pool)), .03*step(1, .9, pool), .8*step(1, .985, pool))
    if name == 'Clone':
        def leaf(x, y):
            x, y = (X-x)/.30, (Y-y)/.30
            u, v = x*math.cos(.6)+y*math.sin(.6), abs(y*math.cos(.6)-x*math.sin(.6))
            width = .46*(1-np.clip(abs(u), 0, 1)**2)
            return step(.03, -.03, v-width)*step(.02, .06, v)*step(.02, .05, abs(np.mod(u*3.2-v*1.6, 1)-.5))
        copies = leaf(-.48, .56) + leaf(.42, .56)
        ring = step(.018, .006, abs(np.hypot(X+.48, Y-.56)-.36))*(np.sin(np.arctan2(Y-.56, X+.48)*14) > 0)
        return light(mix(mix(base, TEAL, copies), DARK, ring*.8), .006*copies, flat)
    if name == 'Mask':
        # The tape kept a strip clean.
        strip = abs((Y-.46)*math.cos(.47)+(X+.78)*math.sin(.47))
        paint = step(.12, .16, Y+.03*np.sin(X*6)+.04*(noise(X*6, 0*X, 85)-.5)-.04)
        cover = paint*step(.105, .112, strip)
        return light(mix(base, TEAL*(.9+.25*noise(X*2.5, Y*12, 87))[..., None], cover), .012*cover, .1*paint)
    size = 32
    cells = np.zeros((size, size))
    erase = name == 'Erase Pixel Art'
    if erase:
        cells[19:] = cells[18, 3:14] = cells[18, 20:27] = 1
    for x, y in curve(SWEEP):
        row, column = min(size-1, int((y+1+.16*erase)/2*size)), int((x+1)/2*size)
        cells[row-erase, column] = cells[row-erase+1 if row-erase+1 < size else row, column] = not erase
    cells = cells.repeat(SIZE//size, 0).repeat(SIZE//size, 1)
    return light(mix(base, DENIM if erase else TEAL, cells), flat, flat)


def sheet(library, name, tool):
    """The gray sheet with the strokes of the brush in the colors of its group."""
    if GROUP[tool] in {'Tools', 'Pixel Art'}:
        return symbol(name)
    base = SHEET*((1.06-.05*(X+Y))*(.975+.05*noise(X*34, Y*34, 91)))[..., None]
    white = np.ones((SIZE, SIZE, 4))
    wet = height = np.zeros_like(X)
    grain = noise(X*5, Y*5, 33)
    if GROUP[tool] == 'Blend':
        # Two colors side by side, which the brush works into each other.
        canvas = white.copy()
        border = .06 + .02*np.sin(Y*9)
        canvas[..., :3] = np.where((X < border)[..., None], CORAL, INDIGO)
        top = .17 + .025*np.sin(X*4) + .03*(noise(X*7, 0*X, 85)-.5)
        patch = step(-.008, .008, Y-top)
        result = painted(library, name, tool, canvas, HIGHLIGHT)[..., :3]
        moved = np.abs(result-canvas[..., :3]).max(-1)
        return light(mix(base, np.clip(result, 0, 1), patch), .012*patch+.006*patch*step(0, .2, moved), .3*patch)
    if GROUP[tool] == 'Erase':
        canvas = white.copy()
        canvas[..., 3] = patch = step(-.01, .01, Y-.15-.05*np.sin(X*3)-.1*(noise(X*5, 0*X, 85)-.5))
        canvas[..., :3] *= patch[..., None]
        left = np.clip(painted(library, name, tool, canvas, (0, 0, 0))[..., 3], 0, 1)
        color = DENIM*(.9+.25*noise(X*2.5, Y*16, 87))[..., None]
        return light(mix(base, color, left), .010*left, .1*left)
    cover = np.clip(1-painted(library, name, tool, white, (0, 0, 0))[..., 0], 0, 1)
    if tool == 'Watercolor':
        return light(base*np.maximum(TEAL, .012)**(cover*.85)[..., None], height, wet)
    if tool == 'Soft Glaze':
        return light(base*np.maximum(TEAL, .012)**(cover*1.05)[..., None], height, wet)
    if GROUP[tool] == 'Line':
        color = {'Pencil': PENCIL, 'Edge Highlight': HIGHLIGHT}.get(tool, INK)
        if tool == 'Edge Highlight':
            line = curve(EDGE)
            block = step(-.006, .006, Y-np.interp(X, line[:, 0], line[:, 1]))
            base = mix(base, DARK*((1-.25*(Y-.4))*(.9+.2*noise(X*9, Y*9, 33)))[..., None], block)
            height = .02*block
        return light(mix(base, color, cover), height+.004*cover, .25*cover*(tool == 'Ink'))
    if GROUP[tool] == 'Texture':
        color = HEATHER_LIGHT if tool == 'Chalk' else HEATHER
        color = mix(HEATHER[None, None], color, step(.35, .65, grain))
        return light(mix(base, color, cover), .008*cover, wet)
    if tool in {'Paint Soft', 'Paint Soft Pressure', 'Airbrush'}:
        # These are smooth, so no lighter patches and no relief.
        return light(mix(base, TEAL, cover), height, wet)
    streaks = blur(cover, 2)
    color = mix(TEAL[None, None], TEAL_LIGHT, .30*step(.45, .75, grain)*(tool not in {'Gouache', 'Paint Hard', 'Paint Hard Pressure'}))
    gloss = {'Gouache': .1, 'Dry Brush': .1, 'Filbert': .3}.get(tool, .8)
    return light(mix(base, color, cover), .030*streaks, gloss*cover)


def picture(library, name, tool):
    color = sheet(library, name, tool)
    image = bpy.data.images.load(str(HERE / 'tools' / (tool + '.png')))
    image.alpha_mode = 'CHANNEL_PACKED'
    image.colorspace_settings.name = 'Non-Color'
    n = image.size[0]
    drawn = np.empty(n*n*4, dtype=np.float32)
    image.pixels.foreach_get(drawn)
    drawn = drawn.reshape(n, n, 4)[::-1].astype(float)
    at = (axis+1)/2*n-.5
    low = np.clip(at.astype(int), 0, n-2)
    part = np.clip(at-low, 0, 1)
    rows = drawn[low]*(1-part)[:, None, None] + drawn[low+1]*part[:, None, None]
    drawn = rows[:, low]*(1-part)[:, None] + rows[:, low+1]*part[:, None]
    alpha = drawn[..., 3]
    for dx, dy, radius, strength in ((17, 26, 9, .34), (36, 49, 28, .30)):
        shadow = np.pad(alpha, ((dy, 0), (dx, 0)))[:SIZE, :SIZE]
        color = color*(1-strength*blur(shadow, radius))[..., None]
    color = mix(tone(color), drawn[..., :3], alpha)
    corner = np.hypot(*(np.maximum(np.abs(v)-.86, 0) for v in (X, Y)))
    card = step(.14, .125, corner)
    result = np.dstack([color*card[..., None], card])
    result = result.reshape(256, SIZE//256, 256, SIZE//256, 4).mean((1, 3))
    result[..., :3] /= np.maximum(result[..., 3:], 1e-4)
    return result


def main(library, *names):
    THUMBNAILS.mkdir(exist_ok=True)
    tools = {name: name for name in GROUP}
    tools.update((earlier_name(name), now) for name, now in EARLIER.items())
    for name in names or tools:
        values = picture(library, name, tools[name])
        image = bpy.data.images.new("Thumbnail", 256, 256, alpha=True)
        image.alpha_mode = 'CHANNEL_PACKED'
        image.pixels.foreach_set(np.clip(values[::-1], 0, 1).astype(np.float32).ravel())
        image.filepath_raw = str(THUMBNAILS / (name + ".png"))
        image.file_format = 'PNG'
        image.save()
        print("Painted", name, flush=True)


if __name__ == '__main__':
    args = sys.argv[sys.argv.index('--')+1:]
    main(Path(args[0]).resolve(), *args[1:])
