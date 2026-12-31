# SPDX-License-Identifier: GPL-2.0-or-later
"""Reopen material examples and exercise their editable inputs. Run Blender with -- Stage5 theme."""
import json
from pathlib import Path
import sys

import bpy
import numpy as np
from bl_operators import material_eval, material_pack as pack


def scene_check(root, theme):
    directory = root / 'Examples'
    path = directory / (theme + '.blend')
    assert not bpy.app.online_access
    report = pack.validate_pack(root / 'Packs' / theme, app_version=bpy.app.version)
    bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False)
    assert not bpy.data.libraries
    scene = bpy.context.scene
    used = list(scene['gu_catalog_examples'])
    assert used and set(used) <= {item['id'] for item in report['items']}
    out = root / 'Probes'
    out.mkdir(exist_ok=True)
    evidence = dict(assets=used, scene=pack.file_digest(path), renders={})
    for engine in ('CYCLES', 'BLENDER_EEVEE'):
        source = directory / (theme + '-' + engine + '.png')
        evidence['renders'][engine] = pack.file_digest(source)
        pixels(source)
    scene.render.engine = 'CYCLES'
    scene.render.resolution_percentage = 70
    scene.cycles.samples = 5
    result = globals()[theme](scene, out)
    assert evidence['scene'] == pack.file_digest(path)
    evidence['check'] = result
    (out / (theme + '.json')).write_text(json.dumps(evidence, indent=2))
    print("PASS", theme, len(report['items']), used, result)


def pixels(path):
    img = bpy.data.images.load(str(path))
    try:
        values = np.empty(img.size[0] * img.size[1] * 4, np.float32)
        img.pixels.foreach_get(values)
        rgb = values.reshape(-1, 4)[:, :3].copy()
        assert np.isfinite(rgb).all() and rgb.std() > .025
        return rgb
    finally:
        bpy.data.images.remove(img)


def frame(scene, out, title):
    path = out / (title + '.png')
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)
    return pixels(path)


def signal(obj):
    values, alpha = material_eval.evaluate(obj.active_material.paint_stack, 'color', obj=obj)
    assert np.isfinite(values).all() and alpha.max() > .3
    return values.copy()


def industrial(scene, out):
    obj = scene.objects['Compressor']
    stack = obj.active_material.paint_stack
    assert len(stack.layers) >= 4
    worn = signal(obj)
    for layer in list(stack.layers)[1:]:
        layer.visible = False
    bare = signal(obj)
    assert scene.objects['Inspection light'] and np.max(np.abs(worn - bare)) > .1
    panel = scene.objects['Brushed panel']
    tree = panel.active_material.node_tree
    bsdf = tree.nodes['Principled BSDF']
    bump = bsdf.inputs['Normal'].links[0].from_node
    assert bump.type == 'BUMP' and bump.inputs['Height'].is_linked
    assert any(mod.type == 'WEIGHTED_NORMAL' for mod in panel.modifiers)
    scene.camera.data.ortho_scale = 3.8
    clean = frame(scene, out, 'industrial-clean')
    bump.inputs['Strength'].default_value = 0
    smooth = frame(scene, out, 'industrial-smooth')
    change = float(np.mean(np.abs(clean - smooth)))
    assert change > .0005
    return dict(surface_change=float(np.mean(np.abs(worn-bare))), panel_normal_change=change)


def nature(scene, out):
    wall, slate = scene.objects['Garden wall'], scene.objects['Runoff']
    for n in (1, 3, 8):
        tile = scene.objects[f"Sandstone · {n} repeats"]
        nodes = tile.active_material.node_tree.nodes
        mapping = next(node for node in nodes if node.type == 'VECT_MATH')
        assert mapping.inputs['Scale'].default_value == n
        assert all(node.inputs[0].is_linked for node in nodes if node.type == 'TEX_IMAGE')
    changes = {}
    for obj, title in ((wall, 'Growth'), (slate, 'Water')):
        masked = signal(obj)
        layer = next(layer for layer in obj.active_material.paint_stack.layers if layer.name == title)
        layer.visible = False
        difference = float(np.max(np.abs(masked - signal(obj))))
        assert difference > .01, (title, difference)
        changes[title] = difference
        layer.visible = True
    camera = scene.camera
    camera.data.type = 'PERSP'
    camera.data.lens = 52
    aim = camera.location.copy()
    aim.z = 1.53
    aim.x = aim.y = 0
    direction = (camera.location - aim).normalized()
    for distance in (7, 11, 17):
        camera.location = aim + distance * direction
        frame(scene, out, 'nature-distance-' + str(distance))
    return dict(distances=[7, 11, 17], repeats=[1, 3, 8], changes=changes)


