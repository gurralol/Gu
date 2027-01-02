# SPDX-License-Identifier: GPL-2.0-or-later
"""Save layers as smart materials and masks, and use them on other models."""
from pathlib import Path
import sys

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from native_packs import Library, cancelled
from bl_operators import material_pack as packs, paint_own, paint_packs, paint_shelf, paint_smart

SIZE = 64


class Own(Library):
    """An empty personal library and a painted cube."""

    def __enter__(self):
        super().__enter__()
        self.storage = paint_shelf.storage
        paint_shelf.storage = lambda: self.root / 'config' / 'choices.json'
        paint_shelf._saved = None
        bpy.ops.wm.read_factory_settings(use_empty=True)
        self.first = self.model("First")
        return self

    def __exit__(self, *args):
        paint_shelf.storage = self.storage
        paint_shelf._saved = None
        paint_shelf.forget_pictures()
        super().__exit__(*args)

    @staticmethod
    def model(name, scale=1, size=SIZE):
        """A beveled box, so that there are edges and directions for the masks."""
        bpy.ops.mesh.primitive_cube_add()
        obj = bpy.context.object
        obj.name = name
        obj.data.transform(__import__('mathutils').Matrix.Diagonal((scale, scale*.5, scale*2, 1)))
        modifier = obj.modifiers.new("Bevel", 'BEVEL')
        modifier.width, modifier.segments = .15*scale, 3
        obj.data.materials.append(bpy.data.materials.new(name))
        assert bpy.ops.material.native_start(resolution=size) == {'FINISHED'}
        return obj

    @staticmethod
    def activate(obj):
        bpy.context.view_layer.objects.active = obj

    def check_files(self):
        """What the library contains is a complete and valid pack."""
        _, root, _ = paint_own.own(bpy.context)
        report = packs.validate_pack(root, inspect=True)
        return {item['id']: item for item in report['items']}


def paint():
    return bpy.context.object.active_material.native_paint


def layer(action, **settings):
    assert bpy.ops.paint.native_layer(action=action, **settings) == {'FINISHED'}
    return paint_smart.selected(paint())


def rust():
    """A group with two fills, a generated mask, a filter and a custom channel."""
    group = layer('GROUP', name="Rust").uid
    layer('FILL', name="Iron", uid=group, color=(.1, .1, .12, 1), material_fill=True, roughness=.4, metallic=1)
    top = layer('FILL', name="Flakes", uid=group, color=(.4, .1, .03, 1), material_fill=True, roughness=.9)
    assert bpy.ops.material.smart_mask(kind='WEAR') == {'FINISHED'}
    assert bpy.ops.material.smart_mask(kind='DUST') == {'FINISHED'}
    layer('FILTER', uid=top.uid, effect='LEVELS', channel='color')
    layer('SELECT', uid=group)
    return group


def inside(uid, name=None):
    return [entry for entry in paint_smart.subtree(paint(), [uid]) if name in {None, entry.name}]


def shown(role='color'):
    name = "Check " + role
    assert bpy.ops.paint.native_evaluate(output=name, channel=role) == {'FINISHED'}
    image = bpy.data.images[name]
    values = np.empty(len(image.pixels), np.float32)
    image.pixels.foreach_get(values)
    bpy.data.images.remove(image)
    return values


def key(name):
    return paint_own.own(bpy.context)[2] + '/' + name


def use(name, **settings):
    assert bpy.ops.material.library_use(key=key(name), **settings) == {'FINISHED'}, name
    return paint_smart.selected(paint())


def save(title, **settings):
    return bpy.ops.material.library_save(title=title, **settings)


