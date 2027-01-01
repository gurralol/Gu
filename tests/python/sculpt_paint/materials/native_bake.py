# SPDX-License-Identifier: GPL-2.0-or-later
"""Mesh maps baked from the painted mesh, its Multires levels and other meshes."""
import math
import sys

import bpy
import numpy as np
from bl_operators import paint_bake

SIZE = 128


def pixels(image, tile=0):
    values = np.empty(SIZE*SIZE*4, np.float32)
    image.tiles[tile].pixels.foreach_get(values) if image.source == 'TILED' else image.pixels.foreach_get(values)
    return values.reshape(SIZE, SIZE, 4)


def grid(name, cuts=1, height=None, size=2):
    """Flat square with UVs that fill a tile. The height is a function of the position."""
    steps = np.linspace(-size/2, size/2, cuts+1)
    verts = [(x, y, height(x, y) if height else 0) for y in steps for x in steps]
    faces = [(i+j*(cuts+1), i+1+j*(cuts+1), i+1+(j+1)*(cuts+1), i+(j+1)*(cuts+1))
             for j in range(cuts) for i in range(cuts)]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    uv = mesh.uv_layers.new(name="UVMap")
    for loop in mesh.loops:
        x, y, _ = verts[loop.vertex_index]
        uv.uv[loop.index].vector = x/size+.5, y/size+.5
    mesh.shade_smooth()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def start(obj, material="Paint"):
    for other in bpy.context.selected_objects:
        other.select_set(False)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    if not obj.active_material:
        obj.data.materials.append(bpy.data.materials.new(material))
    assert bpy.ops.material.native_start(resolution=SIZE) == {'FINISHED'}
    return obj.active_material


def scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def bake(mat, **settings):
    for name, value in settings.items():
        setattr(mat.paint_bake, name, value)
    assert bpy.ops.material.bake_maps() == {'FINISHED'}
    assert not any("gu_bake_staged" in image for image in bpy.data.images)
    assert mat.native_paint.is_valid
    return {role: pixels(entry.image) for role, entry in paint_bake.baked(mat.native_paint).items()}


def warning(text, op=None):
    try:
        status = (op or bpy.ops.material.bake_maps)()
    except RuntimeError as error:
        assert text in str(error), error
    else:
        assert status == {'CANCELLED'}, (text, status)


def own():
    """A box: bright edges, equal thickness and no shade. An inner corner is dark and a crevice."""
    scene()
    bpy.ops.mesh.primitive_cube_add()
    obj = bpy.context.object
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.uv.smart_project(island_margin=.04)
    bpy.ops.object.mode_set(mode='OBJECT')
    mat = start(obj)
    maps = bake(mat)
    assert set(maps) == {'AO', 'CURVATURE', 'CAVITY', 'THICKNESS', 'POSITION', 'NORMAL'}
    inside = maps['AO'][..., 3] > 0
    assert maps['AO'][inside, 0].min() > .99 and maps['CAVITY'][inside, 0].max() < .01
    edges = maps['CURVATURE'][inside, 0]
    assert edges.max() > .8 and abs(np.percentile(edges, 25) - .5) < .01 and .05 < (edges > .6).mean() < .5
    facing = np.unique((maps['NORMAL'][inside, :3]*2-1).round(2)+0, axis=0)
    assert len(facing) == 6 and np.allclose(np.abs(facing).sum(1), 1, atol=.02), facing
    assert np.allclose(maps['POSITION'][inside, :3].max(0), 1, atol=.03)
    # The same box seen from inside.
    obj.data.flip_normals()
    maps = bake(mat)
    edges, inside = maps['CURVATURE'][..., 0], maps['AO'][..., 3] > 0
    assert edges[inside].min() < .2 and maps['CAVITY'][inside, 0].max() > .6
    assert maps['AO'][inside, 0].min() < .7
    print("PASS own shape", flush=True)


