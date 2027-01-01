# SPDX-License-Identifier: GPL-2.0-or-later
"""The optional output adapter stays constant and reversible as the native stack grows."""
from pathlib import Path
import tempfile
import sys

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from native_eval import evaluate

tag = "_gu_native_output_v1"
publish = bpy.ops.paint.native_publish
edit = bpy.ops.paint.native_layer


def material():
    return bpy.context.object.active_material


def shader():
    return next(node for node in material().node_tree.nodes if node.type == 'BSDF_PRINCIPLED')


def outputs():
    return {node.get(tag): node.image for node in material().node_tree.nodes
            if node.type == 'TEX_IMAGE' and node.get(tag)}


def verify(height=False):
    images = outputs()
    roles = ('color', 'roughness', 'metallic') + (('height',) if height else ())
    assert set(images) == set(range(1, len(roles) + 1))
    for key, role in enumerate(roles, 1):
        image = images[key]
        assert image.packed_file and image.get(tag) == key and image.users == 1
        pixels = np.array(image.pixels[:], dtype=np.float32).reshape((*image.size, 4))
        if key != 1:
            pixels[..., :3] *= pixels[..., 3:]
        np.testing.assert_allclose(pixels, evaluate(role), atol=1e-5, rtol=0)


def render(folder, engine, name):
    scene = bpy.context.scene
    scene.render.engine = engine
    scene.cycles.samples = 4
    scene.cycles.use_denoising = False
    scene.render.resolution_x = scene.render.resolution_y = 96
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    path = folder / (name + '.png')
    scene.render.filepath = str(path)
    assert bpy.ops.render.render(write_still=True) == {'FINISHED'}
    im = bpy.data.images.load(str(path))
    data = np.array(im.pixels[:]).reshape(96, 96, 4)[38:58, 38:58, :3].mean(axis=(0, 1))
    bpy.data.images.remove(im)
    return data


