# SPDX-License-Identifier: GPL-2.0-or-later
"""Images as fills, channel values, masks and patterns, with their placement on the model."""
from pathlib import Path
import sys
import tempfile

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from native_eval import evaluate
from bl_operators.paint_images import bindings, choices, image_entry

SIZE = 64


def linear(values):
    return np.where(values <= .04045, values/12.92, ((values+.055)/1.055)**2.4)


def stack():
    return bpy.context.object.active_material.native_paint


def begin(tiles="1001", resolution=SIZE):
    bpy.ops.wm.read_factory_settings()
    assert bpy.ops.material.native_start(resolution=resolution, tiles=tiles) == {'FINISHED'}


def picture(folder, name, rgba):
    """Write a PNG of the given pixels, first row at the bottom."""
    height, width = rgba.shape[:2]
    image = bpy.data.images.new(name, width, height, alpha=True)
    image.pixels.foreach_set(rgba.astype(np.float32).ravel())
    image.filepath_raw = str(Path(folder) / (name + ".png"))
    image.file_format = 'PNG'
    image.save()
    path = image.filepath_raw
    bpy.data.images.remove(image)
    return path


def noise(seed, *, alpha=False):
    rng = np.random.default_rng(seed)
    rgba = np.ones((SIZE, SIZE, 4))
    rgba[..., :3] = np.round(rng.random((SIZE, SIZE, 3))*255)/255
    if alpha:
        rgba[..., 3] = np.round(rng.random((SIZE, SIZE))*255)/255
    return rgba


def add(path, target='LAYER', uid="", channel="color", **settings):
    known = {e.uid for e in stack().entries}
    result = bpy.ops.material.native_image(filepath=path, target=target, uid=uid, channel=channel, **settings)
    return result, [e for e in stack().entries if e.uid not in known]


def fills(folder):
    begin()
    images = len(bpy.data.images)
    rgba = noise(1)
    path = picture(folder, "Wood", rgba)
    result, new = add(path)
    assert result == {'FINISHED'} and len(bpy.data.images) == images+1
    layer = next(e for e in new if e.kind == 'LAYER')
    assert layer.name == "Wood" and layer.fill
    effect = next(e for e in new if e.role == 'color.UV_FILL')
    texture = image_entry(stack(), effect)
    assert texture.image.packed_file and texture.image.users == 1
    np.testing.assert_allclose(evaluate('color')[..., :3], linear(rgba[..., :3]), atol=2e-3)
    # The live material shows the same pixels.
    live = bpy.data.images["Base Color"]
    np.testing.assert_allclose(np.array(live.pixels[:]).reshape(SIZE, SIZE, 4), evaluate('color'), atol=1e-5)

    # A value channel reads the brightness of raw values.
    gray = noise(2)
    gray[..., 1:3] = gray[..., :1]
    path = picture(folder, "Gloss", gray)
    assert add(path, 'CHANNEL', layer.uid, 'roughness')[0] == {'FINISHED'}
    np.testing.assert_allclose(evaluate('roughness')[..., 0], gray[..., 0], atol=2e-3)
    before = evaluate('roughness')
    assert add(path, 'CHANNEL', layer.uid, 'roughness')[0] == {'CANCELLED'}
    np.testing.assert_array_equal(evaluate('roughness'), before)

    # Replacing the image keeps its settings.
    uid = effect.uid
    effect.value = (2, 2, 0, 0)
    texture.value[1] = 1
    other = noise(3)
    assert bpy.ops.material.native_image(filepath=picture(folder, "Stone", other), target='REPLACE',
                                         uid=uid) == {'FINISHED'}
    effect = stack().entries[uid]
    assert tuple(effect.value) == (2, 2, 0, 0) and image_entry(stack(), effect).value[1] == 1
    assert image_entry(stack(), effect).image.name == "Stone" and "Wood" not in bpy.data.images
    effect.value = (1, 1, 0, 0)
    np.testing.assert_allclose(evaluate('color')[..., :3], linear(other[..., :3]), atol=2e-3)

    # An image that is already in the file stays as it is.
    shared = bpy.data.images.load(path)
    shared.use_fake_user = True
    assert shared in choices(stack()) and bpy.data.images["Base Color"] not in choices(stack())
    assert not any(e.image in choices(stack()) for e in stack().entries if e.image and e.role != 'UV_TEXTURE')
    space = shared.colorspace_settings.name
    assert bpy.ops.material.native_image(image=shared.session_uid, target='CHANNEL', uid=layer.uid,
                                         channel='metallic') == {'FINISHED'}
    assert shared.colorspace_settings.name == space and not shared.packed_file
    np.testing.assert_allclose(evaluate('metallic')[..., 0], gray[..., 0], atol=2e-3)
    saved = {role: evaluate(role) for role in ('color', 'roughness', 'metallic')}
    path = str(Path(folder) / "fills.blend")
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
    for name in ("Wood", "Gloss", "Stone"):
        (Path(folder) / (name + ".png")).unlink()
    assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False) == {'FINISHED'}
    for role, values in saved.items():
        np.testing.assert_array_equal(evaluate(role), values, err_msg=role)
    print("PASS image layers, values, replacement, shared images and reopening without the files", flush=True)