def roundtrip():
    """A saved group looks the same on the same model, and is made again for another one."""
    with Own() as own:
        group = rust()
        expected = {role: shown(role) for role in ('color', 'roughness', 'metallic')}
        materials, images = len(bpy.data.materials), len(bpy.data.images)
        assert save("Rust") == {'FINISHED'}
        assert (len(bpy.data.materials), len(bpy.data.images)) == (materials, images)
        item = own.check_files()['rust']
        assert item['required_maps'] == ['AO', 'CURVATURE', 'NORMAL'] and not item['images']

        _, root, _ = paint_own.own(bpy.context)
        with bpy.data.libraries.load(str(root / item['path'])) as (_, target):
            target.materials = ["Rust"]
        preview = target.materials[0].preview
        assert tuple(preview.image_size) == (256, 256) and any(preview.image_pixels_float[:3])
        bpy.data.batch_remove([target.materials[0]])
        assert paint_shelf.choices()['recent'] == [key('rust')]

        twin = own.model("Twin")
        new = use('rust')
        assert new.kind == 'GROUP' and new.name == "Rust" and len(inside(new.uid)) == len(paint_smart.read(
            own.first.active_material.native_paint, [group]))
        for role, values in expected.items():
            # The maps of two equal meshes can round a texel on a border differently.
            assert (abs(shown(role) - values) > 1e-4).mean() < .001, role

        # Another size and resolution get their own maps, and detail keeps its size.
        large = own.model("Large", scale=3, size=128)
        new = use('rust')
        maps = [entry.image for entry in inside(new.uid) if entry.image]
        assert maps and all(tuple(image.size) == (128, 128) for image in maps)
        old = next(e for e in twin.active_material.native_paint.entries if e.role == 'UV_SETTINGS').value
        now = next(e for e in inside(new.uid) if e.role == 'UV_SETTINGS').value
        np.testing.assert_allclose(now[0], old[0]*max(large.dimensions)/max(twin.dimensions), rtol=1e-3)
        assert np.ptp(shown()) > .1


def painting():
    """Brush strokes stay out unless they are included."""
    with Own() as own:
        group = layer('GROUP', name="Scribble").uid
        layer('PAINT', name="Ink", uid=group)
        canvas = next(e for e in inside(group) if e.image).image
        pixels = np.zeros((SIZE, SIZE, 4), np.float32)
        pixels[10:20, 10:20] = .8, .2, .1, 1
        canvas.pixels.foreach_set(pixels.ravel())
        canvas.update()
        fill = layer('FILL', name="Glow", uid=group)
        layer('MASK', uid=fill.uid)
        layer('SELECT', uid=group)
        assert paint_smart.painted(paint(), paint_smart.read(paint(), [group], paint=False))
        assert save("Empty") == save("Full", paint=True) == {'FINISHED'}
        items = own.check_files()
        assert not items['empty']['images'] and len(items['full']['images']) == 2
        own.model("Other", size=128)
        for name, covered in (('empty', 0), ('full', 400)):
            new = use(name)
            image = next(e for e in inside(new.uid) if paint_smart.paint_command(paint(), e) == 'CANVAS').image
            alpha = paint_smart.pixels_of(image)[3::4]
            assert tuple(image.size) == (128, 128) and (alpha > .5).sum() == covered, name
            assert sum(e.kind == 'MASK' for e in inside(new.uid)) == 1


def masks():
    """Masks go on the selected layer, and need everything that they read."""
    with Own() as own:
        rust()
        flakes = next(e for e in paint().entries if e.name == "Flakes")
        layer('SELECT', uid=flakes.uid)
        assert save("Worn Edges", kind='mask') == {'FINISHED'}
        assert own.check_files()['worn-edges']['kind'] == 'mask'
        own.model("Other")
        target = layer('FILL', name="Paint")
        before = shown()
        use('worn-edges')
        assert paint_smart.selected(paint()) == target
        assert {e.role for e in inside(target.uid) if e.role.startswith('MASK.')} == {'MASK.WEAR', 'MASK.DUST'}
        assert not np.allclose(before, shown(), atol=.01)
        group = layer('GROUP', name="Group")
        assert cancelled(bpy.ops.material.library_use, key=key('worn-edges'))
        # An anchor to a layer outside is explained instead of saved.
        top = layer('FILL', name="Top", uid=group.uid)
        layer('ANCHOR', uid=top.uid, source_uid=target.uid)
        layer('SELECT', uid=top.uid)
        assert cancelled(save, title="Broken")
        assert 'broken' not in own.check_files()


