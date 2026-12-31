# SPDX-License-Identifier: GPL-2.0-or-later
"""An original toy frog with four independent texture sets and five exported UDIMs."""
import json
from pathlib import Path
import tempfile
import sys
import math

import bpy
import numpy as np
from mathutils import Vector
from bl_operators import material_delivery_batch as batch, material_examples, material_graph_paint
from bl_operators import material_recipe, paint_stack

sys.path.insert(0, str(Path(__file__).parent))
from delivery_templates import read


def material(name, color, metallic=0., roughness=.35):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*color, 1.)
    shader = paint_stack.principled(mat)
    shader.inputs['Base Color'].default_value = mat.diffuse_color
    shader.inputs['Metallic'].default_value = metallic
    shader.inputs['Roughness'].default_value = roughness
    return mat


def sphere(name, pos, size, mat=None):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=48, ring_count=32, location=pos)
    obj = bpy.context.object
    obj.name, obj.scale = name, size
    bpy.ops.object.shade_smooth()
    if mat:
        obj.data.materials.append(mat)
    return obj


def mark(layer, masks):
    layer.fill = False
    for tile, mask in masks.items():
        rgba = np.ones((*mask.shape, 4), np.float32)
        rgba[..., 3] = mask
        paint_stack.tile_buffer(layer.coverage, tile).pixels.foreach_set(rgba.ravel())
    layer.coverage.update()
    layer.coverage.pack()


def build(size):
    ctx = bpy.context
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.object.delete()
    u, v = np.meshgrid(*([np.arange(size, dtype='f')/size+.5/size]*2))
    sky = material("Porcelain", (.83, .78, .62))
    black = material("Onyx", (.012, .018, .029), roughness=.17)
    teal = material("Spearmint", (.084, .47, .28))
    orange = material("Coral", (.95, .19, .07))
    brass = material("Brass", (.77, .39, .075), .74)
    navy = material("Rib knit", (.018, .042, .09))
    skin = sphere("Pip", (0, 0, 2.45), (1.21, .94, .84))
    mat = material_recipe.apply_base(ctx, color=(.085, .48, .28), metallic=0, roughness=.43, resolution=size)
    mat.name = "Skin"
    layer = material_recipe.insert_layer(mat, "Dappled freckles")
    layer.color, layer.roughness, layer.height = (.025, .24, .12), .56, .055
    dots = np.cos(36*math.pi*u)*np.cos(21*math.pi*v)
    mark(layer, {1001: np.clip((dots-.79)*14, 0, 1)*np.clip((v-.43)*8, 0, 1)})
    bpy.ops.material.export_preset(preset='PBR')
    body = sphere("Twill", (0, 0, 1.26), (.85, .72, .91))
    material_graph_paint.apply(ctx, material_examples.fabric(), insert=False, resolution=size)
    body.active_material.name = 'Twill'
    bpy.ops.material.export_preset(preset='GLTF')
    cups = []
    for side in (-1, 1):
        cup = sphere("Cup", (1.13*side, 0, 2.45), (.24, .54, .55))
        if side > 0:
            for loop in cup.data.uv_layers.active.uv:
                loop.vector.x += 2.
        cups.append(cup)
    cups[0].select_set(True)
    bpy.ops.object.join()
    headset = ctx.object
    headset.name = 'Headset'
    headset.data.materials.append(material("Enamel", (.82, .18, .016)))
    stack = headset.active_material.paint_stack
    stack.resolution = size
    stack.tile_list = '1001,1003'
    assert bpy.ops.material.paint_stack_setup(editable=True) == {'FINISHED'}
    layer = stack.active
    layer.name, layer.fill, layer.color = "Brass", True, (.62, .31, .035)
    layer.metallic, layer.roughness = .92, .23
    layer = material_recipe.insert_layer(stack.id_data, "Chipped lacquer")
    layer.color, layer.roughness, layer.metallic, layer.height = (.91, .126, .017), .32, .46, .22
    mark(layer, {n: np.clip((np.cos(v*10*math.pi)-.83+.08*np.sin(u*math.pi*24+n*4))*-10, 0, 1)
                 for n in (1001, 1003)})
    bpy.ops.material.export_preset(preset='UNREAL')
    bpy.ops.mesh.primitive_plane_add(size=.54, location=(0, -.735, 1.27), rotation=(math.pi/2, 0, 0))
    badge = ctx.object
    badge.name = 'Star'
    mat = material_recipe.apply_base(ctx, color=(1., .58, .062), metallic=.22, roughness=.41, resolution=size)
    mat.name = 'Star'
    angle = np.arctan2(v-.5, u-.5)
    radius = np.hypot(u-.5, v-.5)
    mask = np.clip((.31+.128*np.sin(5*angle)-radius)*size, 0, 1)
    mark(mat.paint_stack.active, {1001: mask})
    texture = next(n for n in mat.node_tree.nodes if n.get('paint_role') == 'canvas')
    mat.node_tree.links.new(texture.outputs['Alpha'], paint_stack.principled(mat).inputs['Alpha'])
    bpy.ops.material.export_preset(preset='UNLIT')
    for s in (-1, 1):
        sphere("Eye arch", (s*.50, -.36, 2.99), (.48, .49, .47), teal)
        sphere("Eye", (s*.50, -.755, 3.03), (.324, .194, .335), sky)
        sphere("Iris", (s*.48, -.92, 3.03), (.183, .091, .218), black)
        sphere("Glint", (s*.48-.056, -1.006, 3.122), (.043, .021, .049), sky)
        sphere("Cheek", (s*.71, -.737, 2.473), (.163, .075, .085), orange)
        sphere("Nose", (s*.119, -.934, 2.57), (.026, .016, .038), black)
        sphere("Cuff", (s*.823, -.001, 1.189), (.239, .291, .477), navy).rotation_euler.y = -.36*s
        sphere("Hand", (s*.985, -.118, .871), (.246, .289, .242), teal)
        sphere("Foot", (s*.439, -.18, .385), (.394, .565, .249), teal)
        sphere("Ear cushion", (s*1.065, 0, 2.45), (.141, .568, .581), navy)
        sphere("Ear dial", (s*1.322, 0, 2.45), (.094, .313, .313), brass)
    curve = bpy.data.curves.new("Smile", 'CURVE')
    curve.dimensions, curve.bevel_depth, curve.bevel_resolution = '3D', .022, 5
    points = curve.splines.new('POLY').points
    points.add(30)
    for p, x in zip(points, np.linspace(-.344, .344, 31)):
        z = 2.247 + x*x*.77
        p.co = (x, -.94*math.sqrt(1-(x/1.21)**2-((z-2.45)/.84)**2), z, 1.)
    mouth = bpy.data.objects.new("Smile", curve)
    ctx.collection.objects.link(mouth)
    curve.materials.append(black)
    bpy.ops.mesh.primitive_cylinder_add(vertices=96, radius=1.55, depth=.15, location=(0, 0, .068))
    ctx.object.data.materials.append(navy)
    ctx.object.modifiers.new("Round", 'BEVEL').width = .043
    bpy.ops.mesh.primitive_plane_add(size=200)
    ctx.object.data.materials.append(material("Studio", (.47, .51, .59)))
    for position, watts, hue in [((-3., -4., 7.), 730, (1., .92, .82)), ((3., 1., 5.), 540, (.77, .91, 1.))]:
        bpy.ops.object.light_add(type='AREA', location=position)
        light = ctx.object
        light.data.energy, light.data.size, light.data.color = watts, 4, hue
        light.rotation_euler = (Vector((0, 0, 1.7))-light.location).to_track_quat('-Z', 'Y').to_euler()
    bpy.ops.object.camera_add(location=(3.1, -9., 4.12))
    camera = ctx.scene.camera = ctx.object
    camera.rotation_euler = (Vector((0, 0, 1.77))-camera.location).to_track_quat('-Z', 'Y').to_euler()
    camera.data.type, camera.data.ortho_scale = 'ORTHO', 4.4
    bpy.ops.object.select_all(action='DESELECT')
    for part in (skin, body, headset, badge):
        part.select_set(True)
    ctx.view_layer.objects.active = skin
    ctx.view_layer.update()
    scene = ctx.scene
    scene.render.engine = 'CYCLES'
    scene.cycles.device, scene.cycles.samples = 'CPU', 12
    scene.render.resolution_x = scene.render.resolution_y = 840
    scene.render.resolution_percentage = 100
    scene.world = bpy.data.worlds.new("Sky")
    scene.world.color = (.35, .39, .47)
    for area in ctx.screen.areas:
        if area.type == 'VIEW_3D':
            space = area.spaces.active
            space.overlay.show_overlays = False
            space.region_3d.view_perspective = 'CAMERA'
            space.shading.type = 'MATERIAL'


