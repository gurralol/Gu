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


if __name__ == '__main__':
    args = sys.argv[sys.argv.index('--') + 1:]
    scene_check(Path(args[0]), args[1])
