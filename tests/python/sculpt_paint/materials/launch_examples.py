# SPDX-License-Identifier: GPL-2.0-or-later
"""Look development scenes built only from local candidate assets. Pass -- Stage5 [theme..]."""
import json
from pathlib import Path
import sys
import math
import bpy
import numpy as np
from mathutils import Vector
from math import pi, cos, sin
from bl_operators import material_shelf, material_eval, material_recipe, paint_stack

args = sys.argv[sys.argv.index('--')+1:]
root = Path(args[0])
out = root/'Examples'
out.mkdir(exist_ok=True)
ctx = bpy.context


def single(obj):
    bpy.ops.object.select_all(action='DESELECT')
    obj.select_set(True)
    ctx.view_layer.objects.active = obj


def plain(name, color, metal=0, rough=.42):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*color, 1)
    bsdf = mat.node_tree.nodes['Principled BSDF']
    bsdf.inputs['Base Color'].default_value = mat.diffuse_color
    bsdf.inputs['Roughness'].default_value = rough
    bsdf.inputs['Metallic'].default_value = metal
    return mat


def assign(name, mat, smooth=True):
    obj = ctx.object
    obj.name = name
    if mat:
        obj.data.materials.append(mat)
    if smooth:
        bpy.ops.object.shade_smooth()
    return obj


def box(name, loc, size, mat=None, edge=.03):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
    obj = assign(name, mat, False)
    obj.scale = size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if edge:
        bevel = obj.modifiers.new("Rolled edge", 'BEVEL')
        bevel.segments, bevel.width, bevel.harden_normals = 5, edge, True
        bpy.ops.object.modifier_apply(modifier=bevel.name)
        obj.modifiers.new("Panel normals", 'WEIGHTED_NORMAL')
    return obj


def sphere(name, loc, r, mat=None):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=48, ring_count=32, location=loc)
    obj = assign(name, mat)
    obj.scale = r
    return obj


def tube(name, loc, r, height, mat, angle=0, *, top=None):
    bpy.ops.mesh.primitive_cone_add(vertices=64, radius1=r, radius2=top if top is not None else r,
                                  depth=height, location=loc, rotation=(angle, 0, 0))
    obj = assign(name, mat, False)
    bevel = obj.modifiers.new("Edge", 'BEVEL')
    bevel.segments, bevel.width = 3, min(.025, r*.15, height*.2)
    obj.modifiers.new("Normals", 'WEIGHTED_NORMAL')
    return obj


def cord(name, coords, radius, mat):
    curve = bpy.data.curves.new(name, 'CURVE')
    curve.dimensions = '3D'
    curve.bevel_resolution, curve.bevel_depth = 4, radius
    path = curve.splines.new('BEZIER')
    path.bezier_points.add(len(coords)-1)
    for point, co in zip(path.bezier_points, coords):
        point.co = co
        point.handle_left_type = point.handle_right_type = 'AUTO'
    curve.materials.append(mat)
    obj = bpy.data.objects.new(name, curve)
    ctx.collection.objects.link(obj)
    return obj


def lookup(name):
    item = catalog[name]
    used.add(item["id"])
    return root/'Packs'/theme/item['path'], item


def asset(name):
    if name not in cached:
        path, item = lookup(name)
        with bpy.data.libraries.load(str(path), assets_only=True) as (_, target):
            target.materials = [name]
        mat, = target.materials
        assert mat and all(n.image and n.image.packed_file for n in mat.node_tree.nodes if n.type == 'TEX_IMAGE')
        cached[name] = mat
    return cached[name]


def smart(obj, name):
    single(obj)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if name != "Enchanted Gemstone":
        bpy.ops.object.mode_set(mode='EDIT')
        bpy.ops.mesh.select_all(action='SELECT')
        bpy.ops.uv.smart_project(island_margin=.025)
        bpy.ops.object.mode_set(mode='OBJECT')
    path, item = lookup(name)
    mat = material_shelf.apply_material(ctx, path, item, insert=False, resolution=256)
    assert mat.paint_stack.version == 2 and mat.paint_stack.maps
    img, a = material_eval.evaluate(mat.paint_stack, 'color')
    assert np.isfinite(img).all() and a.max() > .2
    return obj


