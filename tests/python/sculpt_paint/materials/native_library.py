# SPDX-License-Identifier: GPL-2.0-or-later
"""Use ready-made materials, stamps, brushes and lights from an installed pack."""
from pathlib import Path
import sys

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from native_packs import Library, cancelled
from bl_operators import material_pack as packs, paint_packs, paint_shelf

SIZE = 64


def rows(low, high):
    """A vertical ramp, so that flipped or swapped maps are noticed."""
    values = np.ones((SIZE, SIZE, 4), np.float32)
    values[..., :3] = np.linspace(low, high, SIZE)[:, None, None]
    return values


class Shelf(Library):
    """A painted plane, and a pack with one item of each kind."""

    def __enter__(self):
        super().__enter__()
        self.storage = paint_shelf.storage
        paint_shelf.storage = lambda: self.root / 'config' / 'choices.json'
        paint_shelf._saved = None
        paint_shelf._items.clear()
        bpy.ops.wm.read_factory_settings(use_empty=True)
        root = self.root / 'source' / 'paint-test'
        self.maps = {}
        for uid, metallic in (('steel', 1), ('wood', 0)):
            self.material(root, uid, metallic)
        for uid, kind in (('bolt', 'stamp'), ('badge', 'decal'), ('dust', 'grunge')):
            packs.write_asset(root, uid, kind, self.image(uid.title(), rows(0, 1)), 'Test/Images')
        brush = bpy.data.brushes.new("Ink", mode='TEXTURE_PAINT')
        packs.write_asset(root, 'ink', 'brush', brush, 'Test/Brushes')
        packs.write_asset(root, 'later', 'procedural', bpy.data.node_groups.new("Later", 'ShaderNodeTree'), 'Test/Later')
        packs.build_pack(root, uid='paint-test')
        bpy.ops.wm.read_factory_settings(use_empty=True)
        assert bpy.ops.material.pack_add(directory=str(root)) == {'FINISHED'}
        bpy.ops.mesh.primitive_plane_add()
        self.mat = bpy.data.materials.new("Painted")
        bpy.context.object.data.materials.append(self.mat)
        assert bpy.ops.material.native_start(resolution=SIZE) == {'FINISHED'}
        self.stack = self.mat.native_paint
        return self

    def __exit__(self, *args):
        paint_shelf.storage = self.storage
        paint_shelf._saved = None
        super().__exit__(*args)

    @staticmethod
    def image(name, values, *, data=True):
        image = bpy.data.images.new(name, SIZE, SIZE, alpha=True, float_buffer=True, is_data=data)
        image.pixels.foreach_set(values.ravel())
        image.update()
        image.pack()
        return image

    def material(self, root, uid, metallic):
        mat = bpy.data.materials.new(uid.title())
        mat.metallic = metallic
        maps = dict(color=rows(.1, .9), roughness=rows(.2, .6), height=rows(0, 1))
        if uid == 'wood':
            maps['color'] = rows(.5, .5)
        for role, values in maps.items():
            node = mat.node_tree.nodes.new('ShaderNodeTexImage')
            node.label, node.image = role, self.image(uid + role, values, data=role != 'color')
        self.maps[uid] = maps
        packs.write_asset(root, uid, 'base', mat, 'Test/Materials')

    def layers(self):
        return [entry.name for entry in self.stack.entries if entry.kind == 'LAYER']

    def shown(self, role):
        name = "Check " + role
        assert bpy.ops.paint.native_evaluate(output=name, channel=role) == {'FINISHED'}
        image = bpy.data.images[name]
        values = np.empty(len(image.pixels), np.float32)
        image.pixels.foreach_get(values)
        bpy.data.images.remove(image)
        return values.reshape(SIZE, SIZE, 4)[..., 0]

    def expect(self, uid, metallic):
        maps = self.maps[uid]
        for role in ('color', 'roughness'):
            np.testing.assert_allclose(self.shown(role), maps[role][..., 0], atol=2e-3, err_msg=role)
        np.testing.assert_allclose(self.shown('height'), (maps['height'][..., 0]*2-1)*.065, atol=2e-3)
        np.testing.assert_allclose(self.shown('metallic'), metallic, atol=2e-3)


def use(name, **args):
    return bpy.ops.material.library_use(key='paint-test/' + name, **args)