def update():
    """A newer version keeps what was changed on each model. A reset only keeps painting."""
    with Own() as own:
        group = rust()
        assert save("Rust") == {'FINISHED'}
        other = own.model("Other")
        new = use('rust').uid
        stack = paint()
        assert paint_smart.untouched(other.active_material, new)
        iron = next(e for e in inside(new) if e.name == "Iron")
        channel = next(e for e in inside(iron.uid) if e.role == 'roughness')
        channel.value = (.77, .77, .77, 1)
        layer('FILL', name="Mine", uid=new)
        layer('SELECT', uid=new)
        assert not paint_smart.untouched(other.active_material, new)

        # Change the original and save it again.
        own.activate(own.first)
        flakes = next(e for e in paint().entries if e.name == "Flakes")
        next(e for e in inside(flakes.uid) if e.role == 'color' and e.kind == 'CHANNEL').value = (0, .5, 0, 1)
        iron = next(e for e in paint().entries if e.name == "Iron")
        next(e for e in inside(iron.uid) if e.role == 'roughness').value = (.2, .2, .2, 1)
        layer('FILL', name="Dust", uid=group)
        layer('SELECT', uid=group)
        assert save("Rust", mode='UPDATE') == {'FINISHED'}
        assert own.check_files()['rust']['version'] == 2 and len(own.check_files()) == 1

        own.activate(other)
        below = layer('FILL', name="Above").uid
        layer('SELECT', uid=new)
        assert bpy.ops.material.library_renew() == {'FINISHED'}
        new = paint_smart.selected(stack).uid
        names = [e.name for e in inside(new) if e.kind == 'LAYER']
        assert names == ["Iron", "Flakes", "Dust", "Mine"], names
        value = lambda name, role: next(e for e in inside(next(
            e for e in inside(new) if e.name == name and e.kind == 'LAYER').uid) if e.role == role
            and e.kind == 'CHANNEL').value[0]
        assert abs(value("Iron", 'roughness') - .77) < 1e-6 and value("Flakes", 'color') == 0
        rows = [e.uid for e in stack.entries if e.kind in {'LAYER', 'GROUP'} and not e.parent_uid]
        assert rows.index(new) < rows.index(below)
        assert paint_smart.instance(other.active_material, new)['version'] == 2
        assert not paint_smart.untouched(other.active_material, new)

        assert bpy.ops.material.library_renew(reset=True) == {'FINISHED'}
        new = paint_smart.selected(stack).uid
        assert [e.name for e in inside(new) if e.kind == 'LAYER'] == ["Iron", "Flakes", "Dust"]
        assert abs(value("Iron", 'roughness') - .2) < 1e-6
        assert paint_smart.untouched(other.active_material, new)


def choose():
    """Trying one after another swaps, and removed items leave the models alone."""
    with Own() as own:
        rust()
        assert save("Rust") == {'FINISHED'}
        layer('FILL', name="Plain", color=(0, 0, 1, 1))
        assert save("Plain") == {'FINISHED'} and save("Plain") == {'FINISHED'}
        assert set(own.check_files()) == {'rust', 'plain', 'plain-2'}
        own.model("Other")
        count = len([e for e in paint().entries if not e.parent_uid])
        use('rust')
        use('plain')
        assert paint_smart.selected(paint()).name == "Plain"
        assert len([e for e in paint().entries if not e.parent_uid]) == count+1
        use('rust', add=True)
        assert len([e for e in paint().entries if not e.parent_uid]) == count+2
        uids = [e.uid for e in paint().entries]
        assert bpy.ops.material.library_discard(key=key('rust')) == {'FINISHED'}
        assert set(own.check_files()) == {'plain', 'plain-2'} and [e.uid for e in paint().entries] == uids
        _, root, _ = paint_own.own(bpy.context)
        assert (root.parent / 'previous' / 'rust-1' / 'asset.blend').is_file()
        assert cancelled(bpy.ops.material.library_use, key=key('rust'))


def brushes():
    """A brush is saved with its stamp, and can be used after the original is gone."""
    with Own() as own:
        bpy.ops.object.mode_set(mode='TEXTURE_PAINT')
        paint_settings = bpy.context.tool_settings.image_paint
        image = bpy.data.images.new("Star", 32, 32, alpha=True)
        image.pixels[:] = [.5]*32*32*4
        image.pack()
        texture = bpy.data.textures.new("Star", type='IMAGE')
        texture.image = image
        brush = paint_settings.brush.copy()
        brush.name = "Star Brush"
        brush.asset_mark()
        brush.mask_texture, brush.stroke_method, brush.use_unified_size = texture, 'ANCHORED', False
        brush.size = 77
        assert bpy.ops.brush.asset_activate(
            asset_library_type='LOCAL', relative_asset_identifier='Brush/Star Brush') == {'FINISHED'}
        counts = [len(getattr(bpy.data, name)) for name in ('brushes', 'textures', 'images')]
        assert bpy.ops.material.library_save_brush(title="My Star") == {'FINISHED'}
        assert counts == [len(getattr(bpy.data, name)) for name in ('brushes', 'textures', 'images')]
        assert paint_settings.brush == brush and brush.name == "Star Brush"
        item = own.check_files()['my-star']
        assert item['kind'] == 'brush' and [i['role'] for i in item['images']] == ['tip_mask']
        # The current brush can itself come from a library.
        use('my-star')
        assert paint_settings.brush.name == "My Star" and paint_settings.brush.size == 77
        assert paint_settings.brush.mask_texture.image.packed_file
        assert bpy.ops.material.library_save_brush(title="Again") == {'FINISHED'}
        assert len(own.check_files()['again']['images']) == 1
        # The brushes of Gu keep their tip and picture.
        for name in ("Chalk", "Ink"):
            assert bpy.ops.brush.asset_activate(
                asset_library_type='ESSENTIALS',
                relative_asset_identifier='brushes/blendphys_stylized.blend/Brush/' + name) == {'FINISHED'}
            contrast = paint_settings.brush.texture_paint_settings.grain_contrast
            assert bpy.ops.material.library_save_brush(title="My " + name) == {'FINISHED'}
            assert len(own.check_files()['my-' + name.lower()]['images']) == 1
            use('my-' + name.lower())
            assert paint_settings.brush.name == "My " + name
            assert paint_settings.brush.texture_paint_settings.grain_contrast == contrast
            assert paint_settings.brush.mask_texture.image.packed_file