def instances(folder):
    """Render a minified checker through a shared material and a collection instance."""
    bpy.ops.wm.read_factory_settings(use_empty=False)
    scene = bpy.context.scene
    bpy.data.objects.remove(bpy.context.object, do_unlink=True)
    camera = scene.camera
    camera.location = (0, 0, 8)
    camera.rotation_euler = (0, 0, 0)
    camera.data.type = 'ORTHO'
    camera.data.ortho_scale = 6
    sun = bpy.data.objects['Light']
    sun.data.type = 'SUN'
    sun.rotation_euler = (0, 0, 0)
    sun.data.energy = 2
    scene.view_settings.view_transform = 'Standard'
    bpy.ops.mesh.primitive_plane_add(size=1.5, location=(-2, 0, 0))
    plane = bpy.context.object
    mat = bpy.data.materials.new("Shared Paint")
    plane.data.materials.append(mat)
    # The active editing map on the second mesh intentionally differs from its render UV.
    second = plane.copy()
    second.data = plane.data.copy()
    scene.collection.objects.link(second)
    second.location.x = 0
    uv = second.data.uv_layers.active
    other = second.data.uv_layers.new(name="Edit")
    second.data.uv_layers.active = other
    uv.active_render = True
    for loop in uv.uv:
        loop.vector.y += 1
    collection = bpy.data.collections.new("Repeated paint")
    replica = plane.copy()
    replica.location.x = 0
    collection.objects.link(replica)
    instance = bpy.data.objects.new("Instance", None)
    scene.collection.objects.link(instance)
    instance.location.x = 2
    instance.instance_type = 'COLLECTION'
    instance.instance_collection = collection
    stack = mat.native_paint
    size = 512
    stack.initialize(resolution=size)
    layer = stack.add('LAYER')
    layer.paint_rgb = True
    channel = stack.add('CHANNEL', role='color', parent_uid=layer.uid)
    source = bpy.data.images.new("Shared tiles", size, size, tiled=True, alpha=True)
    source.filepath_raw = "//Shared.<UDIM>.png"
    with bpy.context.temp_override(edit_image=source):
        bpy.ops.image.tile_add(number=1011, width=size, height=size, fill=True, alpha=True)
    checker = np.indices((size, size)).sum(axis=0) % 2
    values = np.ones((size, size, 4), dtype=np.float32)
    values[..., 0], values[..., 1], values[..., 2] = checker, 1-checker, 0
    source.tiles[0].pixels.foreach_set(values.ravel())
    values[:] = (0, 0, 1, 1)
    source.tiles[1].pixels.foreach_set(values.ravel())
    source.update()
    source.pack()
    stack.add('TARGET', image=source, parent_uid=channel.uid)
    assert publish(live=True) == {'FINISHED'}
    first = outputs()[1].session_uid
    assert publish(live=True) == {'FINISHED'}
    assert first != outputs()[1].session_uid
    path = str(folder / "instances.blend")
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
    engines = ['CYCLES'] + (['BLENDER_EEVEE'] if '--eevee' in sys.argv else [])
    stack = material().native_paint
    layer = next(e for e in stack.entries if e.kind == 'LAYER')
    source = next(e.image for e in stack.entries if e.kind == 'TARGET')
    resident = outputs()[1]
    for engine in engines:
        for index in range(2):
            values[..., 0], values[..., 1], values[..., 2] = checker, 1-checker, 0
            if index:
                values[:] = values[..., [2, 1, 0, 3]]
            source.tiles[0].pixels.foreach_set(values.ravel())
            source.update()
            layer.opacity = .99 if index else 1.
            assert outputs()[1] == resident
            render(folder, engine, engine + '-instance')
            image = bpy.data.images.load(str(folder / (engine + '-instance.png')))
            rgb = np.array(image.pixels[:]).reshape(96, 96, 4)[42:54, :, :3]
            bpy.data.images.remove(image)
            left, center, right = [rgb[:, x-6:x+6] for x in (16, 48, 80)]
            for patch in (left, right):
                if index:
                    patch = patch[..., ::-1]
                mean = patch.mean((0, 1))
                assert min(mean[:2]) > mean[2] + .2, (engine, mean)
                assert abs(mean[0] - mean[1]) < .06, (engine, mean)
                if engine == 'BLENDER_EEVEE':
                    assert patch[..., :2].std() < .04, patch.std((0, 1))
            blue = center.mean((0, 1))
            assert blue[2] > max(blue[:2]) + .2, (engine, blue)
    print("PASS minified checker, render UV, shared and instanced sparse tiles after reload", engines)


def test(folder):
    tree = material().node_tree
    artist = tree.nodes.new('ShaderNodeRGB')
    artist.name = 'Artist Color'
    artist.outputs[0].default_value = (.001, .01, 1, 1)
    tree.links.new(artist.outputs[0], shader().inputs['Base Color'])
    initial = len(tree.nodes)
    stack = material().native_paint
    stack.initialize(resolution=64)
    assert edit(action='FILL', color=(1, .01, .001, 1)) == {'FINISHED'}
    base = stack.active_uid
    for entry in stack.entries:
        if entry.role == 'roughness':
            entry.locked = False
            entry.value = (.25, .25, .25, 1)
    assert publish() == {'FINISHED'}
    assert len(tree.nodes) == initial + 6
    verify()
    count = len(bpy.data.images)
    for index in range(8):
        assert edit(action='PAINT') == {'FINISHED'}
        assert publish() == {'FINISHED'}
        assert len(tree.nodes) == initial + 6 and len(bpy.data.images) == count + index + 1
    verify()
    path = str(folder / "published.blend")
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
    verify()
    tree = material().node_tree
    expected = evaluate('color')
    engines = ['CYCLES'] + (['BLENDER_EEVEE'] if '--eevee' in sys.argv else [])
    for engine in engines:
        red = render(folder, engine, engine + '-published')
        assert red[0] > red[2] + .1, red
        assert publish(disconnect=True) == {'FINISHED'}
        assert len(tree.nodes) == initial
        assert shader().inputs['Base Color'].links[0].from_node.name == 'Artist Color'
        np.testing.assert_array_equal(evaluate('color'), expected)
        blue = render(folder, engine, engine + '-original')
        assert blue[2] > blue[0] + .1, blue
        assert publish() == {'FINISHED'}
    texture = next(n for n in tree.nodes if n.get(tag) == 1 and n.type == 'TEX_IMAGE')
    tree.nodes.remove(texture)
    state = len(tree.nodes), len(tree.links), len(bpy.data.images)
    try:
        publish()
    except RuntimeError:
        pass
    else:
        raise AssertionError("Replaced a modified adapter")
    assert state == (len(tree.nodes), len(tree.links), len(bpy.data.images))
    np.testing.assert_array_equal(evaluate('color'), expected)
    print("PASS reversible constant-size adapter, artist link, reopen and render", engines)


