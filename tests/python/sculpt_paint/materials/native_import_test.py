# SPDX-License-Identifier: GPL-2.0-or-later
"""Run against the immutable backend_corpus.py fixture with -- DIR."""
from pathlib import Path
import sys
import tempfile

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / 'tools/painting'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import native_import
from backend_corpus import snapshot


def inspect(mat):
    return [(e.uid, e.parent_uid, e.kind, e.name, e.role, e.opacity, e.hidden, e.locked, e.blend,
             e.value[:], e.image.packed_file.data if e.image else None)
            for e in mat.native_paint.entries]


def check(mat):
    assert not list(native_import.issues(mat)), list(native_import.issues(mat))
    before = snapshot(mat)
    try:
        mat.native_paint.initialize(resolution=mat.paint_stack.resolution)
    except RuntimeError as error:
        assert "separate material" in str(error)
    else:
        raise AssertionError("Native setup accepted a material with a legacy stack")
    assert snapshot(mat) == before
    result = native_import.convert_copy(mat)
    assert snapshot(mat) == before
    assert mat.native_paint.version == 0
    assert result.native_paint.is_valid and not result.paint_stack.layers
    obj = bpy.context.object
    original = obj.active_material
    obj.active_material = result
    assert not bpy.ops.material.paint_stack_setup.poll()
    obj.active_material = original
    layers = [entry for entry in result.native_paint.entries if entry.kind == 'LAYER']
    assert [entry.uid for entry in layers] == [layer.uid for layer in mat.paint_stack.layers]
    for layer, entry in zip(mat.paint_stack.layers, layers):
        assert entry.hidden != layer.visible
        target = result.native_paint.entries[native_import.key(layer.uid, 'target/color')]
        assert target.image != layer.coverage
        assert target.image.packed_file.data == layer.coverage.packed_file.data
    other = native_import.convert_copy(mat)
    assert inspect(other) == inspect(result)
    assert list(native_import.issues(result)) == ["Already converted"]
    return result


def test(folder):
    for name in ('edited', 'broken', 'dependencies'):
        bpy.ops.wm.open_mainfile(filepath=str(folder / (name + '.blend')), load_ui=False)
        mat = bpy.context.object.active_material
        counts = len(bpy.data.materials), len(bpy.data.images)
        assert tuple(native_import.issues(mat)), name
        try:
            native_import.convert_copy(mat)
        except ValueError:
            pass
        else:
            raise AssertionError(name)
        assert counts == (len(bpy.data.materials), len(bpy.data.images))
    bpy.ops.wm.read_factory_settings()
    mat = bpy.context.object.active_material
    mat.paint_stack.resolution = 32
    assert bpy.ops.material.paint_stack_setup() == {'FINISHED'}
    check(mat)
    mat.paint_stack.version = 100
    assert list(native_import.issues(mat)) == ["Unknown paint version"]
    bpy.ops.wm.open_mainfile(filepath=str(folder / 'mixed.blend'), load_ui=False)
    mat = bpy.context.object.active_material
    result = check(mat)
    assert snapshot(result)['links'] == snapshot(mat)['links']
    from bl_operators import material_layers
    from backend_corpus import maps
    from native_eval import compare
    stack = mat.paint_stack
    material_layers.folder(stack, [layer.uid for layer in stack.layers], "Surface", "")
    group = stack.groups["Surface"]
    group.opacity = .35
    for isolated in (False, True):
        group.isolate = isolated
        expected_maps = dict(maps(mat))
        grouped = check(mat)
        assert grouped.native_paint.entries[group.uid].opacity == group.opacity
        bpy.context.object.active_material = grouped
        for role, expected_map in expected_maps.items():
            compare(role, expected_map)
        bpy.context.object.active_material = mat
    group.parent_uid = group.uid
    assert any("cyclic" in error for error in native_import.issues(mat))
    group.parent_uid = ""
    name, expected = result.name, inspect(result)
    with tempfile.TemporaryDirectory() as tmp:
        path = str(Path(tmp) / 'converted.blend')
        assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
        bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
        assert inspect(bpy.data.materials[name]) == expected
    print("PASS isolated V1/V2 conversion, repeatability, artist links, rejection and reopen")


if __name__ == '__main__':
    test(Path(sys.argv[-1]).resolve())