def badge(name, xyz, width, angle=pi/2):
    path, item = lookup(name)
    with bpy.data.libraries.load(str(path), assets_only=True) as (_, target):
        target.images = [name]
    image, = target.images
    assert image.packed_file
    mat = plain(name, (1, 1, 1))
    tree = mat.node_tree
    tex = tree.nodes.new("ShaderNodeTexImage")
    tex.location.x = -550
    tex.image = image
    shader = tree.nodes["Principled BSDF"]
    for output, inp in [('Color', 'Base Color'), ('Alpha', 'Alpha')]:
        tree.links.new(tex.outputs[output], shader.inputs[inp])
    bpy.ops.mesh.primitive_plane_add(size=width, location=xyz, rotation=(angle, 0, 0))
    return assign(name, mat, False)


def industrial():
    nickel, iron = asset('Brushed Nickel'), asset('Cast Iron')
    chrome, rubber = asset("Chrome Plating"), asset("Black Acrylic")
    yellow = plain("Saffron", (.94, .36, .025))
    # A compressor with an enamel case, dial, ventilated panel and newly machined inspection tool.
    x = -.45
    body = smart(box("Compressor", (x, .1, 1.15), (2.31, 1.24, 1.9), edge=.17), "Chipped Enamel Cabinet")
    box("Console", (x, -.55, 1.13), (2.09, .12, 1.49), iron, .08)
    box("Brushed panel", (x, -.63, 1.13), (1.98, .07, 1.38), nickel, .055)
    for side in (-1, 1):
        for z in (.52, 1.73):
            tube("Pin", (x+.87*side, -.68, z), .042, .023, chrome, pi/2)
        box("Foot", (x+.72*side, .12, .13), (.38, .81, .21), rubber)
        tube("Handle collar", (x+.64*side, .1, 2.16), .17, .14, chrome)
    cord("Grip", [(x-.64, .1, 2.18), (x-.52, .1, 2.51), (x, .1, 2.55),
                  (x+.52, .1, 2.51), (x+.64, .1, 2.18)], .08, rubber)
    tube("Gauge lip", (-.91, -.7, 1.34), .34, .1, iron, pi/2)
    badge("Pressure Dial", (-.91, -.754, 1.34), .76)
    for i in range(6):
        box("Cooling slit", (0, -.682, .98+i*.105), (.65, .05, .063), rubber, .026)
    badge("Hazard Chevron", (-.92, -.676, .74), .71)
    tube("Power", (.02, -.73, .67), .145, .16, rubber, pi/2)
    badge("Power Switch", (.02, -.814, .67), .31)
    # Tall inspection lamp and battery.
    tube("Inspection light", (1.36, -.17, .79), .253, 1.53, yellow)
    tube("Battery cap", (1.36, -.17, .11), .29, .2, rubber)
    tube("Reflector", (1.36, -.17, 1.63), .265, .37, chrome, top=.431)
    tube("Lens rim", (1.36, -.17, 1.85), .425, .13, rubber)
    tube("Lens", (1.36, -.17, 1.925), .365, .03, nickel)
    for j in range(8):
        tube("Grip band", (1.36, -.17, .32+j*.108), .263, .06, iron)
    return body


def nature():
    stone = asset("Red Sandstone")
    moss = asset("Sheet Moss")
    for x, z, scale in ((-1.42, .62, 1), (-.18, .47, 3), (1.15, .31, 8)):
        tile = stone.copy()
        tex = tile.node_tree.nodes.new('ShaderNodeTexCoord')
        mapping = tile.node_tree.nodes.new('ShaderNodeVectorMath')
        mapping.operation = 'SCALE'
        mapping.inputs['Scale'].default_value = scale
        tile.node_tree.links.new(tex.outputs['UV'], mapping.inputs[0])
        for node in tile.node_tree.nodes:
            if node.type == 'TEX_IMAGE':
                tile.node_tree.links.new(mapping.outputs[0], node.inputs[0])
        box(f"Sandstone · {scale} repeats", (x, .12, z), (1.22, 1.6, z*2), tile, .11)
    rock = smart(box("Garden wall", (-.92, .3, 1.92), (1.28, 1.02, 1.37), edge=.19),
                 "Mossy Garden Wall")
    ledge = smart(box("Runoff", (.37, .23, 1.46), (1.18, 1.25, 1.12), edge=.13),
                  "Rain-Darkened Slate")
    for j in range(5):
        sphere("Moss clump", (-1.33+j*.23, .16, 2.55+.05*sin(j)), (.27, .32, .14+.04*cos(j)), moss)
    for j in range(14):
        angle = j*2.39
        sphere("Water worn shale", (1.28+.5*cos(angle), .12+.4*sin(angle), .67),
               (.23, .19, .12+j*.009), asset("Wet Shale"))
    stem = plain("Reed", (.18, .32, .06))
    for j in range(6):
        sphere("Leaf", (-.71+.28*cos(j), .11+.23*sin(j), 2.88),
               (.088, .09, .38), stem).rotation_euler = (-sin(j), cos(j), 0)
    return rock


