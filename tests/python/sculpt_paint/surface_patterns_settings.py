# SPDX-License-Identifier: GPL-2.0-or-later
"""Versioned pattern ownership, undo and image portability."""
import bpy
import tempfile
from pathlib import Path


def check(folder):
    obj = bpy.context.object
    mesh = obj.data
    pat = bpy.context.scene.surface_pattern
    assert pat.kind == 'NONE' and not mesh.surface_patterns
    pat.kind = 'IMAGE'
    pat.seed = 33
    pat.image = image = bpy.data.images.new("Source", 32, 32)
    image.filepath_raw = str(folder / "source.png")
    image.file_format = 'PNG'
    image.save()
    image.pack()
    item = mesh.surface_patterns.add()
    item.assign(pat)
    mat = bpy.data.materials.new("Pattern material")
    mesh.materials.append(mat)
    layer = mat.paint_stack.layers.add()
    layer.pattern.assign(pat)
    brush = bpy.data.brushes.new("Independent", mode='SCULPT')
    brush.use_fake_user = True
    brush.surface_pattern.assign(pat)
    copy = mesh.copy()
    copy.surface_patterns[0].size = .4
    assert item.size != copy.surface_patterns[0].size
    pat.seed = 9
    assert item.seed == layer.pattern.seed == brush.surface_pattern.seed == 33
    bpy.ops.ed.undo_push(message="Original")
    item.seed = 44
    bpy.ops.ed.undo_push(message="Edit")
    bpy.ops.ed.undo()
    assert bpy.context.object.data.surface_patterns[0].seed == 33
    path = str(folder / "patterns.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    (folder / "source.png").unlink()
    bpy.ops.wm.open_mainfile(filepath=path)
    for saved in (bpy.context.object.data.surface_patterns[0],
                  bpy.data.materials["Pattern material"].paint_stack.layers[0].pattern,
                  bpy.data.brushes["Independent"].surface_pattern):
        assert saved.seed == 33 and saved.version == 1
        assert saved.image.packed_file and not saved.missing()
    saved.image.unpack(method='REMOVE')
    assert saved.missing() and saved.image.filepath.endswith('source.png')


with tempfile.TemporaryDirectory() as folder:
    check(Path(folder))


def picker():
    from bl_operators import surface_patterns as sp
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_cube_add()
    bpy.ops.object.mode_set(mode='SCULPT')
    pat = bpy.context.scene.surface_pattern
    brush = sp.active_brush(bpy.context)
    original = brush.texture, brush.texture_slot.map_mode
    for kind in ('PORES', 'NOISE'):
        assert bpy.ops.paint.pattern_choose(selection=kind) == {'FINISHED'}
        sp.thumbnail(pat)
        pixels = sp._previews[kind].image_pixels_float[:][::4]
        assert max(pixels) > min(pixels)
        assert bpy.ops.paint.surface_pattern(action='APPLY') == {'FINISHED'}
        local = sp.active_brush(bpy.context)
        assert not local.library and local.surface_pattern.kind == kind and local.texture
        assert brush.texture == original[0]
    assert bpy.ops.paint.surface_pattern(action='CLEAR') == {'FINISHED'}
    assert sp.active_brush(bpy.context) == brush
    assert original == (brush.texture, brush.texture_slot.map_mode)


picker()
