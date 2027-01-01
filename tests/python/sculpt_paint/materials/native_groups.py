# SPDX-License-Identifier: GPL-2.0-or-later
"""Native grouping, blend and clipping checks independent of a shader tree."""
from pathlib import Path
import sys

import bpy
import numpy as np

def blend_value(mode, values, alpha, value):
    """Blend against straight color only where a lower layer contributes."""
    import numpy as np
    base = np.divide(values, alpha, out=np.zeros_like(values), where=alpha > 0)
    if mode == 'MULTIPLY':
        result = base * value
    elif mode == 'SCREEN':
        result = 1 - (1 - base) * (1 - value)
    elif mode == 'OVERLAY':
        result = np.where(base < .5, 2 * base * value, 1 - 2 * (1 - base) * (1 - value))
    elif mode == 'ADD':
        result = base + value
    elif mode == 'SUBTRACT':
        result = base - value
    else:
        raise ValueError("Unsupported channel blend mode")
    return value * (1 - alpha) + result * alpha


sys.path.insert(0, str(Path(__file__).parent))
from native_eval import compare

mat = bpy.context.object.active_material
mat.node_tree.nodes.clear()
stack = mat.native_paint
stack.initialize(resolution=32)


def fill(name, color, parent=""):
    layer = stack.add('LAYER', name=name, parent_uid=parent)
    layer.fill = True
    channel = stack.add('CHANNEL', role='color', parent_uid=layer.uid)
    channel.value = (*color, 1)
    return layer, channel


base = np.array((.3, .5, .7))
top = np.array((.8, .2, .4))
bottom, _ = fill('Base', base)
bottom.opacity = .6
group = stack.add('GROUP')
group.opacity = .5
layer, channel = fill('Top', top, group.uid)
layer.clip = True
for mode in ('MIX', 'MULTIPLY', 'SCREEN', 'OVERLAY', 'ADD', 'SUBTRACT'):
    channel.blend = mode
    rgb = top if mode == 'MIX' else blend_value(mode, base * .6, np.array([.6]), top)
    compare('color', np.r_[base * .6 * .7 + rgb * .3, .72])
group.hidden = True
compare('color', np.r_[base * .6, .6])
isolated = stack.add('GROUP', role='isolated')
isolated.opacity = .5
fill('Red', (1, 0, 0), isolated.uid)
fill('Blue', (0, 0, 1), isolated.uid)
compare('color', np.r_[base * .3 + (0, 0, .5), .8])
image = bpy.data.images.new("Coverage", 32, 32, alpha=True)
image.generated_color = (1, 1, 1, 1)
mask = stack.add('MASK', image=image, parent_uid=isolated.uid)
mask.invert = True
compare('color', np.r_[base * .6, .6])
mask.hidden = True
compare('color', np.r_[base * .3 + (0, 0, .5), .8])
print("PASS native group boundaries, masks, clipping and six blends")
