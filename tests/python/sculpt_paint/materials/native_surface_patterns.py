# SPDX-License-Identifier: GPL-2.0-or-later
"""Native shader-free channel signals compared to independent Cycles emission bakes."""
from pathlib import Path
import sys
from types import SimpleNamespace

import bpy
import numpy as np
from bl_operators import surface_patterns

sys.path.insert(0, str(Path(__file__).parent))
from native_eval import evaluate

KINDS = ('NOISE', 'FBM', 'RIDGED', 'GRAIN', 'WRINKLE', 'WHITE', 'VORONOI', 'CELLS',
         'VEINS', 'CRACKS', 'WOOD', 'ROCK', 'BARK', 'PORES', 'FUR', 'STRANDS', 'CLUMPS',
         'FISH', 'REPTILE', 'HEX', 'IRREGULAR')


def check(kind):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_plane_add()
    obj = bpy.context.object
    mat = bpy.data.materials.new(kind)
    obj.data.materials.append(mat)
    mat.node_tree.nodes.clear()
    stack = mat.native_paint
    stack.initialize(resolution=32)
    layer = stack.add('LAYER')
    layer.fill = True
    channel = stack.add('CHANNEL', role='color', parent_uid=layer.uid)
    channel.value = (1, 1, 1, 1)
    source = stack.add('EFFECT', role='SURFACE.' + kind, parent_uid=layer.uid)
    source.value = (.293, 13, .32, 0)
    ref = stack.add('REFERENCE', role='color', parent_uid=layer.uid, source_uid=source.uid)
    ref.value = (0, 0, 0, 1)
    actual = evaluate('color')[..., 0]
    np.testing.assert_array_equal(evaluate('color', 7)[..., 0], actual)
    params = SimpleNamespace(kind=kind, mapping='UV', uv_map='', size=source.value[0],
                             seed=13, angle=source.value[2], image=None)
    group = surface_patterns.pattern_group(layer, params)
    # zbuf.cc bakes at (.501, .502). Explicitly sample texel centers in
    # the independent shader to remove the bake rasterizer's subpixel bias.
    uv = next(node for node in group.nodes if node.type == 'UVMAP').outputs[0]
    target = uv.links[0].to_socket
    lower = surface_patterns.operation(group, 'VectorMath', 'SNAP', uv, (1/32, 1/32, 1))
    center = surface_patterns.operation(group, 'VectorMath', 'ADD', lower, (1/64, 1/64, 0))
    group.links.new(center, target)
    image = bpy.data.images.new("Reference", 32, 32, alpha=True, float_buffer=True, is_data=True)
    surface_patterns.bake_signals(bpy.context, obj, layer, group, image)
    expected = np.array(image.pixels[::4]).reshape(32, 32)
    delta = np.abs(expected - actual)
    print("CYCLES", kind, delta.max(), delta.mean(), flush=True)
    assert np.ptp(actual) > .05
    source.value[1] = 67
    assert np.any(evaluate('color')[..., 0] != actual)
    return delta.max()


errors = {kind: check(kind) for kind in KINDS}
assert max(errors.values()) < 1e-5, errors
print("PASS live channel patterns, Cycles reference, editable seeds and block parity")


