# SPDX-License-Identifier: GPL-2.0-or-later
"""Node-free Image Editor selection, pinning and layer protection."""
from pathlib import Path
import sys

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from strokes import paint, pixels, samples, setup

ctx, original, transform = setup(128, False, False)
bpy.ops.mesh.primitive_cube_add()
obj = bpy.context.object
mat = bpy.data.materials.new("Paint")
mat.node_tree.nodes.clear()
obj.data.materials.append(mat)
stack = mat.native_paint
stack.initialize(resolution=128)
layer = stack.add('LAYER')
channel = stack.add('CHANNEL', role='color', parent_uid=layer.uid)
target = stack.add('TARGET', image=original, parent_uid=channel.uid)
mask = bpy.data.images.new("Mask", 128, 128, alpha=True)
mask.generated_color = (1, 1, 1, 1)
entry = stack.add('MASK', image=mask, parent_uid=layer.uid)
space = ctx['area'].spaces.active
space.use_image_pin = True
stack.select(entry.uid)
assert space.image == original
space.use_image_pin = False
# The background texture paint screen can be inactive. Use an editor in the current window.
area = next(a for a in bpy.context.screen.areas if a.type == 'VIEW_3D')
area.type = 'IMAGE_EDITOR'
active = area.spaces.active
active.use_image_pin = False
stack.select(entry.uid)
assert active.image == mask
active.use_image_pin = True
stack.select(target.uid)
assert active.image == mask
active.use_image_pin = False
stack.select(target.uid)
assert active.image == original
area.type = 'VIEW_3D'
ctx['active_object'] = obj
ctx['object'] = obj
before = pixels(original)
protected = pixels(mask)
events = samples(transform, 'line')
layer.locked = True
with bpy.context.temp_override(**ctx):
    assert not bpy.ops.paint.image_paint.poll()
layer.locked = False
bpy.ops.ed.undo_push(message="Native target")
paint(ctx, events)
assert np.any(before != pixels(original))
np.testing.assert_array_equal(protected, pixels(mask))
assert not mat.node_tree.nodes
print("PASS native Image Editor pin, selection, lock and stroke")