def character():
    hide, suede, horn = asset('Calfskin'), asset('Suede'), asset('Ram Horn')
    trim = plain("Brass", (.86, .51, .12), .74)
    black = plain("Glass eyes", (.008, .016, .026), rough=.16)
    light = plain("Ivory", (.95, .83, .67))
    bag = smart(box("Courier bag", (0, 0, .8), (2.55, 1.22, 1.54), edge=.34), 'Dusty Travel Pack')
    box("Foldover", (0, -.584, 1.14), (2.23, .2, .79), suede, .095)
    badge('Woven Badge', (0, -.691, 1.15), .63)
    for x in (-.81, .81):
        box("Strap", (x, -.69, .93), (.22, .1, 1.12), hide)
        box("Clasp", (x, -.748, .82), (.33, .09, .23), trim)
        box("Tongue", (x, -.798, .82), (.21, .03, .14), hide)
        for k in range(13):
            box("Stitch", (x+.084, -.742, .44+k*.079), (.014, .01, .043), light, .003)
    head = smart(sphere("Messenger", (0, 0, 2.04), (1.04, .82, .79)), 'Scaled Dragon Hide')
    for x in (-1, 1):
        tube("Horn", (.69*x, .06, 2.73), .185, .67, horn, top=.018).rotation_euler.y = .32*x
        sphere("Eye", (.43*x, -.731, 2.18), (.14, .106, .18), black)
        sphere("Catchlight", (.43*x-.028, -.828, 2.244), (.036, .028, .038), light)
        sphere("Paw", (.84*x, -.515, 1.61), (.215, .26, .2), suede)
    cord("Grin", [(-.22, -.8, 2.04), (0, -.82, 1.968), (.22, -.8, 2.04)], .017, black)
    # The side pockets share a two-tile textile set. The messenger stretches at frame 24.
    pair = []
    for side in (-1, 1):
        obj = sphere("Side pouch", (side*1.27, .04, .73), (.31, .46, .48))
        if side > 0:
            for loop in obj.data.uv_layers.active.uv:
                loop.vector.x += 2
        pair.append(obj)
    pair[0].select_set(True)
    bpy.ops.object.join()
    obj = ctx.object
    obj.data.materials.append(plain("Stitched pockets", (.23, .07, .03)))
    stack = obj.active_material.paint_stack
    stack.resolution, stack.tile_list = 128, '1001,1003'
    bpy.ops.material.paint_stack_setup(editable=True)
    layer = stack.active
    layer.color, layer.fill = (.21, .065, .035), True
    thread = material_recipe.insert_layer(stack.id_data, "Thread", fill=False)
    thread.color = (.91, .53, .24)
    for n in (1001, 1003):
        v, u = np.mgrid[:128, :128]
        rgba = np.ones((128, 128, 4), dtype='f')
        rgba[..., 3] = (abs(v-88) <= 1) & (u%8 < 6)
        paint_stack.tile_buffer(thread.coverage, n).pixels.foreach_set(rgba.ravel())
    thread.coverage.update()
    thread.coverage.pack()
    head.shape_key_add(name="Rest")
    key = head.shape_key_add(name="Curious")
    for v in key.data:
        v.co.z *= 1+.17*max(0, v.co.z)
    for frame, amount in [(1, 0.), (24, 1.), (48, 0.)]:
        key.value = amount
        key.keyframe_insert(data_path="value", frame=frame)
    ctx.scene.frame_set(1)
    return head