def mapped():
    stack = bpy.context.object.active_material.native_paint
    kind = next(item for item in stack.entries if item.role == 'SURFACE.IRREGULAR')
    kind.value = (.293, 13, .32, 0)
    original = evaluate('color')
    kind.value[3] = 3
    try:
        evaluate('color')
    except RuntimeError as err:
        assert 'binding' in str(err)
    else:
        raise AssertionError("Missing surface binding accepted")

    def bind(role, values):
        image = bpy.data.images.new(role, 32, 32, alpha=True, float_buffer=True, is_data=True)
        image.alpha_mode = 'CHANNEL_PACKED'
        image.pixels.foreach_set(values.ravel())
        stack.add('TARGET', role=role, parent_uid=kind.uid, image=image)
        return image

    y, x = np.indices((32, 32), dtype=np.float32)
    coords = np.stack(((x+.5)/32, (y+.5)/32, np.zeros_like(y), np.ones_like(y)), axis=-1)
    positions = bind('SURFACE_COORDS', coords)
    vectors = np.ones_like(coords)
    vectors[..., :3] = (0, 0, 1)
    normals = bind('SURFACE_NORMALS', vectors)
    np.testing.assert_array_equal(evaluate('color'), original)
    for mode in (1, 2):
        kind.value[3] = mode
        np.testing.assert_array_equal(evaluate('color'), original)
    kind.value[3] = 3
    frames = []
    for axis in np.eye(3):
        vectors[..., :3] = axis
        normals.pixels.foreach_set(vectors.ravel())
        normals.update()
        frames.append(evaluate('color'))
    vectors[..., :3] = (2, -3, 1)
    normals.pixels.foreach_set(vectors.ravel())
    normals.update()
    mixed = evaluate('color')
    np.testing.assert_allclose(mixed, (4*frames[0] + 9*frames[1] + frames[2])/14, atol=1e-6)
    vectors[..., :3] = (1, 0, 0)
    bind('SURFACE_FLOW', vectors)
    aligned = evaluate('color')
    assert np.any(aligned != mixed)
    vectors[..., :3] = (.45, 0, 0)
    bind('SURFACE_CONTROLS', vectors)
    assert np.any(evaluate('color') != aligned)
    coords[:16, :, 3] = 0
    positions.pixels.foreach_set(coords.ravel())
    positions.update()
    assert not np.any(evaluate('color')[:16, :, :3])
    print("PASS bound UV, object, signed triplanar blend, flow, scale and coverage")


mapped()


def migration(mapping, kind):
    sys.path.insert(0, str(Path(__file__).resolve().parents[4] / 'tools/painting'))
    import native_import
    from backend_corpus import maps
    bpy.ops.wm.read_factory_settings()
    obj = bpy.context.object
    mat = obj.active_material
    mat.paint_stack.resolution = 32
    assert bpy.ops.material.paint_stack_setup(editable=True) == {'FINISHED'}
    layer = mat.paint_stack.active
    layer.fill = True
    layer.color = (.4, .25, .6)
    layer.low_color = (.1, .05, .01)
    layer.lock_height = False
    layer.height = -.2
    layer.low_height = .3
    settings = layer.color_settings
    settings.pattern, settings.mapping = kind, mapping
    settings.size, settings.angle, settings.seed = .41, .32, 13
    settings.use_pattern_as_mask = False
    layer.height_settings.pattern_source = 'color'
    layer.height_settings.use_pattern_as_mask = True
    layer.height_settings.invert_pattern = True
    if mapping == 'UV':
        coords = obj.data.uv_layers.new(name="Offset")
        for vertex in coords.uv:
            vertex.vector.x -= 2
        obj.data.uv_layers.active_index = 0
        settings.uv_map = coords.name
    if kind == 'FUR':
        for name, value in (('scale', .22), ('density', .3), ('flow', (.3, -.8, .2))):
            attr = obj.data.attributes.new('gu_' + name + '_' + layer.uid,
                                           'FLOAT_VECTOR' if name == 'flow' else 'FLOAT', 'POINT')
            for item in attr.data:
                if name == 'flow':
                    item.vector = value
                else:
                    item.value = value
    bpy.context.view_layer.update()
    group = next(n.node_tree for n in mat.node_tree.nodes if n.get('paint_role') == 'uv_color_surface')
    size = group.nodes['Size'].outputs[0]
    old = size.default_value
    size.default_value = .77
    before = len(bpy.data.node_groups)
    assert any('edited' in error for error in native_import.issues(mat))
    assert len(bpy.data.node_groups) == before
    size.default_value = old
    expected = dict(maps(mat))
    copy = native_import.convert_copy(mat)
    obj.active_material = copy
    copy.node_tree.nodes.clear()
    for channel, reference in expected.items():
        result = evaluate(channel)
        if reference.shape[-1] == 2:
            result = result[..., (0, 3)]
        error = np.max(np.abs(result-reference))
        print("IMPORT", kind, mapping, channel, error, flush=True)
        np.testing.assert_allclose(result, reference, rtol=0, atol=1e-5)
    effect = next(e for e in copy.native_paint.entries if e.role == 'SURFACE.' + kind)
    first = evaluate('color')
    effect.value[0] = .217
    edited = evaluate('color')
    assert np.any(edited != first)
    effect.value[0] = .41
    np.testing.assert_array_equal(evaluate('color'), first)
    import tempfile
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / 'live.blend')
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
        np.testing.assert_array_equal(evaluate('color'), first)
        native = bpy.context.object.active_material.native_paint
        effect = next(e for e in native.entries if e.role == 'SURFACE.' + kind)
        effect.value[0] = .217
        np.testing.assert_array_equal(evaluate('color'), edited)