def tiled(folder):
    mat = bpy.context.object.active_material = bpy.data.materials.new('UDIM')
    stack = mat.native_paint
    stack.initialize(resolution=32)
    layer = stack.add('LAYER')
    layer.paint_rgb = True
    image = bpy.data.images.new("Tiles", 32, 32, tiled=True, alpha=True)
    image.filepath_raw = "//Authored.<UDIM>.png"
    with bpy.context.temp_override(edit_image=image):
        bpy.ops.image.tile_add(number=1011, width=32, height=32, fill=True, alpha=True)
    for index, tile in enumerate(image.tiles):
        tile.pixels.foreach_set(np.random.default_rng(index).random(32 * 32 * 4, dtype=np.float32))
    image.update()
    image.pack()
    for role in ('color', 'roughness', 'metallic'):
        channel = stack.add('CHANNEL', role=role, parent_uid=layer.uid)
        channel.value = (.25, .25, .25, 1)
        if role == 'color':
            stack.add('TARGET', image=image, parent_uid=channel.uid)
    assert publish() == {'FINISHED'}
    before = outputs(), set(bpy.data.images)
    image.tiles.new(1012)
    try:
        publish()
    except RuntimeError:
        assert before == (outputs(), set(bpy.data.images))
    else:
        raise AssertionError("Published an incomplete UDIM")
    image.tiles.remove(image.tiles[-1])
    path = str(folder / "published-tiles.blend")
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
    for key, role in enumerate(('color', 'roughness', 'metallic'), 1):
        output = outputs()[key]
        assert len(output.packed_files) == 2
        assert [t.number for t in output.tiles] == [1001, 1011]
        for tile in output.tiles:
            pixels = np.array(tile.pixels[:], dtype=np.float32).reshape(32, 32, 4)
            if key != 1:
                pixels[..., :3] *= pixels[..., 3:]
            np.testing.assert_allclose(pixels, evaluate(role, tile=tile.number), atol=1e-5, rtol=0)
    assert publish(disconnect=True) == {'FINISHED'}
    assert not outputs()
    print("PASS packed UDIM publication, missing tile rollback and reload")


def height_output(folder):
    mat = bpy.context.object.active_material = bpy.data.materials.new('Bump')
    tree = mat.node_tree
    artist = tree.nodes.new('ShaderNodeNewGeometry')
    artist.name = 'Base Normal'
    tree.links.new(artist.outputs['Normal'], shader().inputs['Normal'])
    initial = len(tree.nodes)
    assert edit(action='START', resolution=64) == {'FINISHED'}
    stack = mat.native_paint
    height = next(item for item in stack.entries if item.role == 'height')
    height.locked = False
    height.value = (-.6, -.6, -.6, 1)
    source = stack.entries[stack.active_uid].image
    data = np.full((64, 64, 4), .5, np.float32)
    data[:, :, 3] = .5 + .5 * np.sin(np.arange(64) * (np.pi / 8))
    source.pixels.foreach_set(data.ravel())
    source.update()
    assert publish(live=True) == {'FINISHED'}
    assert len(tree.nodes) == initial + 9
    assert publish(live=True) == {'FINISHED'}
    assert len(tree.nodes) == initial + 9
    verify(height=True)
    assert min(outputs()[4].pixels[:]) < -.59
    path = str(folder / 'bump.blend')
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
    verify(height=True)
    tree = material().node_tree
    bump = shader().inputs['Normal'].links[0].from_node
    assert bump.type == 'BUMP' and bump.inputs['Normal'].links[0].from_node.name == 'Base Normal'
    # Use a visible distance on the two-meter cube at 96 px render resolution.
    bump.inputs['Distance'].default_value = .5
    height = next(item for item in material().native_paint.entries if item.role == 'height')
    engines = ['CYCLES', 'BLENDER_EEVEE'] if '--eevee' in sys.argv else ['CYCLES']
    for engine in engines:
        height.locked = False
        raised = render(folder, engine, engine + '-relief')
        height.locked = True
        verify(height=True)
        flat = render(folder, engine, engine + '-flat')
        print("Height test", engine, raised, flat)
        assert np.any(abs(raised - flat) > .001), (raised, flat)
    height.locked = False
    verify(height=True)
    bump.mute = True
    try:
        publish(disconnect=True)
    except RuntimeError:
        assert len(tree.nodes) == initial + 9
    else:
        raise AssertionError("Removed an edited Bump input")
    bump.mute = False
    assert publish(disconnect=True) == {'FINISHED'}
    assert len(tree.nodes) == initial
    assert shader().inputs['Normal'].links[0].from_node.name == 'Base Normal'
    print("PASS signed height, coverage, existing normal, live reload and render", engines)


