# SPDX-License-Identifier: GPL-2.0-or-later
"""Faults that only showed when a command was started from its button, not when it was called."""
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).parent))
from native_tiles import strip

# Dialogs that keep the artist's last choice. Everything else describes its whole command on the button.
DIALOGS = {"native_export", "native_pack_map", "native_tiles"}


def options():
    """A button must not inherit switches such as Disconnect from the command before it."""
    for name in dir(bpy.ops.paint):
        if name.startswith("native_") and name not in DIALOGS:
            rna = getattr(bpy.ops.paint, name).get_rna_type()
            kept = [p.identifier for p in rna.properties if p.identifier != 'rna_type' and not p.is_skip_save]
            assert not kept, (name, kept)
    print("PASS buttons forget the last options", flush=True)


def modes():
    """Painting starts from any mode."""
    for mode in ('SCULPT', 'EDIT', 'VERTEX_PAINT', 'WEIGHT_PAINT'):
        obj = strip(((0, 0),))
        bpy.ops.object.mode_set(mode=mode)
        assert bpy.ops.material.native_start(resolution=64) == {'FINISHED'}, mode
        assert obj.mode == 'TEXTURE_PAINT' and obj.active_material.native_paint.version, mode
        bpy.ops.object.mode_set(mode=mode)
        assert bpy.ops.paint.texture_paint_toggle() == {'FINISHED'} and obj.mode == 'TEXTURE_PAINT', mode
    obj = strip(((0, 0),))
    obj.data.uv_layers.remove(obj.data.uv_layers[0])
    bpy.ops.object.mode_set(mode='EDIT')
    assert bpy.ops.material.paint_unwrap() == {'FINISHED'} and obj.data.uv_layers.active
    print("PASS start from any mode", flush=True)


def patterns():
    """A chosen pattern is on the brush at once, and can be cleared."""
    strip(((0, 0),))
    bpy.ops.material.native_start(resolution=64)
    settings = bpy.context.tool_settings.image_paint
    assert bpy.ops.paint.pattern_choose(selection='HEX') == {'FINISHED'}
    assert settings.brush.surface_pattern.kind == 'HEX' and settings.brush.mask_texture
    assert bpy.ops.paint.surface_pattern(action='CLEAR') == {'FINISHED'}
    assert settings.brush.surface_pattern.kind == 'NONE' and not settings.brush.mask_texture
    print("PASS patterns go on the brush", flush=True)


if __name__ == "__main__":
    names = sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else []
    for check in (options, modes, patterns):
        if not names or check.__name__ in names:
            check()
