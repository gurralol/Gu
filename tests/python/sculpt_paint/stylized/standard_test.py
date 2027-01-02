# SPDX-License-Identifier: GPL-2.0-or-later
"""The brushes of Blender that use the painting system of Gu: smooth, and each keeps its purpose."""
from pathlib import Path
import sys

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from assets_test import activate
from strokes import setup, paint, pixels, samples


def channel(image):
    return pixels(image).reshape(image.size[1], image.size[0], 4)[..., 0]


def stroke(name, path='line', pressure=1.0, diameter=100, count=65, projected=False):
    """How much of the color each pixel got."""
    ctx, image, transform = setup(512, True, projected, diameter)
    activate(ctx, name)
    events = samples(transform, path, diameter, count)
    for event in events:
        event['pressure'] = pressure
        if path == 'line' and count < 65:
            # Hold still.
            event['mouse'] = event['mouse_event'] = transform(.5, .5)
    paint(ctx, events)
    return (1 - channel(image)) / .92


def smooth():
    for name in ('Paint Soft', 'Paint Soft Pressure', 'Airbrush'):
        cover = stroke(name, pressure=.7)
        middle = cover[:, 200:312]
        rows = np.arange(512)[:, None]
        center = (middle*rows).sum(0)/middle.sum(0)
        assert np.ptp(middle.max(0)) < .01, (name, np.ptp(middle.max(0)))
        assert np.ptp(center) < .1, (name, np.ptp(center))
        profile = middle[:, 50]
        assert np.count_nonzero((profile > .05*profile.max()) & (profile < .95*profile.max())) > 20, name


def purpose():
    for name in ('Paint Soft', 'Paint Soft Pressure'):
        light, strong = stroke(name, pressure=.3).max(), stroke(name, pressure=1).max()
        assert light < .4 and strong > .9, (name, light, strong)
    for name in ('Paint Hard', 'Paint Hard Pressure'):
        assert stroke(name, pressure=.6).max() > .99, name
    # Scripted strokes carry their own size, so only look at the setting.
    for name, wider in (('Paint Hard', False), ('Paint Hard Pressure', True), ('Paint Soft', False),
                        ('Paint Soft Pressure', True), ('Erase Hard', False), ('Erase Hard Pressure', True)):
        ctx, _, _ = setup(64, False, False)
        assert activate(ctx, name).use_pressure_size == wider, name
    for projected in (False, True):
        held = [stroke('Airbrush', count=count, pressure=.7, projected=projected).max() for count in (5, 15, 40)]
        assert held[0] < .4 < held[1] < .9 < held[2], (projected, held)


def erase():
    for name in ('Erase Hard', 'Erase Hard Pressure'):
        ctx, image, transform = setup(512, True, False, 100)
        activate(ctx, name)
        paint(ctx, samples(transform, 'line', 100))
        alpha = pixels(image).reshape(512, 512, 4)[..., 3]
        assert alpha.min() < .01 and alpha.max() == 1, name


def blur():
    """A wider reach softens more, on a model too. A small one works as before."""
    for projected in (False, True):
        soft = []
        for reach in (2, None):
            ctx, image, transform = setup(1024, True, projected, 60)
            paint(ctx, samples(transform, 'line', 60))
            brush = activate(ctx, 'Blur')
            if reach:
                brush.blur_kernel_radius = reach
            bpy.context.tool_settings.image_paint.unified_paint_settings.size = 160
            paint(ctx, samples(transform, 'line', 160))
            values = channel(image)
            soft.append(np.count_nonzero((values > .2) & (values < .85)))
        assert soft[1] > 1.5*soft[0], (projected, soft)


def tools():
    ctx, image, transform = setup(128, False, False, 1)
    activate(ctx, 'Paint Pixel Art')
    paint(ctx, samples(transform, 'curve', 1))
    values = channel(image)
    assert 20 < np.count_nonzero(values < 1) < 400 and len(np.unique(values)) == 2
    activate(ctx, 'Erase Pixel Art')
    paint(ctx, samples(transform, 'curve', 1))
    assert len(np.unique(pixels(image).reshape(-1, 4)[:, 3])) == 2

    ctx, image, transform = setup(256, False, True, 60)
    settings = bpy.context.tool_settings.image_paint
    for name, kind in (('Clone', 'CLONE'), ('Mask', 'MASK'), ('Fill', 'FILL'), ('Smear', 'SMEAR')):
        brush = activate(ctx, name)
        assert brush.image_brush_type == kind and not brush.texture_paint_settings.use_deposition, name
    stencil = bpy.data.images.new("Stencil", 256, 256)
    settings.stencil_image = stencil
    settings.use_stencil_layer = True
    activate(ctx, 'Mask')
    before = pixels(stencil)
    paint(ctx, samples(transform, 'line', 60))
    assert np.count_nonzero(before != pixels(stencil)) > 100


def start():
    bpy.ops.wm.read_factory_settings()
    bpy.ops.object.mode_set(mode='TEXTURE_PAINT')
    paint_settings = bpy.context.tool_settings.image_paint
    assert paint_settings.brush.name == 'Paint Hard' and paint_settings.brush.texture_paint_settings.use_deposition


if __name__ == '__main__':
    start()
    smooth()
    purpose()
    erase()
    blur()
    tools()