def defaults(folder):
    mat = bpy.context.object.active_material = bpy.data.materials.new('Defaults')
    assert edit(action='START', resolution=32) == {'FINISHED'}
    shader().inputs['Base Color'].default_value = (.1, .2, .3, 1)
    assert publish() == {'FINISHED'}

    def base(name):
        mix = shader().inputs[name].links[0].from_node
        key = 'A_Color' if name == 'Base Color' else 'A_Float'
        return next(s for s in mix.inputs if s.identifier == key)

    color = (.4, .5, .6, .7)
    base('Base Color').default_value = color
    shader().inputs['Metallic'].default_value = .3
    base('Roughness').default_value = .25
    shader().inputs['Roughness'].default_value = .75
    assert publish() == {'FINISHED'}
    path = str(folder / "defaults.blend")
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
    before = outputs()
    try:
        publish(disconnect=True)
    except RuntimeError as err:
        assert 'Roughness' in str(err)
    else:
        raise AssertionError("Conflicting shader edits lost on disconnect")
    assert outputs() == before
    np.testing.assert_allclose(shader().inputs['Base Color'].default_value, (.1, .2, .3, 1))
    np.testing.assert_allclose(base('Base Color').default_value, color)
    assert base('Roughness').default_value == .25
    assert shader().inputs['Roughness'].default_value == .75
    shader().inputs['Roughness'].default_value = .5
    assert publish(disconnect=True) == {'FINISHED'}
    np.testing.assert_allclose(shader().inputs['Base Color'].default_value, color)
    np.testing.assert_allclose(shader().inputs['Metallic'].default_value, .3)
    assert shader().inputs['Roughness'].default_value == .25
    assert publish() == {'FINISHED'}
    # Older connections have no baseline. Never guess which side to discard.
    old = base('Metallic')
    del old.node['_gu_paint_original_default']
    old.default_value = .82
    try:
        publish(disconnect=True)
    except RuntimeError as err:
        assert 'Metallic' in str(err)
    else:
        raise AssertionError("Replaced an ambiguous legacy value")
    old.default_value = shader().inputs['Metallic'].default_value
    assert publish(disconnect=True) == {'FINISHED'}
    print("PASS edited defaults, conflict rollback, older connections and reload")