def character(scene, out):
    from bl_operators import paint_stack
    head = scene.objects['Messenger']
    pouch = next(obj for obj in scene.objects if obj.name.startswith('Side pouch'))
    stack = pouch.active_material.paint_stack
    numbers = list(paint_stack.tile_numbers(stack))
    assert numbers == [1001, 1003]
    thread = next(layer for layer in stack.layers if layer.name == 'Thread')
    assert thread.coverage.packed_file
    samples = [paint_stack.coverage_alpha(thread.coverage, 128, n) for n in numbers]
    np.testing.assert_array_equal(*samples)
    assert samples[0][88, 0] > .5 and samples[0][88, -1] < .1 and np.max(samples[0][:80]) == 0
    assert head.data.uv_layers.active and scene.objects['Courier bag'].data.uv_layers.active
    assert np.ptp(signal(head)) > .1 and np.ptp(signal(scene.objects['Courier bag'])) > .1
    measures = []
    for n in (1, 24, 48):
        scene.frame_set(n)
        current = head.evaluated_get(bpy.context.evaluated_depsgraph_get())
        measures.append(max(v.co.z for v in current.data.vertices))
        if n == 24:
            frame(scene, out, 'character-curious')
    assert measures[1] > measures[0] and abs(measures[0]-measures[-1]) < 1e-5
    return dict(tiles=numbers, pose_heights=measures, painted_pixels=int(np.count_nonzero(samples[0])))


def stylized(scene, out):
    obj = scene.objects['Night elixir']
    mat = obj.active_material
    stack = mat.paint_stack
    accent = scene.objects['Moon Medallion'].active_material.node_tree.nodes['Principled BSDF']
    assert accent.inputs['Emission Color'].is_linked and accent.inputs['Emission Strength'].default_value > 0
    lit = frame(scene, out, 'stylized-lit')
    glow = signal(obj)
    for layer in stack.layers:
        if layer.name in {'Flare', 'Edge'}:
            layer.visible = False
    neutral = signal(obj)
    assert np.max(np.abs(neutral-glow)) > .1
    # Compare the evaluated color directly, independent of physical highlights on the flask.
    flat = bpy.data.materials.new("Unlit proof")
    tree = flat.node_tree
    lamp = tree.nodes.new('ShaderNodeEmission')
    tex = tree.nodes.new('ShaderNodeTexImage')
    tree.links.new(tex.outputs['Color'], lamp.inputs['Color'])
    tree.links.new(lamp.outputs[0], tree.get_output_node('ALL').inputs['Surface'])
    obj.active_material = flat
    views = []
    for title, field in (('stylized-baked', glow), ('stylized-neutral', neutral)):
        image = bpy.data.images.new(title, field.shape[1], field.shape[0], float_buffer=True)
        rgba = np.ones((*field.shape[:2], 4), np.float32)
        rgba[:, :, :3] = field[:, :, :3]
        image.pixels.foreach_set(rgba.ravel())
        image.update()
        tex.image = image
        views.append(frame(scene, out, title))
    changes = [float(np.mean(np.abs(a-b))) for a, b in ((lit, views[0]), tuple(views))]
    assert min(changes) > .0005, changes
    return dict(lighting_difference=changes[0], baked_difference=changes[1])


if __name__ == '__main__':
    args = sys.argv[sys.argv.index('--') + 1:]
    scene_check(Path(args[0]), args[1])
