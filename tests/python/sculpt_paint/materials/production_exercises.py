# SPDX-License-Identifier: GPL-2.0-or-later
"""Measure operator execution in factory sessions. These are not human task or display timings."""
import json
from pathlib import Path
import sys
from time import perf_counter
import bpy
import numpy as np
from bl_operators import material_eval as ev, material_designer as md, material_graph_paint as graph
from bl_operators import material_history as h, material_delivery_batch as delivery, material_parameters as controls
sys.path.insert(0, str(Path(__file__).parent))
from delivery_character import build
from steel_test import stack, view, samples, activate, paint, scratch

ctx = bpy.context


def steel(progress):
    stack().resolution = 256
    assert bpy.ops.material.apply_steel() == {'FINISHED'}
    progress("first_material")
    with ctx.temp_override(**view()):
        bpy.ops.view3d.view_axis(type='FRONT')
        bpy.ops.view3d.view_selected()
    bpy.ops.paint.texture_paint_toggle()
    bpy.ops.material.paint_stack_select()
    area = view()
    activate(area, "Gouache")
    assert bpy.ops.material.paint_record() == {'FINISHED'}
    region = area['region']
    events = samples(lambda x, y: (region.width*x, region.height*y), "curve", 96)
    paint(area, events)
    assert scratch().max() > .1
    assert bpy.ops.material.paint_record() == {'FINISHED'}
    assert bpy.ops.material.paint_record() == {'CANCELLED'}
    progress("raster_capture_required")
    assert bpy.ops.material.stroke_checkpoint() == {'FINISHED'}
    assert bpy.ops.material.paint_record() == {'FINISHED'}
    bpy.ops.paint.texture_paint_toggle()
    token = h.signature(stack().active.coverage)
    stack().groups[0].wear = .7
    assert bpy.ops.material.recipe_rebake() == {'FINISHED'}
    assert h.signature(stack().active.coverage) == token
    progress("recovered")


def authored(progress):
    tree = md.new("Slate blue glaze")
    noise = md.add(tree, "GRUNGE", Scale=12, Octaves=3, Seed=23)
    key = md.expose(noise, "Scale", name="Grain", minimum=4, maximum=24)
    tint = md.add(tree, "GRADIENT_MAP", Low=(.01, .04, .08, 1.), Mid=(.04, .19, .23, 1.),
                  High=(.43, .64, .79, 1.))
    md.link(tree, noise, "Height", tint, "Value")
    md.output(tree, tint, 'Color', 'color')
    md.output(tree, noise, 'Height', 'height')
    md.output(tree, md.add(tree, "CONSTANT", Value=.2), 0, 'roughness')
    layer = md.apply(ctx, tree, resolution=256)
    progress("first_material")
    before = ev.evaluate(stack(), "color")[0]
    try:
        controls.checked(key, 37)
    except ValueError:
        progress("outside_control_range")
    else:
        raise AssertionError("Out-of-range value accepted")
    layer[key.uid] = 18.
    graph.refresh(ctx, layer)
    assert np.abs(before-ev.evaluate(stack(), "color")[0]).max() > .02
    progress("recovered")


def character(progress):
    source = ctx.object
    group = list(ctx.selected_objects)
    bpy.ops.object.select_all(action='DESELECT')
    source.select_set(True)
    ctx.view_layer.objects.active = source
    assert bpy.ops.material.paint_transfer() == {'CANCELLED'}
    progress("missing_destination")
    dest = source.copy()
    dest.data = source.data.copy()
    ctx.collection.objects.link(dest)
    dest.select_set(True)
    for loop in dest.data.uv_layers.active.uv:
        loop.vector.x = 1.-loop.vector.x
    ctx.view_layer.update()
    assert bpy.ops.material.paint_transfer(mode='TOPOLOGY') == {'FINISHED'}
    progress("first_material")
    assert bpy.ops.material.transfer_review(action='ACCEPT') == {'FINISHED'}
    source.hide_render = True
    source.hide_set(True)
    for obj in group:
        if obj != source:
            obj.select_set(True)
    dest.active_material.name = "Transferred skin"
    assert np.ptp(ev.evaluate(stack(), "color")[0]) > .1
    progress("recovered")


def run(folder, count):
    results = []
    for name, action in [('Steel', steel), ('Author', authored), ('Pip', character)]:
        for i in range(count):
            bpy.ops.wm.read_factory_settings()
            if action == character:
                build(256)
            log = {}
            start = perf_counter()
            action(lambda stage: log.update({stage: round((perf_counter()-start)*1000, 3)}))
            if action == character and i == 0:
                bpy.ops.wm.save_as_mainfile(filepath=str(folder/'Pip Transfer.blend'), compress=True)
            if action != character:
                assert bpy.ops.material.export_preset(preset='PBR') == {'FINISHED'}
            directory, warnings = delivery.publish(ctx, folder, 'SELECTED' if action == character else 'ACTIVE')
            log["exported"] = round((perf_counter()-start)*1000, 3)
            entries = json.loads((directory/'manifest.json').read_text())['files']
            assert len(entries) == 15 if action == character else bool(entries)
            if action == character:
                assert any(f["material"] == "Transferred skin" for f in entries)
            results.append(dict(exercise=name, trial=i, cumulative_ms=log, files=len(entries),
                                directory=directory.name, warnings=list(warnings)))
            print("PASS", name, i, log, flush=True)
    (folder/'tasks.json').write_text(json.dumps(results, indent=2)+'\n')


if __name__ == '__main__':
    dest = Path(sys.argv[-1])
    dest.mkdir(parents=True, exist_ok=True)
    run(dest, 4)
