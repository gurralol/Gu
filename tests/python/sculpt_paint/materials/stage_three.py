# SPDX-License-Identifier: GPL-2.0-or-later
"""Paint two fixtures with the offline Core pack. Run in factory Blender with -- <Stage3>.

Requires Stage3/Core and its sibling Scenes from scenes.py. Writes a fresh Projects
directory. Optional second argument selects a separate destination for a repeat run.
"""
from pathlib import Path
import sys
import json

import bpy
import numpy as np
from mathutils import Vector
from bl_operators import material_bake, material_shelf, material_recipe, material_generators
from bl_operators import material_anchors, material_output, paint_maps

sys.path.insert(0, str(Path(__file__).parent))
from shelf import reference
from steel_delivery import pixels, encoded_normal, png_codes, read_png, load_exr, preview, render
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'stylized'))
from strokes import set_image_editor_context_override

SIZE = 1024


def stamps(layer, brush_ref, paths, *, active_brush=False):
    """Pressure samples in the actual 2D Texture Paint editor, in fixture UV coordinates."""
    canvas = layer.coverage
    ctx = bpy.context.copy()
    ctx['screen'] = bpy.data.screens['Texture Paint']
    set_image_editor_context_override(ctx)
    space = ctx['area'].spaces.active
    space.image = canvas
    space.mode = 'PAINT'
    with bpy.context.temp_override(**ctx):
        if active_brush:
            assert bpy.ops.wm.tool_set_by_id(name="builtin.brush") == {'FINISHED'}
        else:
            assert bpy.ops.brush.asset_activate(**brush_ref) == {'FINISHED'}
        brush = bpy.context.tool_settings.image_paint.brush
        assert brush.name == brush_ref['relative_asset_identifier'].split('/')[-1], brush.name
        assert brush.mask_texture.image.packed_file
        settings = bpy.context.tool_settings.image_paint.unified_paint_settings
        settings.color = (1, 1, 1)
        settings.strength = 1.
    for seed, (diameter, path) in enumerate(paths, start=71):
        settings.size = round(diameter * SIZE / 512)
        length = max(3, round(sum(np.linalg.norm(np.subtract(b, a)) for a, b in zip(path, path[1:])) * SIZE))
        knots = np.linspace(0, 1, len(path))
        events = []
        for j, t in enumerate(np.linspace(0, 1, length)):
            u, v = (np.interp(t, knots, values) for values in zip(*path))
            point = ctx['region'].view2d.view_to_region(u, v, clip=False)
            events.append(dict(name=layer.name, mouse=point, mouse_event=point, is_start=j == 0,
                               location=(0, 0, 0), pressure=.72+.28*np.sin(np.pi*t),
                               size=settings.size / 2, time=t, x_tilt=0, y_tilt=0))
        with bpy.context.temp_override(**ctx):
            assert bpy.ops.paint.image_paint(stroke=events, stroke_seed=seed) == {'FINISHED'}
    coverage = pixels(canvas)[..., 3]
    assert np.count_nonzero(coverage) > 10, (layer.name, coverage.max())
    print('Painted', layer.name, int(np.count_nonzero(coverage)), flush=True)
    return coverage.copy()


def add_detail(stack, label, color, brush_ref, paths, *, metallic=0, roughness=.35, height=.025, active_brush=False):
    assert bpy.ops.material.paint_layer_add() == {'FINISHED'}
    layer = stack.active
    layer.name = label
    layer.coverage.name = label + " Coverage"
    layer.color = color
    layer.metallic, layer.roughness, layer.height = metallic, roughness, height
    return stamps(layer, brush_ref, paths, active_brush=active_brush)