def masks(folder):
    begin()
    layer = next(e for e in add(picture(folder, "Base", noise(4)))[1] if e.kind == 'LAYER').uid
    # Transparency wins over brightness, so a cut-out image masks itself.
    cutout = noise(5, alpha=True)
    path = picture(folder, "Cutout", cutout)
    result, new = add(path, 'MASK', layer)
    assert result == {'FINISHED'}
    np.testing.assert_allclose(evaluate('color')[..., 3], cutout[..., 3], atol=3e-3)
    bpy.ops.paint.native_layer(action='REMOVE_EFFECT', uid=next(e.uid for e in new if e.kind == 'EFFECT'))
    assert np.all(evaluate('color')[..., 3] == 1)

    gray = noise(6)
    gray[..., 1:3] = gray[..., :1]
    path = picture(folder, "Dirt", gray)
    assert add(path, 'PATTERN', layer)[0] == {'CANCELLED'}
    for target in ('PATTERN_MASK', 'PATTERN'):
        if target == 'PATTERN':
            bpy.ops.paint.native_layer(action='FILL', name="Plain", color=(.8, .4, .2, 1))
            layer = [e.uid for e in stack().entries if e.kind == 'LAYER'][-1]
        result, new = add(path, target, layer)
        assert result == {'FINISHED'}, target
        effect, link = (next(e for e in new if e.kind == kind) for kind in ('EFFECT', 'REFERENCE'))
        values = evaluate('color')
        if target == 'PATTERN_MASK':
            np.testing.assert_allclose(values[..., 3], gray[..., 0], atol=3e-3)
        else:
            np.testing.assert_allclose(values[..., 0], gray[..., 0]*.8, atol=3e-3)
            link.value = (.8, .4, .2, 0)
            np.testing.assert_allclose(evaluate('color')[..., 0], .8, atol=1e-5)
            link.value = (0, 0, 0, 0)
        effect.value[0] = .5
        assert np.any(evaluate('color') != values)
        # A pattern keeps its link when the image changes.
        uid = effect.uid
        assert bpy.ops.material.native_image(filepath=picture(folder, "Rust", noise(7)), target='REPLACE',
                                             uid=uid) == {'FINISHED'}
        assert image_entry(stack(), stack().entries[uid]).image.name.startswith("Rust")
        bpy.ops.paint.native_layer(action='REMOVE_EFFECT', uid=next(e.uid for e in stack().entries
                                                                   if e.source_uid == uid))
        bpy.ops.paint.native_layer(action='REMOVE_EFFECT', uid=uid)
    print("PASS image masks, transparency and grayscale patterns", flush=True)