def animation(folder):
    mat = bpy.context.object.active_material = bpy.data.materials.new('Animated')
    tree = mat.node_tree
    assert edit(action='START', resolution=32) == {'FINISHED'}

    def refused(disconnect=False):
        before = len(tree.nodes), len(tree.links), len(bpy.data.images), outputs()
        try:
            publish(disconnect=disconnect)
        except RuntimeError as err:
            assert 'animat' in str(err).lower(), err
        else:
            raise AssertionError("Paint connection ignored shader animation")
        assert before == (len(tree.nodes), len(tree.links), len(bpy.data.images), outputs())

    rough = shader().inputs['Roughness']
    rough.keyframe_insert('default_value', frame=1)
    refused()
    rough.keyframe_delete('default_value', frame=1)
    artist = tree.nodes.new('ShaderNodeValue')
    color = tree.nodes.new('ShaderNodeRGB')
    tree.links.new(color.outputs[0], shader().inputs['Base Color'])
    artist.name = 'Animated Roughness'
    tree.links.new(artist.outputs[0], rough)
    for frame, value in ((1, .2), (10, .8)):
        color.outputs[0].default_value = (1 - value, .01, value, 1)
        color.outputs[0].keyframe_insert('default_value', frame=frame)
        artist.outputs[0].default_value = value
        artist.outputs[0].keyframe_insert('default_value', frame=frame)
    assert publish() == {'FINISHED'}
    mix = shader().inputs['Metallic'].links[0].from_node
    mix.name = 'Coverage "custom"'
    base = next(s for s in mix.inputs if s.identifier == 'A_Float')
    base.driver_add('default_value').driver.expression = '0.1'
    refused(disconnect=True)
    assert base.driver_remove('default_value')
    base.keyframe_insert('default_value', frame=1)
    refused(disconnect=True)
    path = str(folder / "animated.blend")
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
    tree = material().node_tree
    engines = ['CYCLES', 'BLENDER_EEVEE'] if '--eevee' in sys.argv else ['CYCLES']
    for engine in engines:
        for frame in (1, 10):
            bpy.context.scene.frame_set(frame)
            rgb = render(folder, engine, f'{engine}-animated-{frame}')
            assert (rgb[0] - rgb[2]) * (1 if frame == 1 else -1) > .05, rgb
    adt = tree.animation_data
    action, slot = adt.action, adt.action_slot
    adt.action = None
    strip = adt.nla_tracks.new().strips.new('Animation', 1, action)
    strip.action_slot = slot
    refused(disconnect=True)
    adt.nla_tracks.remove(adt.nla_tracks[0])
    adt.action = action
    adt.action_slot = slot
    mix = shader().inputs['Metallic'].links[0].from_node
    base = next(s for s in mix.inputs if s.identifier == 'A_Float')
    assert base.keyframe_delete('default_value', frame=1)
    assert publish(disconnect=True) == {'FINISHED'}
    restored = shader().inputs['Roughness'].links[0].from_socket
    assert restored.node.name == 'Animated Roughness'
    for frame, value in ((1, .2), (10, .8)):
        bpy.context.scene.frame_set(frame)
        np.testing.assert_allclose(restored.default_value, value, atol=1e-6)
    print("PASS shader action, NLA and driver protection and animated upstream link")


def normal_outputs(folder):
    bpy.ops.wm.read_factory_settings()
    mat = material()
    tree = mat.node_tree
    original = tree.nodes.new("ShaderNodeNewGeometry")
    original.name = "Artist Normal"
    tree.links.new(original.outputs['Normal'], shader().inputs['Normal'])
    stack = mat.native_paint
    stack.initialize(resolution=32)
    layer = stack.add('LAYER')
    layer.fill, layer.opacity = True, .5
    stack.add('CHANNEL', role='color', parent_uid=layer.uid)
    for role in ('tangent_normal', 'coat_normal'):
        channel = stack.add('CHANNEL', role=role, parent_uid=layer.uid)
        channel.value = (.5, .8, .9, 1)
        binding = stack.add('EFFECT', role='OUTPUT.' + role, parent_uid=layer.uid)
        binding.value = (.5, .5, 1, 1)
        binding.shader_output = True
    assert publish(live=True) == {'FINISHED'}
    assert publish(live=True) == {'FINISHED'}
    assert set(outputs()) == {1, 2, 3, 4, 33, 34}
    for key in (33, 34):
        np.testing.assert_allclose(outputs()[key].pixels[:4], (.5, .8, .9, .5), atol=1e-6)
    bump = shader().inputs['Normal'].links[0].from_node
    assert bump.type == 'BUMP'
    for socket in (bump.inputs['Normal'], shader().inputs['Coat Normal']):
        mix = socket.links[0].from_node
        assert mix.type == 'MIX'
        normal = next(s for s in mix.inputs if s.identifier == 'B_Vector').links[0].from_node
        assert normal.type == 'NORMAL_MAP' and normal.inputs['Color'].is_linked
    path = str(folder / 'normals.blend')
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
    assert publish(disconnect=True) == {'FINISHED'}
    assert not outputs() and shader().inputs['Normal'].links[0].from_node.name == "Artist Normal"
    assert not shader().inputs['Coat Normal'].is_linked
    assert not any(n.get(tag) for n in material().node_tree.nodes)
    print("PASS normal map, height ordering, geometry fallback and normal link restoration")


