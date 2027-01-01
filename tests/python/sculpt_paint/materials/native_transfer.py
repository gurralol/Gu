# SPDX-License-Identifier: GPL-2.0-or-later
"""Change resolution and move paint to other UVs or meshes on a copy, without losing the original."""
from pathlib import Path
import sys
import tempfile

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from native_tiles import strip
from bl_operators.material_workspace import stack_tiles

SIZE = 256


def images(mat):
    """Canvases by entry, in a stable order."""
    return [e.image for e in mat.native_paint.entries if e.image]


def data(image, tile=1001):
    found = next(t for t in image.tiles if t.number == tile) if image.source == 'TILED' else image
    size = found.size[0]
    return np.array(found.pixels[:], np.float32).reshape(size, size, 4)


def every(mat):
    return [{t.number: np.array(t.pixels[:]) for t in image.tiles} for image in images(mat)]


def same(first, second):
    return len(first) == len(second) and all(
        a.keys() == b.keys() and all(np.array_equal(a[k], b[k]) for k in a) for a, b in zip(first, second))


def pattern(u, v):
    """Smooth color without symmetry, so that a flip or a turn is noticed."""
    return np.stack([.1+.7*u, .1+.7*v, .5+.3*np.sin(4*u+2*v), np.ones_like(u)], -1)


def fill(image):
    """Paint every tile with a smooth pattern that depends on the whole UV position."""
    for tile in image.tiles:
        size = tile.size[0]
        number = tile.number - 1001 if image.source == 'TILED' else 0
        v, u = (np.mgrid[:size, :size]+.5)/size
        tile.pixels.foreach_set(pattern((u+number % 10)/2, v).astype(np.float32).ravel())
    image.update()
    image.pack()


def scene(offsets=((0, 0),), **settings):
    """Painted quads in a row, each on its own tile, with a mask."""
    obj = strip(offsets, **settings)
    obj.select_set(True)
    assert bpy.ops.material.native_start(resolution=SIZE) == {'FINISHED'}
    mat = obj.active_material
    for image in images(mat):
        fill(image)
    layer = next(e for e in mat.native_paint.entries if e.kind == 'LAYER')
    assert bpy.ops.paint.native_layer(action='MASK', uid=layer.uid, name='Mask') == {'FINISHED'}
    bpy.ops.ed.undo_push(message="Painted")
    return obj, mat


def color(mat):
    return next(e.image for e in mat.native_paint.entries if e.kind == 'TARGET')


def surface(obj, mat, uv_map=None, inset=.12, count=9, slot=None):
    """Color at even points of each face, read through its UVs."""
    mesh = obj.data
    layer = mesh.uv_layers[uv_map] if uv_map else mesh.uv_layers.active
    image = color(mat)
    result = []
    for face in mesh.polygons:
        if slot is not None and face.material_index != slot:
            continue
        uv = np.array([layer.uv[i].vector for i in face.loop_indices])
        points = np.array([mesh.vertices[mesh.loops[i].vertex_index].co for i in face.loop_indices])
        for s in np.linspace(inset, 1-inset, count):
            for t in np.linspace(inset, 1-inset, count):
                weights = np.array([(1-s)*(1-t), s*(1-t), s*t, (1-s)*t])
                u, v = weights @ uv
                tile = 1001+int(u)+10*int(v)
                pixels = data(image, tile)
                size = len(pixels)
                result.append((*(weights @ points), *pixels[int(v % 1*size), int(u % 1*size)]))
    return np.array(result)


def resize():
    obj, mat = scene(((0, 0), (1, 0)))
    before, original = every(mat), color(mat)
    name = mat.name
    other = bpy.data.objects.new("Other", bpy.data.meshes.new("Other"))
    other.data.materials.append(mat)
    assert bpy.ops.material.paint_resolution(size='512') == {'FINISHED'}
    new = obj.active_material
    assert new != mat and new.name == name and mat.name == f"{name} {SIZE} px" and mat.use_fake_user
    assert other.data.materials[0] == new
    assert same(every(mat), before) and color(mat) == original, "The original changed"
    assert new.native_paint.resolution == 512 and new.native_paint.is_valid
    assert all(list(t.size) == [512, 512] for image in images(new) for t in image.tiles)
    for tile in (1001, 1002):
        big, small = data(color(new), tile), data(original, tile)
        means = big.reshape(256, 2, 256, 2, 4).mean((1, 3))
        assert np.abs(means-small)[2:-2, 2:-2].max() < .01
    # An untouched mask still reveals everything.
    mask = next(e.image for e in new.native_paint.entries if e.kind == 'MASK')
    assert data(mask).min() == 1
    # Shrinking averages.
    assert bpy.ops.material.paint_resolution(size='256') == {'FINISHED'}
    back = obj.active_material
    for tile in (1001, 1002):
        assert np.abs(data(color(back), tile)-data(original, tile)).max() < .01
    # The same size changes nothing.
    count = len(bpy.data.images), len(bpy.data.materials)
    try:
        assert bpy.ops.material.paint_resolution(size='256') == {'CANCELLED'}
    except RuntimeError:
        pass
    assert count == (len(bpy.data.images), len(bpy.data.materials)) and obj.active_material == back
    outputs = [n.image for n in back.node_tree.nodes if n.type == 'TEX_IMAGE' and n.image]
    assert outputs and all(list(image.size) == [256, 256] for image in outputs)
    print("PASS resolution on a copy", flush=True)