def placement(folder):
    begin(resolution=128)
    obj = bpy.context.object
    # The left half of the image is black and the right half is white.
    rgba = np.ones((SIZE, SIZE, 4))
    rgba[:, :SIZE//2, :3] = 0
    effect = next(e for e in add(picture(folder, "Halves", rgba))[1] if e.role == 'color.UV_FILL').uid
    flat = evaluate('color')

    from bl_operators.paint_maps import rasterize
    mesh = obj.data
    mesh.calc_loop_triangles()
    position = rasterize(mesh, {0}, 128, 'POSITION')
    normal = rasterize(mesh, {0}, 128, 'NORMAL')[..., :3]*2 - 1
    solid = position[..., 3] > 0
    x = position[..., 0]*2 - 1
    images = len(bpy.data.images)
    assert bpy.ops.material.native_image_mapping(uid=effect, mapping='OBJECT') == {'FINISHED'}
    assert len(bpy.data.images) == images+1
    values = evaluate('color')[..., 0]
    clear = solid & (abs(x) > .1) & (abs(x) < .9)
    np.testing.assert_allclose(values[clear], x[clear] > 0, atol=1e-3)
    assert bpy.ops.material.native_image_mapping(uid=effect, mapping='TRIPLANAR') == {'FINISHED'}
    assert len(bpy.data.images) == images+2
    values = evaluate('color')[..., 0]
    front = clear & (abs(normal[..., 1]) > .99)
    assert front.any()
    np.testing.assert_allclose(values[front], x[front] > 0, atol=1e-3)
    coords = next(e for e in stack().entries if e.role == 'PROJECTION_COORDS')
    assert abs(coords.value[0] - 2) < 1e-5
    coords.value[0] = .5
    assert np.any(evaluate('color')[..., 0] != values)
    # Changing the mapping keeps the size, and going back to UV leaves nothing behind.
    assert bpy.ops.material.native_image_mapping(uid=effect, mapping='OBJECT') == {'FINISHED'}
    coords = next(e for e in stack().entries if e.role == 'PROJECTION_COORDS')
    assert coords.value[0] == .5 and not any(e.role == 'PROJECTION_NORMALS' for e in stack().entries)
    assert bpy.ops.material.native_image_mapping(uid=effect, mapping='UV') == {'FINISHED'}
    assert len(bpy.data.images) == images
    np.testing.assert_array_equal(evaluate('color'), flat)

    texture = image_entry(stack(), stack().entries[effect])
    texture.rotation = np.pi/2
    assert abs(texture.value[0] - np.pi/2) < 1e-6
    np.testing.assert_allclose(evaluate('color')[..., 0], flat[..., 0].T, atol=1e-3)
    texture.rotation = 0
    stack().entries[effect].value = (2, 1, 0, 0)
    rows = {}
    for extend in ('REPEAT', 'MIRROR', 'CLAMP'):
        assert bpy.ops.material.native_image_mapping(uid=effect, extend=extend) == {'FINISHED'}
        rows[extend] = evaluate('color')[64, :, 0].copy()
    for row in rows.values():
        assert row[40] == 0 and row[88] == 1
    assert rows['REPEAT'][16] == 1 and rows['CLAMP'][16] == 0 and rows['MIRROR'][16] == 0
    assert rows['REPEAT'][112] == 0 and rows['CLAMP'][112] == 1 and rows['MIRROR'][112] == 1
    print("PASS placement by UV, from above and box, with size, rotation and borders", flush=True)


def tiles(folder):
    """Projected images and patterns cover tiles that are added later."""
    bpy.ops.wm.read_factory_settings()
    uv = bpy.context.object.data.uv_layers.active.uv
    for loop in range(12, 24):
        uv[loop].vector.x += 1
    assert bpy.ops.material.native_start(resolution=SIZE, tiles="1001") == {'FINISHED'}
    result, new = add(picture(folder, "Ground", noise(8)))
    effect = next(e for e in new if e.role == 'color.UV_FILL').uid
    layer = next(e for e in new if e.kind == 'LAYER').uid
    assert bpy.ops.material.native_image_mapping(uid=effect, mapping='TRIPLANAR') == {'FINISHED'}
    bpy.ops.paint.native_layer(action='PATTERN', uid=layer, channel='color', effect='SURFACE.NOISE', pattern_mask=True)
    pattern = next(e for e in stack().entries if e.role == 'SURFACE.NOISE').uid
    bpy.ops.paint.native_layer(action='BIND_SURFACE', uid=pattern, mapping='OBJECT')
    assert dict(bindings(stack())) == {effect: 'TRIPLANAR', pattern: 'OBJECT'}
    first = evaluate('color')
    assert bpy.ops.material.native_tiles(tiles="1002") == {'FINISHED'}
    np.testing.assert_allclose(evaluate('color'), first, atol=1e-6)
    second = evaluate('color', tile=1002)
    assert second[..., 3].max() > .2 and second[..., :3].std() > .02
    print("PASS projected images and patterns on added tiles", flush=True)


def refuse(folder):
    begin()
    layer = next(e for e in add(picture(folder, "Base", noise(9)))[1] if e.kind == 'LAYER')
    layer_uid = layer.uid
    before, count, entries = evaluate('color'), len(bpy.data.images), len(stack().entries)
    good = picture(folder, "Good", noise(10))
    for path, settings in ((str(Path(folder) / "missing.png"), {}), ("", {}),
                           (good, dict(target='MASK', uid="nothing")),
                           (good, dict(target='CHANNEL', uid=layer.uid, channel='tangent_normal')),
                           (good, dict(target='CHANNEL', uid=layer.uid, channel='unknown'))):
        assert add(path, **settings)[0] == {'CANCELLED'}, (path, settings)
        assert len(stack().entries) == entries and len(bpy.data.images) == count
    tiled = bpy.data.images.new("Tiled", 8, 8, tiled=True)
    assert add("", image=tiled.session_uid)[0] == {'CANCELLED'}
    bpy.data.images.remove(tiled)
    assert len(stack().entries) == entries and len(bpy.data.images) == count
    layer = stack().entries[layer_uid]
    layer.locked = True
    assert add(good, 'MASK', layer.uid)[0] == {'CANCELLED'}
    layer.locked = False
    np.testing.assert_array_equal(evaluate('color'), before)
    bpy.ops.ed.undo_push(message="Before")
    assert add(good, 'MASK', layer.uid)[0] == {'FINISHED'}
    bpy.ops.ed.undo_push(message="Mask")
    after = evaluate('color')
    assert np.any(after != before)
    assert bpy.ops.ed.undo() == {'FINISHED'}
    np.testing.assert_array_equal(evaluate('color'), before)
    assert bpy.ops.ed.redo() == {'FINISHED'}
    np.testing.assert_array_equal(evaluate('color'), after)
    print("PASS refuse unreadable images and locked layers, undo and redo", flush=True)


def broken(folder):
    """Damaged files. Runs as its own test, as the logged read error would end the others."""
    begin()
    layer = next(e for e in add(picture(folder, "Base", noise(9)))[1] if e.kind == 'LAYER').uid
    before, count = evaluate('color'), len(bpy.data.images)
    entries = [(e.uid, e.parent_uid, e.image) for e in stack().entries]
    good = Path(picture(folder, "Good", noise(10)))
    cut = Path(folder) / "cut.png"
    cut.write_bytes(good.read_bytes()[:60])
    garbage = Path(folder) / "garbage.png"
    garbage.write_bytes(b"not an image")
    empty = Path(folder) / "empty.png"
    empty.write_bytes(b"")
    for path in (garbage, empty, cut):
        for target in ('LAYER', 'MASK', 'CHANNEL', 'PATTERN'):
            uid = "" if target == 'LAYER' else layer
            result = add(str(path), target, uid)[0]
            assert result == {'CANCELLED'}, (path.name, target, result)
            assert [(e.uid, e.parent_uid, e.image) for e in stack().entries] == entries
            assert len(bpy.data.images) == count and stack().is_valid
    image = bpy.data.images.load(str(garbage))
    assert add("", image=image.session_uid)[0] == {'CANCELLED'}
    assert image.name in bpy.data.images
    np.testing.assert_array_equal(evaluate('color'), before)
    assert add(str(good), 'MASK', layer)[0] == {'FINISHED'}
    print("PASS refuse damaged images and keep the layers", flush=True)


if __name__ == '__main__':
    chosen = sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else ()
    for check in (fills, masks, placement, tiles, refuse, broken):
        if check.__name__ in chosen or (not chosen and check != broken):
            with tempfile.TemporaryDirectory() as directory:
                check(directory)