def helmet(stack, library):
    group = stack.groups[-1]
    group.wear, group.dirt = .42, .22
    group.color = (.015, .116, .14)
    result = {}
    assert stack.active.recipe_role == 'scratch'
    result['Scratches'] = stamps(stack.active, library['offline-brush-012'], [
        (2, [(.578, .41), (.586, .52), (.599, .58)]),
        (2, [(.582, .395), (.595, .523)]),
        (1, [(.58, .45), (.6, .48)]),
        (2, [(.445, .4), (.44, .47)]),
    ])
    stack.active_index = len(stack.layers)-1
    result['Ivory racing stripe'] = add_detail(
        stack, 'Ivory racing stripe', (.98, .83, .55), library['offline-brush-001'], [
            (23, [(.5, .1), (.5, .91)]), (4, [(.46, .1), (.46, .92)]),
            (4, [(.54, .1), (.54, .92)]),
        ])
    result['Vermilion center'] = add_detail(
        stack, 'Vermilion center', (.95, .09, .018), library['offline-brush-001'], [(8, [(.5, .1), (.5, .91)])])
    return result


def creature(stack, library):
    # A two-tone glazed newt figurine with a dark jade back and warm freckled cheeks.
    for layer, color in zip(stack.layers, (
            (.81, .39, .16), (.014, .26, .21), (.01, .12, .13), (.92, .63, .22)), strict=True):
        layer.color = color
    stack.layers[1].effects[0].threshold = .26
    stack.layers[1].effects[0].width = .39
    stack.layers[-1].opacity = .45
    layer = material_recipe.insert_layer(stack.id_data, 'Soft mottling')
    layer.color = (.157, .51, .28)
    layer.roughness = .33
    layer.opacity = .35
    material_generators.attach(layer, 'SKIN', size=.125, seed=3)
    material_recipe.sync_effects(layer)
    result = {}
    dots = []
    for side in (-1, 1):
        for x, y, d in ((.117, .476, 14), (.16, .503, 8), (.143, .415, 5),
                        (.135, .755, 10), (.081, .79, 6), (.042, .736, 9)):
            u = .5 + x * side
            dots.append((d, [(u, y), (u, y+.005)]))
    result['Gold flecks'] = add_detail(stack, 'Gold flecks', (1., .61, .095), library['offline-brush-001'], dots, metallic=.35)
    result['Smile'] = add_detail(stack, 'Smile', (.003, .026, .025), library['offline-brush-012'], [
        (4, [(.439, .443), (.456, .418), (.485, .407), (.515, .407), (.544, .418), (.561, .443)])
    ], height=-.012)
    return result


def studio(scene, prop):
    obj = bpy.context.object
    for area in bpy.context.screen.areas:
        if area.type == 'VIEW_3D':
            space = area.spaces.active
            space.shading.type = 'MATERIAL'
            space.shading.use_scene_world = True
            space.shading.use_scene_lights = True
        elif area.type == 'PROPERTIES':
            area.spaces.active.context = 'MATERIAL'
    z = min((o.matrix_world @ Vector(v)).z for o in scene.objects if o.type == 'MESH' for v in o.bound_box)
    bpy.ops.mesh.primitive_plane_add(size=200, location=(0, 0, z-.005))
    floor = bpy.context.object
    floor.name = "Studio ground"
    mat = bpy.data.materials.new("Slate blue")
    mat.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value = (.085, .116, .17, 1.)
    floor.data.materials.append(mat)
    floor.select_set(False)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    scene.camera.data.ortho_scale = 3.75 if prop else 4.38
    scene.camera.location = (4.25 if prop else 1.8, -12, 3 if prop else 1.15)
    focus = Vector((0, 0, .23 if prop else -.19))
    scene.camera.rotation_euler = (focus-scene.camera.location).to_track_quat('-Z', 'Y').to_euler()
    scene.world.color = (.25, .31, .46)
    scene.view_settings.look = 'AgX - Medium High Contrast'


