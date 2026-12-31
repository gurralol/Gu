# SPDX-License-Identifier: GPL-2.0-or-later
"""Corrupt references must be reported on load and before any export writes."""
import tempfile
from pathlib import Path
import bpy
from bl_operators import material_stack_v2 as v2, paint_export


def broken_file():
    stack = bpy.context.object.active_material.paint_stack
    stack.resolution = 64
    bpy.ops.material.paint_stack_setup(editable=True)
    source = stack.active.uid
    bpy.ops.material.paint_layer_add()
    layer = stack.active
    effect = v2.add_effect(layer, 'Dirt', anchor_uid=source)
    assert not list(v2.issues(stack))
    layer.color_settings['pattern_source'] = 2
    layer.roughness_settings['pattern_source'] = 1
    layer.coverage = None
    effect.version = 42
    effect.anchor_uid = layer.uid
    with tempfile.TemporaryDirectory() as output:
        path = str(Path(output) / "broken.blend")
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
        mat = bpy.context.object.active_material
        messages = v2.load_issues[mat.session_uid]
        for marker in ('cyclic', 'coverage', 'unsupported version', 'layer below'):
            assert any(marker in m for m in messages), messages
        try:
            paint_export.export_maps(mat, output)
        except ValueError as ex:
            assert 'coverage' in str(ex)
        else:
            raise AssertionError("Invalid output accepted")
        assert mat.paint_stack.active.effects[0].version == 42
        assert list(Path(output).iterdir()) == [Path(path)]
        print("PASS invalid file preserved and export blocked")


if __name__ == "__main__":
    broken_file()