def optional_outputs(folder):
    from bl_operators.material_channels import SOCKETS

    bpy.ops.wm.read_factory_settings()
    mat = material()
    tree = mat.node_tree
    original = tree.nodes.new("ShaderNodeValue")
    original.name = "Artist IOR"
    tree.links.new(original.outputs[0], shader().inputs['IOR'])
    shader().inputs['Emission Color'].default_value = (.31, .12, .75, 1)
    stack = mat.native_paint
    stack.initialize(resolution=32)
    layer = stack.add('LAYER')
    layer.fill, layer.opacity = True, .5
    stack.add('CHANNEL', role='color', parent_uid=layer.uid)
    shader().inputs['Thin Wall'].default_value = True
    shader().inputs['Subsurface Radius'].default_value = (.31, .51, .77)
    roles = {role: socket for role, socket in SOCKETS.items()
             if role not in {'normal', 'coat_normal'}}
    for role, socket in roles.items():
        channel = stack.add('CHANNEL', role=role, parent_uid=layer.uid)
        channel.value, channel.opacity = (2, .4, .7, 1), .5
        binding = stack.add('EFFECT', role='OUTPUT.' + role, parent_uid=layer.uid)
        binding.value = (1, 1, 1, 1)
        binding.shader_output = True
        assert next(s for s in shader().inputs if s.name == socket).type in {'VALUE', 'RGBA', 'VECTOR', 'BOOLEAN'}, socket
    assert publish(live=True) == {'FINISHED'}
    assert set(outputs()) == {1, 2, 3} | set(range(5, 5 + len(roles)))
    for socket in roles.values():
        mix = next(s for s in shader().inputs if s.name == socket).links[0].from_node
        image = mix.inputs[0].links[0].from_node.image
        expected = (.5, .1, .175, .25) if mix.data_type == 'RGBA' else (2, 2, 2, .25)
        if mix.data_type == 'VECTOR':
            expected = (2, .4, .7, .25)
        np.testing.assert_allclose(image.pixels[:4], expected, atol=1e-6, err_msg=socket)
    np.testing.assert_allclose(evaluate('ior')[0, 0], (1.25, 1.25, 1.25, 1))
    next(i for i in stack.entries if i.role == 'OUTPUT.ior').shader_output = False
    assert publish(live=True) == {'FINISHED'}
    assert outputs()[16].pixels[3] == 0
    radius = shader().inputs['Subsurface Radius'].links[0].from_node
    next(s for s in radius.inputs if s.identifier == 'A_Vector').default_value = (.42, .62, .99)
    thin = shader().inputs['Thin Wall'].links[0].from_node
    base = next(s for s in thin.inputs if s.identifier == 'A_Float')
    assert base.default_value == 1
    base.default_value = .25
    try:
        publish(disconnect=True)
    except RuntimeError as err:
        assert 'Thin Wall' in str(err)
    else:
        raise AssertionError('Lost fractional Boolean base')
    base.default_value = 0
    path = str(folder / 'optional.blend')
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
    assert publish(disconnect=True) == {'FINISHED'}
    assert not outputs() and shader().inputs['IOR'].links[0].from_node.name == "Artist IOR"
    np.testing.assert_allclose(shader().inputs['Emission Color'].default_value[:], (.31, .12, .75, 1))
    assert not shader().inputs['Thin Wall'].default_value
    np.testing.assert_allclose(shader().inputs['Subsurface Radius'].default_value[:], (.42, .62, .99))
    print("PASS optional shader routing, independent export defaults, sparse tags and artist restoration")


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        test(Path(tmp))
        tiled(Path(tmp))
        height_output(Path(tmp))
        animation(Path(tmp))
        defaults(Path(tmp))
        instances(Path(tmp))
        optional_outputs(Path(tmp))
        normal_outputs(Path(tmp))
