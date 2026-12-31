# SPDX-License-Identifier: GPL-2.0-or-later
"""Foreground clay exercise. Start from Layout with --enable-event-simulate -- NEW_FOLDER."""
from pathlib import Path
import sys
import traceback

import bpy
import numpy as np
from bl_operators import material_designer as md, material_designer_space as studio
from bl_operators.material_graph import pixels
from bl_operators.material_workspace import area_of

root = Path(sys.argv[-1])
root.mkdir()
SIZE = 512


def key(name):
    for value in ('PRESS', 'RELEASE'):
        bpy.context.window.event_simulate(type=name, value=value)


def window(kind):
    area = area_of(bpy.context.screen, kind)
    region = next(r for r in area.regions if r.type == 'WINDOW')
    return bpy.context.temp_override(area=area, region=region)


def shot(name):
    bpy.ops.screen.screenshot(filepath=str(root / (name+'.png')))


def author(tree):
    def node(op, name, x, y, **settings):
        identifier = md.node_id(op) if op else md.OUTPUT
        assert bpy.ops.node.add_node(type=identifier) == {'FINISHED'}
        n = tree.nodes.active
        n.location = x, y
        n.label = name
        n.width = 205
        for key, value in settings.items():
            if isinstance(value, tuple) and len(value) == 2:
                source, field = value
                tree.links.new(source.outputs[field], n.inputs[key])
            elif hasattr(n, 'p_' + key):
                setattr(n, 'p_' + key, value)
            else:
                assert n.inputs[key].has_default
                n.inputs[key].default_value = value
        return n

    def expose(key, name, low, high, description):
        assert bpy.ops.material.expose_input(key=key, name=name, minimum=low, maximum=high,
                                             group="Ceramic", description=description) == {'FINISHED'}

    tile = node('TILE_GENERATOR', 'Porcelain squares', 0, 0, Columns=4, Rows=4, Scale=.965, Bevel=.13)
    cracks = node('CELLS', 'Firing cracks', 0, -580, Scale=18, Jitter=.98)
    expose('Scale', 'Crack Density', 3., 48., 'Crackle cells across the tile')
    ridges = node('SCAN', 'Fine fissures', 265, -580, Value=(cracks, 'Edge'), Position=.018, Width=.035)
    height = node('REMAP', 'Glaze depth', 530, -535, Value=(ridges, 'Value'), ToMin=.68)
    surface = node('MATH', 'Relief', 780, -330, Operation='MULTIPLY', A=(tile, 'Height'), B=(height, 'Value'))
    coat = node('REMAP', 'Glaze coverage', 1040, -30, Value=(surface, 'Value'), ToMax=.93)
    expose('ToMax', 'Glaze', .45, 1., 'Reveal more jade glaze above the fired clay')
    color = node('GRADIENT_MAP', 'Celadon over clay', 1300, 15, Value=(coat, 'Value'),
                 Low=(.45, .35, .22, 1.), Mid=(.39, .095, .035, 1.), High=(.012, .22, .21, 1.))
    rough = node('REMAP', 'Glazed finish', 1300, -290, Value=(coat, 'Value'), ToMin=.78, ToMax=.16)
    for name, src, y in (('color', color, 0), ('roughness', rough, -250), ('height', surface, -525)):
        out = node(None, name.title(), 1570, y)
        out.channel = name
        tree.links.new(src.outputs[0], out.inputs[0])
    tree.nodes.active = coat
    bpy.ops.node.view_all()


def mark(mask):
    ctx = bpy.context
    brush = ctx.tool_settings.image_paint.brush
    brush.blend = 'ERASE_ALPHA'
    brush.use_alpha = True
    settings = ctx.tool_settings.image_paint.unified_paint_settings if brush.use_unified_size else brush
    settings.size = 5
    target = ctx.space_data.image
    assert target == mask, target
    start = pixels(mask)
    for index in range(10):
        t = np.linspace(0, 1, 185)
        if index < 8:
            angle = index*np.pi/4 + .27*np.sin(t*np.pi*2)
            radius = .095 + .224*(1-np.abs(t*2-1))
        else:
            angle = t*np.pi*2
            radius = .06 if index == 8 else .38
        events = []
        for i, (x, y) in enumerate(zip(.5+radius*np.cos(angle), .5+radius*np.sin(angle))):
            pt = ctx.region.view2d.view_to_region(x, y, clip=False)
            events.append(dict(name='Gold line', mouse=pt, mouse_event=pt, is_start=i == 0,
                               location=(0, 0, 0), pressure=.68+.32*np.sin(t[i]*np.pi),
                               size=4, time=t[i], x_tilt=0, y_tilt=0))
        assert bpy.ops.paint.image_paint(stroke=events, stroke_seed=34) == {'FINISHED'}
    brush.blend = 'MIX'
    painted = pixels(mask)
    changed = np.count_nonzero(start[..., 3] != painted[..., 3])
    print("Painted coverage", changed, flush=True)
    assert changed > 500
    return painted