def stylized():
    gold, porcelain = asset('Gold Leaf'), asset("Polished Clay")
    violet = plain("Amethyst", (.071, .027, .166), .38, .23)
    cordmat = plain("Flax", (.65, .22, .049))
    # A stoppered astronomical flask on a pair of worn books.
    for i, rot in enumerate((.11, -.07)):
        for layer, z in enumerate((.04, .17, .30)):
            cover = box("Folio", (0, .05, z+i*.33), (2.58, 1.72, .07) if layer != 1 else (2.44, 1.63, .21),
                        (violet if i else asset("Painted Tin")) if layer != 1 else asset('Dyed Parchment'), .03)
            cover.rotation_euler.z = rot
    flask = smart(sphere("Night elixir", (0, 0, 1.53), (.94, .74, .94)), 'Enchanted Gemstone')
    tube("Banded foot", (0, 0, .74), .57, .15, gold)
    tube("Neck", (0, 0, 2.44), .35, .63, violet)
    for z in (2.32, 2.66):
        tube("Gilding", (0, 0, z), .435, .105, gold)
    tube("Stopper", (0, 0, 2.82), .28, .34, porcelain, top=.35)
    tube("Medallion", (0, -.71, 1.53), .51, .13, gold, pi/2)
    tube("Ink", (0, -.78, 1.53), .469, .025, violet, pi/2)
    mark = badge("Moon Medallion", (0, -.798, 1.53), 1.04)
    tree = mark.active_material.node_tree
    shader = tree.nodes['Principled BSDF']
    tex = next(n for n in tree.nodes if n.type == 'TEX_IMAGE')
    tree.links.new(tex.outputs['Color'], shader.inputs["Emission Color"])
    shader.inputs['Emission Strength'].default_value = .38
    shader.label = "Graphic light · emission strength"
    cord("Tie", [(.16, -.34, 2.51), (.48, -.4, 2.47), (.71, -.54, 2.11)], .024, cordmat)
    tube("Charm", (.71, -.56, 2.), .18, .066, gold, pi/2)
    badge("Solar Crest", (.71, -.6, 2.), .41)
    return flask


def photograph():
    scene = ctx.scene
    bpy.ops.mesh.primitive_plane_add(size=200)
    assign("Studio", plain("Blue slate", (.105, .144, .20)), False)
    focus = Vector((0, 0, 1.4 if theme == 'industrial' else 1.53))
    for point, power, hue, size in (((-4, -4, 7), 840, (1, .84, .64), 4.),
                                    ((3, 1, 5), 790, (.62, .83, 1), 3.),
                                    ((1, -6, 3), 230, (.97, .87, .83), 4.)):
        bpy.ops.object.light_add(type='AREA', location=point)
        key = ctx.object
        key.data.energy, key.data.size, key.data.color = power, size, hue
        key.rotation_euler = (focus-key.location).to_track_quat('-Z', 'Y').to_euler()
    bpy.ops.object.camera_add(location=(3.55 if theme in {"industrial", "nature"} else 2.55, -10., 4.62))
    camera = scene.camera = ctx.object
    camera.rotation_euler = (focus-camera.location).to_track_quat('-Z', 'Y').to_euler()
    camera.data.type = 'ORTHO'
    camera.data.ortho_scale = 4.94 if theme in {"industrial", "nature"} else 4.79
    scene.render.resolution_x, scene.render.resolution_y, scene.render.resolution_percentage = 912, 752, 100
    scene.world = bpy.data.worlds.new("Soft illumination")
    scene.world.color = (.46, .54, .7)
    scene.cycles.device, scene.cycles.samples = 'CPU', 10
    scene.eevee.taa_render_samples = 12
    scene.render.image_settings.file_format = 'PNG'
    for area in ctx.screen.areas:
        if area.type == 'VIEW_3D':
            space = area.spaces.active
            space.overlay.show_overlays = False
            space.region_3d.view_perspective = 'CAMERA'
            space.shading.type = 'MATERIAL'


for theme in args[1:] or ('industrial', 'nature', 'character', 'stylized'):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    records = [json.loads(p.read_text()) for p in (root/'Packs'/theme/'assets').glob('*/manifest.json')]
    catalog = {item['title']: item for item in records}
    used, cached = set(), {}
    subject = dict(industrial=industrial, nature=nature, character=character, stylized=stylized)[theme]()
    photograph()
    single(subject)
    scene = ctx.scene
    scene['gu_catalog_examples'] = sorted(used)
    for engine in ('CYCLES', 'BLENDER_EEVEE'):
        scene.render.engine = engine
        scene.render.filepath = str(out/(theme+'-'+engine+'.png'))
        bpy.ops.render.render(write_still=True)
    scene.render.filepath = '//'
    path = str(out/(theme+'.blend'))
    bpy.ops.wm.save_as_mainfile(filepath=path, compress=True)
    bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
    assert ctx.object.active_material.paint_stack.layers
    print("PASS", theme, sorted(used), flush=True)
