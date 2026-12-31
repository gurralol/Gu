# SPDX-License-Identifier: GPL-2.0-or-later
"""Run in factory Blender with -- <Stage5/Integrations> [Stage3].

Uses the existing Core brushes and Jade Newt. Correction paths are authored in UV
and replayed as pressure samples through Blender's 2D Texture Paint operator.
"""
import json
from pathlib import Path
import sys

import bpy
import numpy as np
from bl_operators import material_designer as md, material_templates, material_shelf
from bl_operators import material_graph_paint, material_eval, paint_maps

sys.path.insert(0, str(Path(__file__).parent))
from stage_three import reference, pixels, add_detail


def gouache():
    tree = material_templates.create('ILLUSTRATION')
    controls = {node.op: node for node in tree.nodes if hasattr(node, 'op')}
    palette = controls['PAINT_PALETTE']
    palette.inputs['Shadows'].default_value = (.012, .027, .11, 1.)
    palette.inputs['Midtones'].default_value = (.032, .37, .33, 1.)
    palette.inputs['Lights'].default_value = (.96, .77, .23, 1.)
    controls['PAINT_FIBERS'].p_Pitch = 7.
    controls['PAINT_LIGHT'].p_Edge = .13
    controls['PAINT_LIGHT'].p_Threshold = .83
    for p in md.parameters(tree):
        if p.name in {'Palette Influence', 'Highlights', 'Fiber Strength'}:
            p.value = {'Palette Influence': .35, 'Highlights': .23, 'Fiber Strength': .62}[p.name]
    return tree


def corrections(stack, brush):
    # The small smile accent follows the old mouth line, with two matching cheek flicks.
    dashes = [(3, [(.458, .398), (.477, .392), (.503, .389), (.526, .392), (.544, .399)])]
    blush = []
    for side in (-1, 1):
        for x, y, d in ((.101, .447, 7), (.121, .445, 5), (.143, .456, 3)):
            blush.append((d, [(.5+side*x, y), (.5+side*(x+.007), y+.021)]))
        for x, y, d in ((.084, .59, 5), (.105, .574, 3)):
            dashes.append((d, [(.5+side*x, y), (.5+side*(x+.012), y+.009)]))
    samples = {}
    for name, color, paths in (("Rose cheek strokes", (.92, .17, .095), blush),
                               ("Smile and eye accents", (1., .72, .24), dashes)):
        samples[name] = add_detail(stack, name, color, brush, paths, roughness=.71, height=.001, active_brush=True)
        stack.active.coverage.pack()
    return samples


def render(folder, engine):
    scene = bpy.context.scene
    scene.render.engine = engine
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    scene.cycles.samples = 16
    scene.eevee.taa_render_samples = 96
    path = folder / ("15.6-" + engine + ".png")
    scene.render.filepath = str(path)
    assert bpy.ops.render.render(write_still=True) == {'FINISHED'}
    image = bpy.data.images.load(str(path), check_existing=False)
    rgb = pixels(image)[..., :3]
    assert np.isfinite(rgb).all() and rgb.std() > .04
    bpy.data.images.remove(image)
    return dict(mean=float(rgb.mean()), deviation=float(rgb.std()))


def build(folder, root):
    ctx = bpy.context
    source = root / 'Projects' / 'Jade Newt.blend'
    assert bpy.ops.wm.open_mainfile(filepath=str(source), load_ui=False) == {'FINISHED'}
    core = root/'Core'
    assets = material_shelf.register_library(ctx, core)
    brush = reference(assets, next(i for i in material_shelf.checked_pack(core)['items']
                                   if i['id'] == 'offline-brush-012'))
    stack = ctx.object.active_material.paint_stack
    for layer in stack.layers:
        layer.roughness = .71
        layer.metallic = 0.
    stack.light_direction = (-.32, -.66, .72)
    stack.map_type = 'LIGHT'
    assert bpy.ops.material.paint_map_bake() == {'FINISHED'}
    light = paint_maps.map_values(stack, 'LIGHT')
    assert light[..., 0].max() > .9
    tree = gouache()
    md.activate(ctx, tree)
    layer = md.apply(ctx, tree, kind='filter')
    stack = layer.id_data.paint_stack
    before = material_eval.evaluate(stack, 'color')[0].copy()
    ctx.preferences.experimental.use_3d_texture_paint = False
    assert bpy.ops.paint.texture_paint_toggle() == {'FINISHED'}
    area = next(a for a in ctx.screen.areas if a.type == 'VIEW_3D')
    with ctx.temp_override(area=area, region=next(r for r in area.regions if r.type == 'WINDOW')):
        assert bpy.ops.brush.asset_activate(**brush) == {'FINISHED'}
    samples = corrections(stack, brush)
    assert bpy.ops.paint.texture_paint_toggle() == {'FINISHED'}
    after = material_eval.evaluate(stack, 'color')[0].copy()
    assert np.max(np.abs(after-before)) > .1
    stack.id_data.name = "Lit Gouache · Newt"
    path = folder / 'Lit Gouache.blend'
    assert bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True) == {'FINISHED'}
    assert bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False) == {'FINISHED'}
    stack = ctx.object.active_material.paint_stack
    layer = next(layer for layer in stack.layers if layer.get('graph_source'))
    material_graph_paint.refresh(ctx, layer)
    np.testing.assert_allclose(material_eval.evaluate(stack, 'color')[0], after, atol=1e-5)
    for name, expected in samples.items():
        current = next(layer for layer in stack.layers if layer.name == name)
        np.testing.assert_array_equal(pixels(current.coverage)[..., 3], expected)
    report = {'corrected_pixels': {k: int(np.count_nonzero(v)) for k, v in samples.items()}}
    for engine in ('CYCLES', 'BLENDER_EEVEE'):
        report[engine] = render(folder, engine)
    (folder/'15.6-character.json').write_text(json.dumps(report, indent=2))
    print("PASS Lit Gouache, baked highlight and stroke preservation, Eevee and Cycles", report)


if __name__ == '__main__':
    args = [Path(p).resolve() for p in sys.argv[sys.argv.index('--')+1:]]
    build(args[0], args[1] if len(args) > 1 else args[0].parents[1]/'Stage3')