def run():
    ctx = bpy.context
    key('ESC')
    yield .45
    with window('VIEW_3D'):
        ctx.object.hide_render = True
        ctx.object.hide_set(True)
        bpy.ops.mesh.primitive_plane_add()
        ctx.object.name = 'Fired clay'
        # Keep the exported sample view framed when the artist renders from the saved scene.
        ctx.scene.camera.location = (0, 0, 4)
        ctx.scene.camera.rotation_euler = (0, 0, 0)
        ctx.scene.camera.data.type = 'ORTHO'
        ctx.scene.camera.data.ortho_scale = 2.35
        ctx.scene.render.resolution_x = ctx.scene.render.resolution_y = 768
        ctx.scene.render.resolution_percentage = 100
        ctx.scene.world.color = (.14, .17, .22)
        key_light = bpy.data.objects['Light']
        key_light.location = (-1.9, 2.4, 3.2)
        key_light.data.energy = 850
    assert bpy.ops.material.designer_workspace() == {'FINISHED'}
    yield 1.6
    with window('NODE_EDITOR'):
        assert bpy.ops.material.designer_new() == {'FINISHED'}
        tree = md.active(ctx)
        assert not tree.nodes
        tree.name = "Crackle glaze"
        tree.preview_shape = 'PLANE'
        tree.size = .48
        assert bpy.ops.material.use_graph() == {'CANCELLED'}
        author(tree)
    yield 1.1
    with window('NODE_EDITOR'):
        bpy.ops.node.view_all()
    yield .45
    state = studio.view(ctx)
    assert not state.error, state
    shot('01-Author')
    with window('NODE_EDITOR'):
        assert bpy.ops.material.inspect_graph(channel='color') == {'FINISHED'}
        original = pixels(bpy.data.images[state.image])
        controls = {p.name: p for p in md.parameters(tree)}
        controls['Crack Density'].value = 10
        controls['Glaze'].value = .97
    yield .8
    assert np.abs(original-pixels(bpy.data.images[state.image])).max() > .1
    ctx.preferences.view.ui_scale = 1.25
    yield .6
    with window('NODE_EDITOR'):
        bpy.ops.node.view_all()
    yield .55
    shot('02-Glaze')
    with window('NODE_EDITOR'):
        assert bpy.ops.material.designer_publish_set('INVOKE_DEFAULT', width=SIZE, height=SIZE,
                    directory=str(root/'Glaze')) == {'RUNNING_MODAL'}
    yield .55
    shot('03-Publish')
    key('RET')
    yield 1.
    assert (root/'Glaze/Frozen/height.exr').exists()
    with window('NODE_EDITOR'):
        assert bpy.ops.material.use_graph(resolution=SIZE) == {'FINISHED'}
    ctx.preferences.view.ui_scale = 1.
    assert bpy.ops.material.paint_workspace() == {'FINISHED'}
    yield 1.6
    with window('VIEW_3D'):
        assert ctx.image_paint_object
        bpy.ops.view3d.view_axis(type='TOP')
        bpy.ops.view3d.view_selected()
        assert bpy.ops.material.paint_layer_add() == {'FINISHED'}
        stack = ctx.object.active_material.paint_stack
        layer = stack.active
        layer.name = 'Gold inlay'
        layer.color = (.95, .53, .095)
        layer.metallic = .88
        layer.roughness = .245
        layer.fill = True
        layer.height = 1.
        assert bpy.ops.material.paint_layer_mask() == {'FINISHED'}
        layer.invert_mask = True
    yield .6
    with window('VIEW_3D'):
        bpy.ops.view3d.zoom(delta=1)
    with window('IMAGE_EDITOR'):
        bpy.ops.image.view_all(fit_view=True)
    yield .5
    with window('IMAGE_EDITOR'):
        saved = mark(layer.mask)
    yield .65
    shot('04-Paint')
    with window('VIEW_3D'):
        stack.export_format = 'PNG'
        output = root/'Painted'
        output.mkdir()
        assert bpy.ops.material.paint_export(directory=str(output)) == {'FINISHED'}
        assert len(list(output.glob('*/*.png'))) == 4
        assert bpy.ops.wm.save_as_mainfile(filepath=str(root/'Glazed Clay.blend'), compress=True) == {'FINISHED'}
        np.testing.assert_array_equal(saved, pixels(stack.active.mask))
    print("PASS independent author, exposed controls, publish, paint a mask and export", flush=True)


def step():
    try:
        return next(test)
    except StopIteration:
        pass
    except Exception:
        traceback.print_exc()
    bpy.ops.wm.quit_blender()


test = run()
bpy.app.timers.register(step, first_interval=.5)
