# SPDX-License-Identifier: GPL-2.0-or-later
"""Exercise a custom Asset Browser library and the texture paint popover in factory Blender."""
from pathlib import Path
import tempfile
from types import SimpleNamespace

import bpy
from bl_operators import material_pack, material_shelf


def make_pack(root):
    brush = bpy.data.brushes.new("Steel Draw", mode='TEXTURE_PAINT')
    brush.image_brush_type = 'DRAW'
    item = material_pack.write_asset(root, 'test-brush', 'brush', brush, 'Shelf/Brushes')
    other = bpy.data.materials.new("Unrelated")
    unsupported = material_pack.write_asset(root, 'test-other', 'filter', other, 'Shelf/Filters')
    bpy.data.materials.remove(other)
    bpy.data.brushes.remove(brush)
    material_pack.build_pack(root, uid='shelf-test')
    return item, unsupported


def reference(library, item):
    group = material_shelf._GROUPS[item['type']]
    identifier = f"{item['path']}/{group}/{item['title']}"
    return dict(asset_library_type='CUSTOM', asset_library_identifier=library.name,
                relative_asset_identifier=identifier)


def check(root):
    context = bpy.context
    item, unsupported = make_pack(root)
    libraries = context.preferences.filepaths.asset_libraries
    count = len(libraries)
    assert bpy.ops.material.paint_library_add(directory=str(root)) == {'FINISHED'}
    library = material_shelf.register_library(context, root)
    assert len(libraries) == count + 1 and Path(library.path).resolve() == root
    assert (root / "blender_assets.cats.txt").exists()
    shelf = material_shelf.VIEW3D_AST_material_paint
    assert not shelf.poll(context)
    bpy.ops.paint.texture_paint_toggle()
    assert shelf.poll(context)
    assert shelf.bl_space_type == 'EMPTY'  # The brush shelf still owns the bottom region.
    for entry in (item, unsupported):
        group = material_shelf._GROUPS[entry['type']].lower() + 's'
        if entry['type'] == 'BRUSH':
            group = 'brushes'
        with bpy.data.libraries.load(str(root / entry['path']), assets_only=True) as (source, dest):
            assert getattr(source, group) == [entry['title']]
            setattr(dest, group, getattr(source, group))
        block, = getattr(dest, group)
        asset = SimpleNamespace(owner_asset_library=SimpleNamespace(type='CUSTOM'),
                                metadata=block.asset_data, id_type=entry['type'])
        assert shelf.asset_poll(asset) == (entry == item)
        getattr(bpy.data, group).remove(block)
    ref = reference(library, item)
    assert bpy.ops.material.paint_asset(**ref) == {'FINISHED'}
    assert bpy.context.tool_settings.image_paint.brush.name == item['title']
    assert bpy.ops.material.paint_asset(**reference(library, unsupported)) == {'CANCELLED'}
    ref['relative_asset_identifier'] = "../outside.blend/Brush/Steel Draw"
    assert bpy.ops.material.paint_asset(**ref) == {'CANCELLED'}
    assert bpy.context.tool_settings.image_paint.brush.name == item['title']
    print("PASS material library registration, shelf filtering and brush activation")


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as folder:
        check(Path(folder).resolve())