for mapping, kind in [('UV', 'WOOD'), ('OBJECT', 'NOISE'), ('TRIPLANAR', 'FUR')]:
    migration(mapping, kind)
print("PASS live source migration, signed UV, object, triplanar, artist controls and edited group rejection")


def whole_layer():
    import native_import
    from backend_corpus import maps
    bpy.ops.wm.read_factory_settings()
    obj = bpy.context.object
    mat = obj.active_material
    mat.paint_stack.resolution = 32
    assert bpy.ops.material.paint_stack_setup(editable=True) == {'FINISHED'}
    settings = bpy.context.scene.surface_pattern
    settings.kind, settings.mapping, settings.size = 'WOOD', 'OBJECT', .38
    assert bpy.ops.material.pattern_layer() == {'FINISHED'}
    layer = mat.paint_stack.active
    layer.opacity, layer.amount_color, layer.amount_height = .76, .32, .91
    layer.invert_height = True
    layer.lock_height = False
    layer.height = -.62
    control = obj.data.attributes.new('gu_mask_' + layer.uid, 'FLOAT', 'POINT')
    for i, vertex in enumerate(control.data):
        vertex.value = i / len(control.data)
    bpy.context.view_layer.update()
    for baked in (False, True):
        if baked:
            assert bpy.ops.material.pattern_bake() == {'FINISHED'}
        expected = dict(maps(mat))
        copy = native_import.convert_copy(mat, detach=True)
        obj.active_material = copy
        copy.node_tree.nodes.clear()
        for channel, reference in expected.items():
            result = evaluate(channel)
            if reference.shape[-1] == 2:
                result = result[..., (0, 3)]
            np.testing.assert_allclose(result, reference, rtol=0, atol=1e-5, err_msg=channel)
        ref = next(e for e in copy.native_paint.entries if e.role == 'local.color')
        ref.invert = True
        assert np.any(evaluate('color') != expected['color'])
        ref.invert = False
        if baked:
            image = copy.native_paint.entries[copy.native_paint.active_uid].image
            mask = next(e.image for e in copy.native_paint.entries if e.role == 'LOCAL_MASK')
            pixel = int(np.argmax(mask.pixels[3::4])) * 4 + 3
            image.pixels[pixel] = float(image.pixels[pixel] < .5)
            image.update()
        else:
            copy.native_paint.entries[ref.source_uid].value[0] = .19
        assert np.any(evaluate('color') != expected['color'])
        obj.active_material = mat
    print("PASS live and baked pattern layers, local mask, amount, inversion and editing")


whole_layer()


