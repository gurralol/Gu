# SPDX-License-Identifier: GPL-2.0-or-later
"""Paint in a fresh background session before a script requests any undo history."""
from pathlib import Path
import sys
import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'stylized'))
from strokes import setup, paint, pixels, samples


def check(projected):
    ctx, image, transform = setup(256, False, projected, initialize_undo=False)
    initial = pixels(image)
    paint(ctx, samples(transform, 'line'))
    mid = pixels(image)
    assert np.any(mid != initial)
    paint(ctx, samples(transform, 'cross'))
    assert np.any(pixels(image) != mid)
    assert not bpy.ops.ed.undo.poll()
    bpy.ops.ed.undo_push(message='Before explicit undo')
    before = pixels(image)
    paint(ctx, samples(transform, 'curve'))
    assert np.any(pixels(image) != before)
    # Exit the temporary editor before the window manager reloads its UI state.
    assert bpy.ops.ed.undo() == {'FINISHED'}
    np.testing.assert_array_equal(pixels(bpy.data.images['Canvas']), before)


if __name__ == '__main__':
    check(False)
    check(True)
    print("PASS background replay with temporary and explicit image undo")