def test(folder, review):
    build(256 if review else 96)
    path = folder/'Pip.blend'
    bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True)
    bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False)
    directory, warnings = batch.publish(bpy.context, folder, 'SELECTED')
    entries = json.loads((directory/'manifest.json').read_text())['files']
    assert len(entries) == 15 and not warnings, warnings
    pixels = {f['file']: read(directory/f['file']) for f in entries}
    star = pixels['Star_BaseColor.1001.png']
    assert star[..., 3].max() == 1 and star[..., 3].min() == 0
    assert np.ptp(pixels['Twill_ORM.1001.png'][..., 1]) > .02
    skin = pixels['Skin_BaseColor.1001.png']
    np.testing.assert_allclose(skin[:, 0], skin[:, -1], atol=.002)
    for tile in (1001, 1003):
        data = pixels[f'Enamel_ORM.{tile}.png']
        assert np.ptp(data[..., 1]) > .05 and np.ptp(data[..., 2]) > .35
        normal = pixels[f'Enamel_Normal.{tile}.png']
        assert normal[..., 2].min() > .85 and np.ptp(normal[..., 1]) > .01
        stack = bpy.data.materials['Enamel'].paint_stack
        from bl_operators import material_delivery
        fields = material_delivery.inputs(stack, tile)
        dy = np.gradient(fields['height'][..., 0], axis=0)
        assert np.sum((normal[..., 1]-.5)*dy) > 0
    if review:
        bpy.context.scene.render.filepath = str(folder/'Pip.png')
        bpy.ops.render.render(write_still=True)
    print("PASS four sets, five UDIMs, fifteen files, seam, alpha, roughness and normal Y")


def live(ctx, window, shot, key, folder):
    build(128)
    yield 2.
    for factor in (1., 1.25):
        ctx.preferences.view.ui_scale = factor
        yield .45
        with window('VIEW_3D'):
            bpy.ops.material.export_template('INVOKE_DEFAULT', directory=str(folder/'Character'), scope='SELECTED')
        yield .45
        shot(str(factor))
        key('ESC')
        yield .4


if __name__ == '__main__':
    if '--' in sys.argv:
        folder = Path(sys.argv[-1])
        folder.mkdir(exist_ok=True, parents=True)
        test(folder, True)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            test(Path(tmp), False)