def image_signal():
    bpy.ops.wm.read_factory_settings()
    mat = bpy.context.object.active_material
    mat.node_tree.nodes.clear()
    stack = mat.native_paint
    stack.initialize(resolution=32)
    layer = stack.add('LAYER')
    layer.fill = True
    stack.add('CHANNEL', role='color', parent_uid=layer.uid).value = (1, 1, 1, 1)
    source = stack.add('EFFECT', role='SURFACE.IMAGE', parent_uid=layer.uid)
    source.value = (.25, 0, 0, 0)
    signal = bpy.data.images.new("Periodic ramp", 7, 3, alpha=True, float_buffer=True, is_data=True)
    pixels = np.random.default_rng(16).random((3, 7), dtype=np.float32)
    rgba = np.ones((3, 7, 4), dtype=np.float32)
    rgba[..., :3] = pixels[..., None]
    signal.pixels.foreach_set(rgba.ravel())
    signal.pack()
    stack.add('TARGET', role='PATTERN_IMAGE', image=signal, parent_uid=source.uid)
    stack.add('REFERENCE', role='color.mask', parent_uid=layer.uid, source_uid=source.uid)
    assert bpy.ops.paint.native_check_sources() == {'FINISHED'}
    y, x = np.indices((32, 32))
    u, v = (x+.5) * 7/8 - .5, (y+.5) * 3/8 - .5
    i, j = np.floor(u).astype(int), np.floor(v).astype(int)
    expected = sum(pixels[(j+b) % 3, (i+a) % 7] * (1-abs(u-i-a)) * (1-abs(v-j-b))
                   for a in range(2) for b in range(2))
    original = evaluate('color')
    np.testing.assert_allclose(original[..., 3], expected, atol=1e-6)
    np.testing.assert_array_equal(evaluate('color', 7), original)
    signal.pixels[0] = 1 - signal.pixels[0]
    signal.update()
    assert np.any(evaluate('color') != original)
    print("PASS 7 by 3 repeated image pattern, edited source and irregular blocks")


image_signal()


def image_migration():
    import native_import
    from backend_corpus import maps
    import tempfile
    bpy.ops.wm.read_factory_settings()
    obj = bpy.context.object
    mat = obj.active_material
    mat.paint_stack.resolution = 32
    assert bpy.ops.material.paint_stack_setup(editable=True) == {'FINISHED'}
    layer = mat.paint_stack.active
    layer.fill = True
    layer.color = (.8, .2, .4)
    image = bpy.data.images.new("Stamp", 11, 5, alpha=False, is_data=True)
    pixels = np.random.default_rng(216).random(55, dtype=np.float32)
    rgba = np.ones((55, 4), dtype=np.float32)
    rgba[:, :3] = pixels[:, None]
    image.pixels.foreach_set(rgba.ravel())
    image.update()
    settings = layer.color_settings
    settings.pattern = 'IMAGE'
    settings.image = image
    settings.mapping = 'TRIPLANAR'
    settings.size = .48
    settings.use_pattern_as_mask = True
    bpy.context.view_layer.update()
    assert list(native_import.issues(mat))
    image.pack()
    tree = next(n.node_tree for n in mat.node_tree.nodes if n.get('paint_role') == 'uv_color_surface')
    node = next(n for n in tree.nodes if n.type == 'TEX_IMAGE')
    node.extension = 'EXTEND'
    assert any('edited' in issue for issue in native_import.issues(mat))
    node.extension = 'REPEAT'
    expected = dict(maps(mat))['color']
    copy = native_import.convert_copy(mat, detach=True)
    obj.active_material = copy
    copy.node_tree.nodes.clear()
    stack = copy.native_paint
    source = next(e.image for e in stack.entries if e.role == 'PATTERN_IMAGE')
    original = next(e.image for e in stack.entries if e.role == 'PATTERN_REFERENCE')
    assert len({source, original, image}) == 3
    np.testing.assert_allclose(evaluate('color'), expected, atol=1e-5, rtol=0)
    source.pixels[:] = (0, 0, 0, 1) * 55
    source.update()
    assert not np.any(evaluate('color'))
    np.testing.assert_array_equal(original.pixels[:], image.pixels[:])
    source.pack()
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / 'image.blend')
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
        assert not np.any(evaluate('color'))
    print("PASS triplanar image migration, sampling preflight, edited pixels and reload")


