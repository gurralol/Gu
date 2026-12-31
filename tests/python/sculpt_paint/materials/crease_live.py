# SPDX-License-Identifier: GPL-2.0-or-later
"""Foreground Material Paint walkthrough. Run with --enable-event-simulate -P SCRIPT -- OUTPUT_DIR."""
from pathlib import Path
import sys
import traceback

import bpy
import numpy as np
from bl_operators import material_eval, material_view
from bl_operators.material_workspace import area_of

ctx = bpy.context
out = Path(sys.argv[-1])


def shot(name):
    bpy.ops.screen.screenshot(filepath=str(out / (name + ".png")))


def tray():
    obj = ctx.object
    mat = obj.active_material
    mesh = bpy.data.meshes.new("Recessed tray")
    vertices = [(s*x, s*y, z) for s, z in ((1, -.4), (1, .4), (.68, .4), (.68, .16))
                for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    faces = [(3, 2, 1, 0), (12, 13, 14, 15)]
    for base in (0, 4, 8):
        for i in range(4):
            a, b = base+i, base+(i+1) % 4
            faces.append((a, b, b+4, a+4))
    mesh.from_pydata(vertices, [], faces)
    obj.data = mesh
    mesh.materials.append(mat)
    mesh.update()
    ctx.view_layer.update()
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.uv.smart_project(island_margin=.012)
    bpy.ops.object.mode_set(mode='OBJECT')
    assert mesh.uv_layers.active
    return mat.paint_stack


def run():
    for value in ('PRESS', 'RELEASE'):
        ctx.window.event_simulate(type='ESC', value=value)
    yield .45
    stack = tray()
    assert bpy.ops.material.paint_workspace() == {'FINISHED'}
    yield 1.4
    props = area_of(ctx.screen, 'PROPERTIES')
    image = area_of(ctx.screen, 'IMAGE_EDITOR').spaces.active
    stack.resolution = 1024
    assert bpy.ops.material.paint_stack_setup(editable=True) == {'FINISHED'}
    layer = stack.active
    layer.fill = True
    layer.color = (.89, .26, .04)
    layer.low_color = (.24, .04, .005)
    layer.color_settings.pattern = 'GRAIN'
    layer.height_settings.pattern_source = 'color'
    layer.height = .08
    yield .6
    assert not stack.maps
    bpy.ops.ed.undo_push(message="Before Recess Depth")
    assert bpy.ops.material.paint_generator('EXEC_DEFAULT', True, generator='RECESS') == {'FINISHED'}
    yield .4
    assert bpy.ops.ed.undo() == {'FINISHED'}
    yield .45
    assert not ctx.object.active_material.paint_stack.active.effects
    assert bpy.ops.ed.redo() == {'FINISHED'}
    yield .45
    stack = ctx.object.active_material.paint_stack
    layer = stack.active
    image = area_of(ctx.screen, 'IMAGE_EDITOR').spaces.active
    props = area_of(ctx.screen, 'PROPERTIES')
    effect = layer.effects[0]
    effect.crease_radius = 18
    yield .85
    shot('recess')
    from bl_operators import material_anchors, material_effects
    assert bpy.ops.material.paint_effect(kind='PAINT') == {'FINISHED'}
    paint_uid = layer.edit_effect
    assert paint_uid in material_effects.live_paint(layer)
    yield .85
    for enabled in (True, False, True):
        layer.effects[0].enabled = enabled
        yield .65
        generation = material_anchors._jobs.generation
        yield .45
        assert material_anchors._jobs.generation == generation, "Idle geometry refresh loop"
    effect = layer.effects[0]
    assert bpy.ops.material.paint_effect_remove(uid=paint_uid) == {'FINISHED'}
    effect = layer.effects[0]
    yield .45
    assert image.image == layer.coverage
    before = material_eval.effective_mask(stack, layer)
    assert 0 < before.mean() < .2
    assert bpy.ops.material.inspect_crease(uid=effect.uid) == {'FINISHED'}
    yield .5
    assert material_view.crease_view(ctx)[1] == 'crease:' + effect.uid
    shot('cavity')
    assert image.mode == 'VIEW' and image.image != layer.coverage
    np.testing.assert_allclose(material_eval._read(image.image, 1024, 1001),
                               material_view.preview(stack, 'crease:' + effect.uid, 1001, full=True))
    ctx.scene.material_bake.inspect_map = 'CAVITY'
    assert bpy.ops.material.inspect_bake() == {'FINISHED'}
    assert image.image == stack.maps['CAVITY'].image
    yield .4
    shot('baked')
    assert bpy.ops.material.inspect_bake() == {'FINISHED'}
    assert image.image == layer.coverage and image.mode == 'PAINT'
    image.use_image_pin = True
    assert bpy.ops.material.inspect_bake() == {'FINISHED'}
    assert image.image == layer.coverage
    assert bpy.ops.material.inspect_bake() == {'FINISHED'}
    image.use_image_pin = False
    assert bpy.ops.material.inspect_crease(uid=effect.uid) == {'FINISHED'}
    effect.crease_radius = 6
    yield .65
    shot('narrow')
    assert material_eval.effective_mask(stack, layer).sum() < before.sum()
    assert bpy.ops.material.inspect_crease(uid=effect.uid) == {'FINISHED'}
    assert material_view.crease_view(ctx)[1] == 'MATERIAL'
    assert image.image == layer.coverage
    assert bpy.ops.material.paint_effect_remove(uid=effect.uid) == {'FINISHED'}
    assert bpy.ops.material.paint_generator(generator='EDGE_BREAK') == {'FINISHED'}
    effect = layer.effects[0]
    effect.noise = 0
    effect.crease_radius = 12
    yield .8
    shot('edges')
    ctx.preferences.view.ui_scale = 1.25
    yield .65
    assert bpy.ops.material.inspect_crease(uid=effect.uid) == {'FINISHED'}
    yield .55
    shot('curvature')
    assert image.mode == 'VIEW' and image.image != layer.coverage
    np.testing.assert_allclose(material_eval._read(image.image, 1024, 1001),
                               material_view.preview(stack, 'crease:' + effect.uid, 1001, full=True))
    assert bpy.ops.material.paint_effect_remove(uid=effect.uid) == {'FINISHED'}
    yield .8
    assert material_view.crease_view(ctx)[1] == 'MATERIAL'
    assert not stack.active.effects
    assert image.image == layer.coverage
    bpy.ops.ed.undo_push(message="Before direct mask")
    assert bpy.ops.material.paint_mask_source('EXEC_DEFAULT', True, role='CAVITY') == {'FINISHED'}
    yield .45
    assert bpy.ops.ed.undo() == {'FINISHED'}
    yield .45
    assert not ctx.object.active_material.paint_stack.active.effects
    assert bpy.ops.ed.redo() == {'FINISHED'}
    yield .6
    stack = ctx.object.active_material.paint_stack
    layer = stack.active
    uid = layer.selected_effect
    image = area_of(ctx.screen, 'IMAGE_EDITOR').spaces.active
    assert bpy.ops.material.paint_mask_source(role='FOLDER') == {'FINISHED'}
    assert bpy.ops.material.paint_effect(kind='PAINT') == {'FINISHED'}
    assert bpy.ops.material.paint_effect(kind='PAINT') == {'FINISHED'}
    yield .65
    canvas = image.image
    assert canvas == layer.effects[-2].frozen
    shot('mask_stack')
    assert bpy.ops.material.inspect_mask(uid=uid) == {'FINISHED'}
    yield .5
    assert image.mode == 'VIEW' and image.image != canvas
    assert bpy.ops.material.inspect_mask(uid="") == {'FINISHED'}
    yield .5
    shot('combined')
    assert image.mode == 'VIEW'
    path = str(out / 'preview.blend')
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == {'FINISHED'}
    yield .6
    assert image.mode == 'VIEW' and image.image != canvas
    assert bpy.ops.material.inspect_mask(uid="") == {'FINISHED'}
    yield .45
    assert image.image == canvas and image.mode == 'PAINT'
    assert bpy.ops.wm.open_mainfile(filepath=path) == {'FINISHED'}
    yield .75
    layer = ctx.object.active_material.paint_stack.active
    image = area_of(ctx.screen, 'IMAGE_EDITOR').spaces.active
    assert image.mode == 'PAINT' and image.image == layer.effects[-2].frozen
    assert material_view.crease_view(ctx)[1] == 'MATERIAL'
    print("PASS mask stack undo and redo, paired solo and combined preview, paint target restored")
    print("PASS 1024 tray, automatic masks, live map inspection, controls, removal and canvas", area_of(ctx.screen, 'PROPERTIES').width)


steps = run()


@bpy.app.handlers.persistent
def tick():
    try:
        return next(steps)
    except StopIteration:
        pass
    except Exception:
        traceback.print_exc()
    bpy.ops.wm.quit_blender()


bpy.app.timers.register(tick, first_interval=.75, persistent=True)