def undo():
    obj, mat = scene()
    before, name = every(mat), mat.name
    bpy.ops.material.paint_resolution(size='512')
    bpy.ops.ed.undo_push(message="Resized")
    bpy.ops.ed.undo()
    mat = bpy.data.objects["Strip"].active_material
    assert mat.name == name and mat.native_paint.resolution == SIZE and same(every(mat), before)
    with tempfile.TemporaryDirectory() as folder:
        bpy.ops.material.paint_resolution(size='512')
        after = every(bpy.data.objects["Strip"].active_material)
        path = str(Path(folder) / "resized.blend")
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
    assert same(every(bpy.data.materials[name]), after)
    assert same(every(bpy.data.materials[f"{name} {SIZE} px"]), before), "The original is not in the saved file"
    print("PASS undo, saving and reopening", flush=True)


def outputs():
    """Undo brings back what the model shows, not only the paint. Commands store outputs, brush strokes do not."""
    from native_scalar import activate, editor, paint, samples
    from native_eval import evaluate
    obj, mat = scene()
    obj.active_material.native_paint.select(next(
        e.uid for e in mat.native_paint.entries if e.kind == 'TARGET' and e.image == color(mat)))
    if not mat.get("_gu_native_live_v1"):
        assert bpy.ops.paint.native_publish(live=True) == {'FINISHED'}
    bpy.ops.ed.undo_push(message="Shown")

    def shown():
        mat = bpy.data.objects["Strip"].active_material
        nodes = [n for n in mat.node_tree.nodes if n.type == 'TEX_IMAGE' and n.image and n.image.name.startswith("Base Color")]
        assert len(nodes) == 1
        return data(nodes[0].image)
    empty = shown()
    ctx = editor(False)
    with bpy.context.temp_override(screen=ctx["screen"]):
        brush = activate(ctx, 'Gouache')
        brush.use_unified_color = False
        brush.color = (1, 0, 0)
        bpy.context.tool_settings.image_paint.unified_paint_settings.color = brush.color
        bpy.ops.ed.undo_push(message="Brush")
        region = ctx["region"]
        paint(ctx, samples(lambda x, y: region.view2d.view_to_region(x, y, clip=False), 'line', 96))
    painted = shown()
    assert np.abs(painted-empty).max() > .1, "The stroke is not visible"
    for change in (lambda: bpy.ops.paint.native_layer(action='SNAPSHOT', name="Safe"),
                   lambda: bpy.ops.material.paint_resolution(size='512')):
        assert change() == {'FINISHED'}
        after = shown()
        bpy.ops.ed.undo_push(message="Changed")
        for _ in range(2):
            assert bpy.ops.ed.undo() == {'FINISHED'}
            np.testing.assert_allclose(shown(), painted, atol=1e-5)
            assert bpy.ops.ed.redo() == {'FINISHED'}
            np.testing.assert_allclose(shown(), after, atol=1e-5)
        assert bpy.ops.ed.undo() == {'FINISHED'}
    evaluate('color')
    print("PASS undo shows the right paint", flush=True)


def records():
    """Strokes stored as dabs are drawn again at the new size and can still be edited."""
    obj, mat = scene()
    stack = mat.native_paint
    target = next(e for e in stack.entries if e.kind == 'TARGET')
    stack.select(target.uid)
    dabs = [(.3+.02*i, .5) for i in range(20)]
    stroke = [dict(name="", location=(0, 0, 0), mouse=(u, v), mouse_event=(0, 0), pressure=1, size=12,
                   x_tilt=0, y_tilt=0, time=0, is_start=not i) for i, (u, v) in enumerate(dabs)]
    assert bpy.ops.paint.native_record(action='DRAW', stroke=stroke, color=(1, 0, 0)) == {'FINISHED'}
    assert bpy.ops.material.paint_resolution(size='512') == {'FINISHED'}
    stack = obj.active_material.native_paint
    image = color(obj.active_material)
    assert '_gu_native_dabs' in image
    assert bpy.ops.paint.native_record(action='VERIFY', material=obj.active_material.name,
                                       uid=stack.active_uid) == {'FINISHED'}
    assert np.allclose(data(image)[256, 256, :3], (1, 0, 0), atol=.01)
    print("PASS recorded strokes at a new size", flush=True)