image_migration()


def rebind():
    import tempfile
    bpy.ops.wm.read_factory_settings()
    obj = bpy.context.object
    mat = obj.active_material
    mesh = bpy.data.meshes.new("Binding")
    mesh.from_pydata([(-1, -1, .2), (2, -1, .2), (2, 1, .2), (-1, 1, .2)], [], [(0, 1, 2, 3)])
    mesh.materials.append(mat)
    obj.data = mesh
    uv = mesh.uv_layers.new()
    for corner, point in zip(uv.uv, ((0, 0), (3, 0), (3, 1), (0, 1))):
        corner.vector = point
    stack = mat.native_paint
    stack.initialize(resolution=32)
    layer = stack.add('LAYER')
    layer.fill = True
    channel = stack.add('CHANNEL', role='color', parent_uid=layer.uid)
    channel.value = (1, 1, 1, 1)
    image = bpy.data.images.new("Tiles", 32, 32, tiled=True, alpha=True)
    image.filepath_raw = "//Binding.<UDIM>.png"
    with bpy.context.temp_override(edit_image=image):
        bpy.ops.image.tile_add(number=1003, width=32, height=32, fill=True, alpha=True)
    for tile in image.tiles:
        tile.pixels[:4] = (1, 1, 1, 1)
    image.update()
    image.pack()
    stack.add('TARGET', image=image, parent_uid=channel.uid)
    op = bpy.ops.paint.native_layer
    assert op(action='PATTERN', uid=layer.uid, channel='color', effect='SURFACE.WOOD') == {'FINISHED'}
    source = next(item for item in stack.entries if item.role == 'SURFACE.WOOD')
    bind = dict(action='BIND_SURFACE', uid=source.uid)
    assert op(**bind, mapping='OBJECT') == {'FINISHED'}
    target = next(item for item in stack.entries if item.role == 'SURFACE_COORDS')
    assert [t.number for t in target.image.tiles] == [1001, 1003]
    for i, tile in enumerate(target.image.tiles):
        np.testing.assert_allclose(tile.pixels[:4], (-1+2*i+1/64, -1+1/32, .2, 1), atol=1e-6)
    result = evaluate('color')
    assert np.ptp(result[..., 0]) > .01
    before = len(bpy.data.images)
    for vertex in mesh.vertices:
        vertex.co.z += .45
    mesh.update()
    assert op(**bind, mapping='OBJECT') == {'FINISHED'}
    assert np.any(evaluate('color') != result)
    assert len(bpy.data.images) == before
    assert op(**bind, mapping='TRIPLANAR') == {'FINISHED'}
    normal = next(item for item in stack.entries if item.role == 'SURFACE_NORMALS')
    np.testing.assert_allclose(normal.image.tiles[1].pixels[:4], (0, 0, 1, 1), atol=1e-6)
    saved = {n: evaluate('color', tile=n) for n in (1001, 1003)}
    before = set(bpy.data.images)
    mesh.uv_layers.remove(uv)
    mesh.update()
    bpy.context.view_layer.update()
    assert len(mesh.uv_layers) == 0
    try:
        op(**bind, mapping='OBJECT')
    except RuntimeError as err:
        assert 'UV' in str(err)
    else:
        raise AssertionError("Rebound without UVs")
    assert set(bpy.data.images) == before and source.value[3] == 3
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / 'binding.blend')
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
        for n, data in saved.items():
            np.testing.assert_array_equal(evaluate('color', tile=n), data)
    print("PASS object and triplanar rebinding, deformation, sparse tiles, rollback and reload")


rebind()