def detail():
    """Normals of a hidden slope. The layer shows them and a second bake replaces them."""
    scene()
    low = grid("low")
    high = grid("high", 32, lambda x, y: .05+.02*math.sin(x*6)+.1*y)
    high.hide_set(True)
    high.hide_viewport = True
    mat = start(low)
    stack = mat.native_paint
    active = stack.active_uid
    maps = bake(mat, source='OBJECT', high=high, use_height=True)
    assert mat.paint_bake.missed == 0
    values = pixels(paint_bake.detail_entry(stack).image)
    x = (np.arange(SIZE)+.5)/SIZE*2-1
    slope = np.stack((-.12*np.cos(x*6), np.full(SIZE, -.1), np.ones(SIZE)), -1)
    slope /= np.linalg.norm(slope, axis=-1, keepdims=True)
    middle = slice(8, -8)
    np.testing.assert_allclose(values[SIZE//2, middle, :3]*2-1, slope[middle], atol=.015)
    height = maps['HEIGHT'][SIZE//2, middle, 0]
    np.testing.assert_allclose(height, (.05+.02*np.sin(x*6)+.1*x[SIZE//2])[middle], atol=2e-3)
    # It is the lowest layer, locked, and the shader receives it.
    layers = [e for e in stack.entries if e.kind == 'LAYER']
    assert layers[0].name == "Baked Detail" and layers[0].locked and stack.active_uid == active
    bpy.ops.paint.native_evaluate(output="Check", channel='tangent_normal')
    np.testing.assert_allclose(pixels(bpy.data.images["Check"])[SIZE//2, middle, :3], values[SIZE//2, middle, :3],
                               atol=1e-4)
    count = len(bpy.data.images)
    bake(mat)
    assert len(bpy.data.images) == count, "earlier maps stay behind"
    assert sum(e.kind == 'LAYER' for e in stack.entries) == len(layers)
    # Paint on an unlocked detail layer survives.
    next(e for e in stack.entries if e.name == "Baked Detail" and e.kind == 'LAYER').locked = False
    bake(mat)
    assert [e.hidden for e in stack.entries if e.name == "Baked Detail" and e.kind == 'LAYER'] == [False, True]
    bake(mat, detail_layer=False, source='SELF')
    print("PASS detail of a hidden mesh", flush=True)


def reach():
    """Missed areas keep the values of the painted mesh and are reported."""
    scene()
    low = grid("low")
    high = grid("high", 4, lambda x, y: .02, size=1)
    mat = start(low)
    maps = bake(mat, source='OBJECT', high=high, use_height=True)
    assert abs(mat.paint_bake.missed - .75) < .03
    guide = next(image for image in bpy.data.images if "gu_bake_missed" in image)
    assert abs(pixels(guide)[..., 0].mean() - .75) < .03
    height = maps['HEIGHT'][..., 0]
    assert abs(height[64, 64]-.02) < 1e-4 and height[4, 4] == 0 and maps['AO'][4, 4, 3] == 1
    # Too far away for the chosen reach.
    high.location.z = .5
    bake(mat, use_reach=True, front=.1, back=.1)
    assert mat.paint_bake.missed == 1
    bake(mat, front=1)
    assert abs(mat.paint_bake.missed - .75) < .03
    # A cage sets its own start for every ray.
    cage = low.copy()
    cage.data = low.data.copy()
    cage.name = "cage"
    bpy.context.scene.collection.objects.link(cage)
    cage.location.z = 2
    bake(mat, use_reach=False, cage=cage, back=0)
    assert abs(mat.paint_bake.missed - .75) < .03
    cage.data.vertices.add(1)
    warning("same vertices")
    print("PASS reach, missed areas and cage", flush=True)


def names():
    """Parts next to each other only take their own detail."""
    scene()
    collection = bpy.data.collections.new("High")
    bpy.context.scene.collection.children.link(collection)
    low = grid("arm_low")
    for name, height in (("Arm_high", .01), ("leg_high", .05)):
        obj = grid(name, 2, lambda x, y: height)
        bpy.context.scene.collection.objects.unlink(obj)
        collection.objects.link(obj)
    mat = start(low)
    maps = bake(mat, source='COLLECTION', collection=collection, use_height=True, use_object_id=True)
    assert abs(maps['HEIGHT'][64, 64, 0]-.05) < 1e-4
    maps = bake(mat, match_names=True)
    assert abs(maps['HEIGHT'][64, 64, 0]-.01) < 1e-4
    low.name = "foot_low"
    warning("matching name")
    low.name = "arm_low"
    # Two objects share the paint, with their UVs side by side.
    other = low.copy()
    other.data = low.data.copy()
    other.name, other.location.x = "leg_low", 0
    bpy.context.scene.collection.objects.link(other)
    for obj, shift in ((low, 0), (other, .5)):
        for loop in obj.data.uv_layers[0].uv:
            loop.vector.x = loop.vector.x*.5+shift
    maps = bake(mat, use_others=True)
    assert abs(maps['HEIGHT'][64, 30, 0]-.01) < 1e-4 and abs(maps['HEIGHT'][64, 100, 0]-.05) < 1e-4
    colors = maps['OBJECT_ID'][64, (30, 100), 0]
    assert colors[0] != colors[1] and len(np.unique(maps['OBJECT_ID'][..., 0])) == 2
    print("PASS matching names and shared paint", flush=True)


def sculpt():
    """The finest Multires level returns as normals on the level that is shown."""
    scene()
    obj = grid("sculpt", 4)
    bpy.context.view_layer.objects.active = obj
    mod = obj.modifiers.new("Multires", 'MULTIRES')
    for _ in range(3):
        bpy.ops.object.multires_subdivide(modifier=mod.name, mode='SIMPLE')
    # Multires takes the sculpted shape from a mesh with the same vertices.
    bpy.context.view_layer.update()
    evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    shape = bpy.data.objects.new("shape", bpy.data.meshes.new_from_object(evaluated))
    bpy.context.scene.collection.objects.link(shape)
    for vert in shape.data.vertices:
        vert.co.z = .05*math.exp(-(vert.co.x**2+vert.co.y**2)*12)
    for other in (obj, shape):
        other.select_set(True)
    bpy.context.view_layer.objects.active = obj
    assert bpy.ops.object.multires_reshape(modifier=mod.name) == {'FINISHED'}
    bpy.data.objects.remove(shape)
    mat = start(obj)
    mat.paint_bake.source = 'MULTIRES'
    warning("Lower Level Viewport")
    mod.levels = 0
    objects = len(bpy.data.objects)
    bake(mat)
    assert len(bpy.data.objects) == objects and mod.levels == 0
    values = pixels(paint_bake.detail_entry(mat.native_paint).image)*2-1
    assert values[64, 84, 0] > .1 and values[64, 44, 0] < -.1 and abs(values[64, 64, 0]) < .08
    assert np.allclose(values[4, 4, :3], (0, 0, 1), atol=.02)
    # Another sculpted shape makes the maps out of date.
    assert fresh(mat)
    mod.levels = 3
    bpy.ops.object.mode_set(mode='SCULPT')
    bpy.ops.object.mode_set(mode='OBJECT')
    mod.levels = 0
    assert fresh(mat), "looking at the sculpt is no change"
    print("PASS Multires detail", flush=True)


def fresh(mat):
    paint_bake._fresh.clear()
    paint_bake.check_fresh()
    return paint_bake.fits(mat)


def stale():
    """Notice changes that matter, and only those."""
    scene()
    low = grid("low")
    high = grid("high", 4, lambda x, y: .02)
    mat = start(low)
    bake(mat, source='OBJECT', high=high)
    stack = mat.native_paint
    assert fresh(mat)
    low.location.x = high.location.x = 3
    assert fresh(mat), "moved together"
    high.location.x = 3.5
    assert not fresh(mat)
    high.location.x = 3
    assert fresh(mat)
    high.data.vertices[0].co.z += .01
    assert not fresh(mat)
    bake(mat)
    assert fresh(mat)
    mod = high.modifiers.new("Subdivision", 'SUBSURF')
    assert not fresh(mat)
    high.modifiers.remove(mod)
    assert fresh(mat)
    mat.paint_bake.edge_width = 9
    assert not fresh(mat)
    mat.paint_bake.edge_width = 6
    mat.paint_bake.use_ao = False
    assert fresh(mat), "choosing maps keeps the others"
    low.data.uv_layers[0].uv[0].vector.x += .1
    assert not fresh(mat)
    low.data.uv_layers[0].uv[0].vector.x -= .1
    bpy.ops.material.paint_resolution(size='256')
    mat = low.active_material
    assert not fresh(mat) and mat.native_paint.resolution == 256
    mat.native_paint.locked = True
    assert not bpy.ops.material.bake_maps.poll()
    print("PASS out of date maps", flush=True)


def masks():
    """Masks that already follow the mesh switch to the baked detail, also after undo."""
    scene()
    low = grid("low", 2)
    high = grid("high", 32, lambda x, y: .2 if abs(x) < .5 and abs(y) < .5 else .0)
    mat = start(low)
    stack = mat.native_paint
    assert bpy.ops.material.smart_mask(kind='WEAR') == {'FINISHED'}
    before = {e.image for e in stack.entries if e.role == 'CURVATURE'}
    assert before and all("gu_bake" not in image for image in before)
    bake(mat, source='OBJECT', high=high)
    used = [e for e in stack.entries if e.role == 'CURVATURE']
    assert len(used) > 1 and len({e.image for e in used}) == 1 and "gu_bake" in used[0].image
    edges = pixels(used[0].image)[..., 0]
    assert edges[64, 64] < .55 < edges.max()
    from bl_operators.paint_limit import limit
    limit(bpy.context, mat, 'EDGES')
    assert stack.limit_image == used[0].image
    print("PASS masks use the bake", flush=True)


def tiles():
    """Every UV tile gets its own part."""
    scene()
    low = grid("low", 2)
    for loop in low.data.uv_layers[0].uv:
        loop.vector.x *= 2
    mat = start(low)
    bake(mat)
    entry = paint_bake.baked(mat.native_paint)['POSITION']
    assert [t.number for t in entry.image.tiles] == [1001, 1002]
    left, right = (pixels(entry.image, i)[64, :, 0] for i in range(2))
    assert left.max() < .51 and right.min() > .49 and abs(right.max()-1) < .02
    print("PASS UV tiles", flush=True)


def refusals():
    scene()
    low = grid("low")
    mat = start(low)
    settings = mat.paint_bake
    settings.source = 'OBJECT'
    warning("Choose the high-poly object")
    settings.high = low
    warning("another object")
    settings.source = 'MULTIRES'
    warning("no Multires")
    settings.source = 'SELF'
    for role, *_ in paint_bake.MAPS:
        setattr(settings, 'use_'+role.lower(), False)
    warning("Choose at least one map")
    settings.use_attribute = True
    warning("does not have this attribute")
    color = low.data.color_attributes.new("Tint", 'FLOAT_COLOR', 'POINT')
    for item in color.data:
        item.color = .25, .5, .75, 1
    maps = bake(mat)
    np.testing.assert_allclose(maps['ATTRIBUTE'][64, 64, :3], (.25, .5, .75), atol=1e-5)
    assert set(maps) == {'ATTRIBUTE'}
    print("PASS helpful refusals", flush=True)


if __name__ == "__main__":
    chosen = sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else []
    for check in (own, detail, reach, names, sculpt, stale, masks, tiles, refusals):
        if not chosen or check.__name__ in chosen:
            check()