def materials():
    """A material becomes one layer with all of its maps, and nothing else stays in the file."""
    with Shelf() as shelf:
        count = len(bpy.data.materials)
        assert use('steel') == {'FINISHED'}
        assert shelf.layers()[-1] == "Steel" and len(shelf.layers()) == 2
        shelf.expect('steel', 1)
        assert len(bpy.data.materials) == count
        assert all(not image.library for image in bpy.data.images)
        # The project does not need the library anymore.
        for image in bpy.data.images:
            assert not image.get("gu_library") or image.packed_file
        assert bpy.ops.material.pack_remove(uid='paint-test') == {'FINISHED'}
        shelf.expect('steel', 1)
        assert cancelled(use, name='wood')


def swap():
    """Trying materials swaps the layer and keeps its placement, until it is masked or changed."""
    with Shelf() as shelf:
        use('steel')
        shelf.mat.paint_image_repeat = 2
        repeated = shelf.shown('color')
        np.testing.assert_allclose(repeated[:SIZE//2], repeated[SIZE//2:], atol=.05)
        images = len(bpy.data.images)
        assert use('wood') == {'FINISHED'}
        assert shelf.layers() == ["Paint", "Wood"] and shelf.mat.paint_image_repeat == 2
        assert len(bpy.data.images) == images
        shelf.mat.paint_image_repeat = 1
        shelf.expect('wood', 0)
        # Dragging adds another layer.
        assert use('steel', add=True) == {'FINISHED'}
        assert shelf.layers() == ["Paint", "Wood", "Steel"]
        paint_shelf.selected_layer(shelf.stack).opacity = .5
        assert use('wood') == {'FINISHED'}
        assert shelf.layers() == ["Paint", "Wood", "Steel", "Wood"]
        # A locked material is left alone.
        shelf.stack.locked = True
        assert cancelled(use, name='steel')
        shelf.stack.locked = False
        assert shelf.layers() == ["Paint", "Wood", "Steel", "Wood"]


def brushes():
    """Stamps and decals are placed once per drag, and the brush gets its own stroke back after them."""
    with Shelf():
        bpy.ops.object.mode_set(mode='TEXTURE_PAINT')
        paint = bpy.context.tool_settings.image_paint
        start = paint.brush
        assert start and start.image_brush_type == 'DRAW'
        name, method, shared, color = start.name, start.stroke_method, start.use_unified_color, tuple(start.color)
        for uid, slot in (('bolt', 'mask_texture'), ('badge', 'texture')):
            assert use(uid) == {'FINISHED'}
            brush = paint.brush
            other = 'texture' if slot == 'mask_texture' else 'mask_texture'
            assert brush.stroke_method == 'ANCHORED' and brush.name.startswith(name)
            white = not brush.use_unified_color and tuple(brush.color) == (1, 1, 1)
            assert white if uid == 'badge' else brush.use_unified_color == shared
            assert getattr(brush, slot).image.packed_file and not getattr(brush, other)
        assert use('dust') == {'FINISHED'}
        assert paint.brush.stroke_method == method and paint.brush.mask_texture and not paint.brush.texture
        assert paint.brush.use_unified_color == shared and np.allclose(paint.brush.color, color)
        assert use('ink') == {'FINISHED'} and paint.brush.name == "Ink"


def favorites():
    """Favorites and recent items are kept between sessions, and damaged items are refused."""
    with Shelf() as shelf:
        use('steel')
        use('wood')
        assert paint_shelf.choices()['recent'] == ['paint-test/wood', 'paint-test/steel']
        assert bpy.ops.material.library_favorite(key='paint-test/steel') == {'FINISHED'}
        paint_shelf._saved = None
        assert paint_shelf.choices()['favorites'] == ['paint-test/steel']
        bpy.ops.material.library_favorite(key='paint-test/steel')
        assert not paint_shelf.choices()['favorites']
        assert cancelled(use, name='later') and cancelled(use, name='missing') and cancelled(use, name='../steel')
        (_, root, _), = paint_packs.libraries(bpy.context)
        (root / 'assets/steel/asset.blend').write_bytes(b"broken")
        layers, images = shelf.layers(), len(bpy.data.images)
        assert cancelled(use, name='steel')
        assert shelf.layers() == layers and len(bpy.data.images) == images


if __name__ == '__main__':
    tests = dict(materials=materials, swap=swap, brushes=brushes, favorites=favorites)
    for name in sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else tests:
        tests[name]()
        print("PASS", name)