def share():
    """The library becomes one file that another computer can add, also after it changed."""
    with Own() as own:
        rust()
        assert save("Rust") == {'FINISHED'}
        path = own.root / 'Shared.zip'
        assert bpy.ops.material.library_share(filepath=str(path)) == {'FINISHED'}
        home = paint_packs.location
        folder = paint_own.own(bpy.context)[1].parent.parent
        assert cancelled(bpy.ops.material.pack_add, directory=str(own.root), files=[dict(name=path.name)])
        assert save("Second") == {'FINISHED'}
        assert bpy.ops.material.library_share(filepath=str(own.root / 'Newer')) == {'FINISHED'}
        # A computer without this library.
        libraries = bpy.context.preferences.filepaths.asset_libraries
        libraries.remove(paint_own.own(bpy.context)[0])
        folder.rename(folder.with_name('away'))
        try:
            for name, count in (('Shared.zip', 1), ('Newer.zip', 2)):
                assert bpy.ops.material.pack_add(directory=str(own.root), files=[dict(name=name)]) == {'FINISHED'}
                (_, root, uid), = paint_packs.libraries(bpy.context)
                assert not paint_own.is_own(root) and len(packs.validate_pack(root)['items']) == count
            assert paint_packs.title(uid) == "Shared Library" and home() == folder
            own.model("Other")
            assert bpy.ops.material.library_use(key=uid + '/second') == {'FINISHED'}
            # It can not be overwritten, so saving makes a personal copy.
            assert save("Mine") == {'FINISHED'} and set(own.check_files()) == {'mine'}
        finally:
            (folder.with_name('away')).rename(own.root / 'away')


def recipe():
    """Ready-made recipes from before native painting become normal layers."""
    with Own() as own:
        mask = dict(kind='GENERATOR', generator='MOSS', name="Moss", strength=.9, threshold=.5, width=.2,
                    edge_width=0, mix=1., operation=1, invert=1, direction=[0, 0, 1], world=1, scale=8.,
                    size=.1, seed=4, angle=0., noise=.3)
        layers = [dict(name=name, opacity=1., color=[.1, .2, .3], roughness=.5, metallic=0., height=.01,
                       effects=effects) for name, effects in (("Stone", []), ("Growth", [mask]))]

        class Recipe(dict):
            name = "Wall"

            def bl_system_properties_get(self):
                return dict(paint_stack=dict(layers=layers))
        rows = paint_smart.unpack(Recipe(), bpy.context.object)
        uids = paint_smart.build(bpy.context, bpy.context.object.active_material, rows)
        found = next(e for e in paint().entries if e.role == 'MASK.MOSS')
        assert found.invert and found.mask_operation == 'REPLACE' and abs(found.opacity-.9) < 1e-6
        assert {e.role for e in inside(found.uid)} == {
            'MASK.MOSS', 'NORMAL', 'POSITION', 'WORLD_X', 'WORLD_Y', 'WORLD_Z', 'BOUNDS', 'UV_SETTINGS', 'BREAKUP'}
        assert len(uids) == len(rows) and np.ptp(shown()) > .01


if __name__ == '__main__':
    tests = dict(roundtrip=roundtrip, painting=painting, masks=masks, update=update, choose=choose, recipe=recipe,
                 brushes=brushes, share=share)
    for name in sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else tests:
        tests[name]()
        print("PASS", name)