def turned(obj):
    """A second UV map: turned by 90 degrees, smaller and on other tiles."""
    old = obj.data.uv_layers.active
    new = obj.data.uv_layers.new(name="New", do_init=True)
    for face in obj.data.polygons:
        for i in face.loop_indices:
            u, v = old.uv[i].vector
            tile = int(np.floor(u))
            new.uv[i].vector = (1-tile)+.15+.7*(1-v), .15+.7*(u-tile)
    old.active = old.active_render = True


def uvs():
    obj, mat = scene(((0, 0), (1, 0)))
    turned(obj)
    expected, before = surface(obj, mat), every(mat)
    old = obj.data.uv_layers.active.name
    assert bpy.ops.material.paint_transfer(mode='UV', uv_map="New") == {'FINISHED'}
    new = obj.active_material
    assert new != mat and obj.data.uv_layers.active.name == "New" and obj.data.uv_layers["New"].active_render
    assert np.abs(surface(obj, new)-expected).max() < .02
    assert same(every(mat), before) and mat.use_fake_user and np.array_equal(surface(obj, mat, old), expected)
    assert not any("missed" in image for image in bpy.data.images)
    # The island starts at .15 + .7 * .1. The four texels beside it repeat its border, and no more.
    edge, column = int(.22*SIZE), data(color(new), 1001)[:, SIZE//2]
    assert (column[edge-4:edge, 3] == 1).all() and not column[:edge-4].any()
    assert np.abs(column[edge-4:edge]-column[edge]).max() < .01
    print("PASS another UV map", flush=True)


def layered():
    """Groups, smart layers, other channels and placed images survive all three changes."""
    from native_eval import evaluate
    obj, mat = scene(((0, 0), (1, 0)))
    second = bpy.data.materials.new("Second")
    obj.data.materials.append(second)
    obj.data.polygons[1].material_index = 1
    obj.active_material_index = 1
    assert bpy.ops.material.native_start(resolution=SIZE) == {'FINISHED'}
    for image in images(second):
        fill(image)
    obj.active_material_index = 0
    stack = mat.native_paint
    assert bpy.ops.material.smart_material(kind='offline-smart-003') == {'FINISHED'}
    layer = next(e for e in stack.entries if e.kind == 'LAYER' and e.name == 'Paint')
    stack.select(layer.uid)
    assert bpy.ops.material.smart_mask(kind='WEAR') == {'FINISHED'}
    assert bpy.ops.paint.native_layer(action='CANVAS', uid=layer.uid, channel='height', name='Height') == {'FINISHED'}
    turned(obj)

    def facts(material):
        return [(e.kind, e.name, e.role, e.opacity, e.hidden, tuple(e.value)) for e in material.native_paint.entries]
    for change in (lambda: bpy.ops.material.paint_resolution(size='512'),
                   lambda: bpy.ops.material.paint_transfer(mode='UV', uv_map="New")):
        old = [slot.material for slot in obj.material_slots]
        rows, pixels = [facts(m) for m in old], [every(m) for m in old]
        before = surface(obj, old[1], slot=1)
        assert change() == {'FINISHED'}
        new = [slot.material for slot in obj.material_slots]
        assert [facts(m) for m in new] == rows
        for a, b in zip(old, pixels):
            assert same(every(a), b), a.name
        for m in new:
            assert m.native_paint.is_valid
            assert all(list(t.size) == [m.native_paint.resolution]*2
                       for e in m.native_paint.entries if e.image and e.kind == 'TARGET' for t in e.image.tiles)
        assert np.abs(surface(obj, new[1], slot=1)-before).max() < .02
        for role in ('color', 'height'):
            evaluate(role, tile=stack_tiles(obj.active_material.native_paint)[0])
    print("PASS full layer stacks on two materials", flush=True)


def refusals():
    """Locked materials and wrong choices change nothing."""
    obj, mat = scene()
    turned(obj)
    state = every(mat), len(bpy.data.images), len(bpy.data.materials), obj.data.uv_layers.active.name

    def refused(call, **settings):
        try:
            assert call(**settings) == {'CANCELLED'}, settings
        except RuntimeError:
            pass
        assert same(every(mat), state[0]) and obj.active_material == mat
        assert state[1:] == (len(bpy.data.images), len(bpy.data.materials), obj.data.uv_layers.active.name)
    transfer, resolution = bpy.ops.material.paint_transfer, bpy.ops.material.paint_resolution
    refused(transfer, mode='UV', uv_map="Nothing")
    refused(transfer, mode='UV', uv_map=state[3])
    refused(transfer, mode='OBJECT', target="Nothing")
    refused(transfer, mode='OBJECT', target="Strip")
    mat.native_paint.locked = True
    refused(transfer, mode='UV', uv_map="New")
    refused(resolution, size='512')
    mat.native_paint.locked = False
    # An error halfway returns to the old materials and UVs.
    from bl_operators import paint_transfer
    finish = paint_transfer.finish

    def broken(*_):
        raise RuntimeError("Broken on purpose")
    paint_transfer.finish = broken
    try:
        refused(transfer, mode='UV', uv_map="New")
        refused(resolution, size='512')
    finally:
        paint_transfer.finish = finish
    print("PASS refusals and errors halfway", flush=True)


def grid(name, cuts, height):
    """Different faces over the same squares."""
    vertices, faces = [], []
    for x0 in (0, 2):
        first = len(vertices)
        vertices += [(x0+i/cuts, j/cuts, height) for j in range(cuts+1) for i in range(cuts+1)]
        faces += [(first+j*(cuts+1)+i, first+j*(cuts+1)+i+1, first+(j+1)*(cuts+1)+i+1, first+(j+1)*(cuts+1)+i)
                  for j in range(cuts) for i in range(cuts)]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    layer = mesh.uv_layers.new()
    for loop in mesh.loops:
        x, y, _ = vertices[loop.vertex_index]
        layer.uv[loop.index].vector = (.05+.4*(x if x < 1.5 else x-2)+(.5 if x > 1.5 else 0), .1+.8*y)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    return obj


def objects():
    obj, mat = scene(((0, 0), (1, 0)))
    dest = grid("Retopo", 3, .01)
    # The source is also moved and scaled, and only world positions match.
    obj.data.transform(__import__('mathutils').Matrix.Scale(.5, 4))
    obj.scale = (2, 2, 2)
    bpy.context.view_layer.update()
    before = every(mat)
    assert bpy.ops.material.paint_transfer(mode='OBJECT', target="Retopo", distance=.05) == {'FINISHED'}
    new = dest.active_material
    assert bpy.context.object == dest and dest.mode == 'TEXTURE_PAINT'
    assert new and new != mat and obj.active_material == mat and same(every(mat), before)
    found = surface(dest, new)
    u = np.where(found[:, 0] < 1.5, .1+.8*found[:, 0], 1.1+.8*(found[:, 0]-2))
    v = .1+.8*found[:, 1]
    assert np.abs(found[:, 3:]-pattern(u/2, v)).max() < .03
    assert not any("missed" in image for image in bpy.data.images)
    print("PASS another mesh in the same place", flush=True)


def missed():
    """Parts without paint are reported, and failures leave everything as it was."""
    obj, mat = scene(((0, 0),))
    dest = grid("Wide", 3, .01)
    previous = bpy.data.materials.new("Previous")
    dest.data.materials.append(previous)
    bpy.context.view_layer.update()
    before = every(mat)
    counts = len(bpy.data.images), len(bpy.data.materials)
    try:
        result = bpy.ops.material.paint_transfer(mode='OBJECT', target="Wide", distance=.001)
        assert result == {'CANCELLED'}, result
    except RuntimeError:
        pass
    assert counts == (len(bpy.data.images), len(bpy.data.materials)), "An unfinished copy remains"
    assert dest.active_material == previous and bpy.context.object == obj and obj.mode == 'TEXTURE_PAINT'
    assert same(every(mat), before)
    bpy.ops.material.paint_transfer(mode='OBJECT', target="Wide", distance=.05)
    guide = next(image for image in bpy.data.images if "missed" in image)
    assert .45 < guide["missed"] < .55 and previous.name in bpy.data.materials and previous.use_fake_user
    assert .25 < data(guide)[..., 0].mean() < .4
    new = dest.active_material
    found = surface(dest, new)
    assert found[found[:, 0] < 1.5, 6].min() > .99 and found[found[:, 0] > 1.5, 6].max() == 0
    # The brush can be limited to the gaps.
    assert bpy.ops.material.brush_limit(kind='IMAGE', image=guide.session_uid) == {'FINISHED'}
    print("PASS gaps and failures", flush=True)


if __name__ == "__main__":
    names = sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else []
    for check in (resize, undo, outputs, records, uvs, layered, refusals, objects, missed):
        if not names or check.__name__ in names:
            check()