def check_exports(path, stack):
    group = preview()
    orm = paint_maps.map_values(stack, 'AO')
    orm[..., 0] = 1-orm[..., 3]*(1-orm[..., 0])
    orm[..., 1] = pixels(group.nodes['roughness'].image)[..., 0]
    orm[..., 2] = pixels(group.nodes['metallic'].image)[..., 0]
    orm[..., 3] = 1
    height = pixels(group.nodes['height'].image)
    expected = dict(color=pixels(group.nodes['color'].image), orm=orm, height=height,
                    normal=encoded_normal(stack, height[..., 0]))
    assert bpy.ops.material.paint_proof(channel='CLOSE') == {'FINISHED'}
    path.mkdir()
    for fmt in ('EXR', 'PNG'):
        stack.export_format = fmt
        assert bpy.ops.material.paint_export(directory=str(path)) == {'FINISHED'}
        directory, = (p for p in path.iterdir() if p.name not in {'EXR', 'PNG'})
        directory = directory.rename(path / fmt)
        assert len(list(directory.iterdir())) == len(expected)
        for key, rgba in expected.items():
            output = directory / (key + '.' + fmt.lower())
            if fmt == 'EXR':
                image = load_exr(output)
                np.testing.assert_allclose(pixels(image), rgba, rtol=0, atol=1e-5)
                bpy.data.images.remove(image)
            else:
                np.testing.assert_allclose(read_png(output, SIZE), png_codes(key, rgba), rtol=0, atol=1)


def project(folder, source, recipe, decorate, library, title):
    assert bpy.ops.wm.open_mainfile(filepath=str(source)) == {'FINISHED'}
    ctx = bpy.context
    studio(ctx.scene, decorate == helmet)
    ctx.preferences.experimental.use_3d_texture_paint = False
    ctx.object.active_material.paint_stack.resolution = SIZE
    assert bpy.ops.paint.texture_paint_toggle() == {'FINISHED'}

    print('Applying', recipe, flush=True)
    assert bpy.ops.material.paint_asset(**library[recipe]) == {'FINISHED'}
    assert bpy.ops.paint.texture_paint_toggle() == {'FINISHED'}
    stack = ctx.object.active_material.paint_stack
    assert stack.version == 2 and stack.resolution == SIZE
    assert stack.maps
    painted = decorate(stack, library)
    material_anchors.flush()
    old = {entry.name: entry.image.session_uid for entry in stack.maps}
    settings = ctx.scene.material_bake
    settings.use_position = settings.use_cavity = True
    settings.samples = 4
    settings.radius = 5
    print('Rebaking', flush=True)
    results = material_bake.bake(ctx)
    assert results['maps'] == 5
    assert all(stack.maps[role].image.session_uid != uid for role, uid in old.items())
    assert material_bake.bake(ctx)['skipped'] == 5

    def verify():
        current = bpy.context.object.active_material.paint_stack
        material_output.validate_output(current, bpy.context)
        assert len(current.maps) == 5
        assert all(m.image.packed_file and not m.stale for m in current.maps)
        for name, mask in painted.items():
            layer, = (l for l in current.layers if l.name == name)
            np.testing.assert_array_equal(pixels(layer.coverage)[..., 3], mask)
        return current

    verify()
    path = folder / (title + '.blend')
    assert bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False) == {'FINISHED'}
    stack = verify()
    assert all(not l.coverage.library and l.coverage.packed_file for l in stack.layers)
    check_exports(folder / title, stack)
    render(folder / (title + '.png'))
    print('PASS', title, flush=True)
    return dict(material=recipe, size=SIZE, maps=results,
                painted_pixels={name: int(np.count_nonzero(mask)) for name, mask in painted.items()})


def build(root, folder):
    folder.mkdir(exist_ok=True)
    if any(folder.iterdir()):
        raise ValueError(f"Choose an empty output folder: {folder}")
    core = root / 'Core'
    assets = material_shelf.register_library(bpy.context, core)
    entries = material_shelf.checked_pack(core)['items']
    library = {item['id']: reference(assets, item) for item in entries}
    report = {}
    for scene, uid, fn, title in (
            ('helmet', 'offline-smart-001', helmet, 'Racing Helmet'),
            ('creature', 'offline-smart-005', creature, 'Jade Newt')):
        report[title] = project(folder, root.parent / 'Scenes' / (scene+'.blend'), uid, fn, library, title)
    (folder / 'checks.json').write_text(json.dumps(report, indent=2)+'\n')


if __name__ == '__main__':
    args = [Path(p).resolve() for p in sys.argv[sys.argv.index('--')+1:]]
    build(args[0], args[1] if len(args) > 1 else args[0] / 'Projects')
