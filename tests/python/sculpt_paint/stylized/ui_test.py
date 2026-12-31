# SPDX-License-Identifier: GPL-2.0-or-later
"""Smoke-test all dynamics controls with the installed Blender RNA definitions."""
from pathlib import Path
import sys
from types import SimpleNamespace

import bpy
from bl_ui.properties_paint_common import (
    ShapePanel, StrokePanel, UnifiedPaintPanel, brush_shared_settings, draw_paint_behavior,
    draw_paint_deposition, draw_texture_dynamics, uses_paint_deposition,
)
from bl_ui.space_view3d_toolbar import (
    VIEW3D_PT_tools_brush_dynamics as Dynamics,
    VIEW3D_PT_tools_brush_tip as Tip,
)

sys.path.insert(0, str(Path(__file__).parent))
from assets_test import activate
from strokes import setup


class Layout:
    def __init__(self):
        self.controls = set()
        self.order = []
        self.sections = set()

    def separator(self):
        pass

    def template_curve_mapping(self, *args, **kwargs):
        pass

    def operator(self, name, **kwargs):
        assert self.operator_context == 'INVOKE_REGION_WIN'
        self.controls.add(name)

    def panel(self, identifier, **kwargs):
        self.sections.add(identifier)
        return self, self

    def label(self, *args, **kwargs):
        pass

    def row(self, **kwargs):
        return self

    column = row

    def prop(self, owner, key, **kwargs):
        assert key in owner.bl_rna.properties, key
        self.controls.add(key)
        self.order.append(key)


def check_basics(mode, brush, controls):
    context = SimpleNamespace(mode=mode, space_data=SimpleNamespace(type='VIEW_3D'),
                              tool_settings=bpy.context.tool_settings)
    layout = Layout()
    brush_shared_settings(layout, context, brush)
    assert [key for key in layout.order if key in controls] == controls, layout.order


class BrushPanel(UnifiedPaintPanel):
    is_popover = False

    def controls(self, draw, context):
        self.layout = Layout()
        draw(self, context)
        return self.layout.controls


def check_details(context):
    panel = BrushPanel()
    stroke = panel.controls(StrokePanel.draw, context)
    assert 'spacing' in stroke and 'jitter' not in stroke
    assert 'curve_distance_falloff_preset' in panel.controls(ShapePanel.draw, context)
    assert Tip.poll(context) and Dynamics.poll(context)
    dynamics = panel.controls(Dynamics.draw, context)
    assert 'jitter' in dynamics
    tip = panel.controls(Tip.draw, context)
    if context.mode == 'PAINT_TEXTURE':
        assert 'tip_flattening' in tip and 'tip_flattening' not in dynamics
        assert 'size_jitter' in dynamics and 'flow_jitter' in dynamics
        assert 'extra_stamps' in stroke and 'end_taper' in stroke
    else:
        assert 'hardness' in tip or 'tip_roundness' in tip


class LayerLayout(Layout):
    """Record the sidebar actions while expanding all sections against real layer data."""
    def __init__(self):
        super().__init__()
        self.buttons = []
        self.labels = []

    box = split = Layout.row

    def menu(self, *args, **kwargs):
        pass

    def template_ID(self, owner, key, **kwargs):
        self.prop(owner, key)

    def operator(self, name, **kwargs):
        op = SimpleNamespace()
        self.buttons.append((name, kwargs, op))
        return op

    def operator_menu_enum(self, name, *args, **kwargs):
        self.controls.add(name)

    def prop_search(self, owner, key, *args, **kwargs):
        self.prop(owner, key, **kwargs)

    def label(self, *, text, **kwargs):
        self.labels.append(text)

    label_multiline = label

    def template_sculpt_layer_influence(self, index):
        self.order.append(index)


def check_layers():
    from bl_ui.properties_material import MATERIAL_PT_paint_stack
    from bl_ui.space_view3d_toolbar import VIEW3D_PT_paint_layers, VIEW3D_PT_sculpt_layers
    bpy.ops.wm.read_factory_settings()
    mat = bpy.context.object.active_material
    mat.paint_stack.resolution = 64
    assert bpy.ops.material.paint_stack_setup() == {'FINISHED'}
    assert bpy.ops.material.paint_layer_add() == {'FINISHED'}
    mat.paint_stack.layers[0].name = 'Lower'
    mat.paint_stack.layers[1].name = 'Upper'
    assert bpy.ops.material.paint_layer_mask() == {'FINISHED'}

    for mode, panel in (('SCULPT', VIEW3D_PT_sculpt_layers), ('TEXTURE_PAINT', VIEW3D_PT_paint_layers)):
        bpy.ops.object.mode_set(mode=mode)
        if mode == 'SCULPT':
            for name in ('Lower', 'Upper'):
                assert bpy.ops.sculpt.layer_edit(action='ADD', name=name) == {'FINISHED'}
        layout = LayerLayout()
        assert panel.poll(bpy.context)
        panel.draw(SimpleNamespace(layout=layout), bpy.context)
        expected = ['Layer Settings', 'Mask', 'Layer Operations', 'Transfer']
        expected += ['Advanced'] if mode == 'SCULPT' else ['Stylization', 'Mesh Maps', 'Output', 'Maintenance']
        assert [label for label in layout.labels if label in expected] == expected
        rows = [(kw['text'], kw['depress']) for _, kw, _ in layout.buttons if kw.get('text') in {'Lower', 'Upper'}]
        assert rows == [('Upper', True), ('Lower', False)], rows
        icons = [kw.get('icon') for _, kw, _ in layout.buttons]
        assert [i for i in icons if i in {'ADD', 'REMOVE', 'DUPLICATE', 'TRIA_UP', 'TRIA_DOWN'}] == [
            'ADD', 'REMOVE', 'DUPLICATE', 'TRIA_UP', 'TRIA_DOWN']
        if mode == 'SCULPT':
            assert {'Target', 'Surface', 'Effect', 'Protect', 'Mask Settings'} <= set(layout.labels)
            flood = [op for name, _, op in layout.buttons if name == 'paint.mask_flood_fill']
            assert [op.mode for op in flood] == ['INVERT', 'VALUE'] and flood[1].value == 0
            assert 'Influence' not in layout.labels
            assert [key for key in layout.order if isinstance(key, int)] == [2, 1]
        else:
            props = LayerLayout()
            with bpy.context.temp_override(material=mat):
                MATERIAL_PT_paint_stack.draw(SimpleNamespace(layout=props), bpy.context)
            for ui in (layout, props):
                assert {'Canvas', 'Painting', 'Layer Mask', 'Export', 'Merge & Flatten'} <= set(ui.labels)
                assert ui.order.count('opacity') == ui.order.count('visible') == 2
                assert ui.order.count('inspection') == 1
                assert {'color', 'roughness', 'metallic', 'height', 'edit_mask'} <= ui.controls
                assert {'material.paint_style', 'material.paint_map_bake', 'material.paint_stack_pack',
                        'material.paint_export', 'material.paint_audit'} <= {name for name, _, _ in ui.buttons}
            assert [label for label in props.labels if label in expected] == [
                label for label in expected if label != 'Transfer']
            assert {'Target', 'Layer', 'Effect', 'Reveal', 'Brush Stencil', 'Mask Settings'} <= set(layout.labels)
            assert {'invert_mask', 'use_mask', 'edit_mask', 'stencil_image'} <= layout.controls
            assert any(name == 'material.paint_layer_mask_clear' for name, _, _ in layout.buttons)
            assert 'Opacity' not in layout.labels and layout.order.count('opacity') == 2
            select = next(op for _, kw, op in layout.buttons if kw.get('text') == 'Lower')
            bpy.ops.wm.context_set_int(data_path=select.data_path, value=select.value)
            assert mat.paint_stack.active.name == 'Lower'
            assert mat.node_tree.nodes.active.image == mat.paint_stack.active.coverage
            lower = LayerLayout()
            panel.draw(SimpleNamespace(layout=lower), bpy.context)
            assert 'Layer Coverage' in lower.labels
        bpy.ops.object.mode_set(mode='OBJECT')


def check_first_material():
    from tempfile import TemporaryDirectory
    from bl_operators.material_workspace import MATERIAL_PT_workspace, current_target
    from bl_ui.properties_material import MATERIAL_PT_paint_stack, MATERIAL_PT_slot_sets
    from bl_ui.space_topbar import TOPBAR_MT_editor_menus

    class FirstView(LayerLayout):
        def panel(self, identifier, **kwargs):
            self.sections.add(identifier)
            return self, None if kwargs.get('default_closed') else self

    def draw(panel=MATERIAL_PT_workspace, layout_type=FirstView):
        layout = layout_type()
        with bpy.context.temp_override(material=bpy.context.object.active_material):
            panel.draw(SimpleNamespace(layout=layout), bpy.context)
        return layout

    bpy.ops.wm.read_factory_settings()
    obj = bpy.context.object
    mat = obj.active_material
    stack = mat.paint_stack
    start = draw(MATERIAL_PT_paint_stack)
    assert [name for name, _, _ in start.buttons] == ['material.paint_workspace', 'material.designer_workspace']
    assert not start.controls and not start.sections and not stack.layers
    assert current_target(bpy.context)[2] == mat.name
    paint = draw()
    assert paint.order == ['resolution', 'tile_count', 'custom_tiles']
    assert [(name, kw['text'], op.editable) for name, kw, op in paint.buttons] == [
        ('material.paint_stack_setup', 'Start Painting', True)]
    assert paint.buttons[0][2].paint_rgb
    from bl_operators.material_layers import draw_add
    from bl_operators.paint_stack import MATERIAL_MT_paint_layer_add
    toolbar = LayerLayout()
    toolbar.menu = lambda name, **kw: toolbar.buttons.append((name, kw, None))
    draw_add(toolbar)
    plus, arrow = toolbar.buttons
    assert plus[0] == 'material.paint_layer_add' and plus[2].kind == 'PAINT'
    assert arrow[0] == MATERIAL_MT_paint_layer_add.bl_idname
    menu = LayerLayout()
    MATERIAL_MT_paint_layer_add.draw(SimpleNamespace(layout=menu), bpy.context)
    assert [(kw['text'], op.kind) for _, kw, op in menu.buttons] == [
        ('Add Paint Layer', 'PAINT'), ('Add Fill Layer', 'FILL')]
    assert not paint.sections and 'More Options' not in paint.labels
    assert not stack.version and not stack.active

    def classic_search(search):
        layout = LayerLayout()
        context = SimpleNamespace(object=obj, area=None, is_menu_search=search)
        TOPBAR_MT_editor_menus.draw(SimpleNamespace(layout=layout), context)
        return [op.editable for name, kw, op in layout.buttons if name == 'material.paint_stack_setup'
                and kw.get('text') == 'Set Up Classic Stack']

    assert not classic_search(False) and classic_search(True) == [False]
    slots = SimpleNamespace(object=obj, material=mat, workspace=None, image_paint_object=obj)
    assert not MATERIAL_PT_slot_sets.poll(slots)
    obj.data.materials.append(mat)
    assert not MATERIAL_PT_slot_sets.poll(slots)
    assert 'Painting affects all users of this material' in draw().labels
    obj.data.materials.pop(index=1)
    assert 'Painting affects all users of this material' not in draw().labels
    obj.data.materials.append(bpy.data.materials.new('Trim'))
    assert MATERIAL_PT_slot_sets.poll(slots)
    slot_button, = draw(MATERIAL_PT_slot_sets).buttons
    assert slot_button[2].name == 'MATERIAL_PT_texture_sets'
    assert len(draw().buttons) == 1
    obj.data.materials.pop(index=1)
    stack.tile_count = 2
    stack.custom_tiles = True
    assert stack.tile_list == '1001, 1002' and not classic_search(True)
    stack.tile_list = '1003,1003'
    invalid = draw()
    assert invalid.order == ['resolution', 'custom_tiles', 'tile_list']
    assert not invalid.buttons and not stack.layers
    assert not bpy.ops.material.apply_steel.poll()
    stack.tile_list = '1001'
    assert bpy.ops.material.apply_steel.poll()
    stack.custom_tiles = False
    assert not stack.tile_list and stack.tile_count == 2 and draw().order == paint.order
    stack.tile_list = '1003,1015'
    assert stack.custom_tiles and draw().order == invalid.order
    stack.resolution = 64
    assert bpy.ops.material.paint_stack_setup(editable=True) == {'FINISHED'}
    assert [t.number for t in stack.tiles] == [1003, 1015]
    assert stack.version == 2 and len(stack.layers) == 1
    assert not bpy.ops.material.paint_stack_setup.poll()

    bpy.ops.wm.read_factory_settings()
    obj = bpy.context.object
    mat = obj.active_material
    with TemporaryDirectory() as directory:
        path = str(Path(directory) / "Library.blend")
        bpy.data.libraries.write(path, {mat})
        with bpy.data.libraries.load(path, link=True) as (_, loaded):
            loaded.materials = [mat.name]
        obj.active_material = loaded.materials[0]
        linked = draw()
        assert 'Make the object and material local to paint' in linked.labels
        assert not linked.buttons and not obj.active_material.paint_stack.layers
        obj.active_material = mat
    obj.data.uv_layers.remove(obj.data.uv_layers.active)
    assert 'Unwrap the mesh before painting' in draw().labels
    obj.data.uv_layers.new()
    output = mat.node_tree.get_output_node('ALL')
    mat.node_tree.links.remove(output.inputs["Surface"].links[0])
    assert 'Connect a Principled BSDF to Surface' in draw().labels
    obj.data.materials.clear()
    assert [name for name, _, _ in draw().buttons] == ['material.new']
    print('PASS workspace launchers, canvas setup, classic search, material slots, sparse tiles and prerequisites')


def check_crease_controls():
    from bl_operators import material_effects, material_bake
    bpy.ops.wm.read_factory_settings()
    ctx = bpy.context
    stack = ctx.object.active_material.paint_stack
    stack.resolution = 64
    assert bpy.ops.material.paint_stack_setup(editable=True) == {'FINISHED'}

    def draw():
        layout = LayerLayout()
        material_effects.draw(layout, stack)
        return layout

    for key in ('RECESS', 'EDGE', 'EDGE_BREAK'):
        assert bpy.ops.material.paint_generator(generator=key) == {'FINISHED'}
        effect = stack.active.effects[-1]
        ui = draw()
        assert ui.order.index('crease_radius') < ui.order.index('threshold')
        assert 'use_baked_map' not in ui.controls
        if key == 'EDGE_BREAK':
            assert {'size', 'seed'} <= ui.controls and 'scale' not in ui.controls
        effect.noise = 0
        assert not {'size', 'scale', 'seed'} & draw().controls
        if key == 'RECESS':
            options = ctx.scene.material_bake
            for role in material_bake.MAPS:
                setattr(options, material_bake.switch(role), role == 'CAVITY')
            material_bake.bake(ctx)
            ui = draw()
            assert 'use_baked_map' in ui.controls and 'crease_radius' not in ui.controls
            effect.use_baked_map = False
            assert 'crease_radius' in draw().controls
        assert bpy.ops.material.paint_effect_remove(uid=effect.uid) == {'FINISHED'}
    assert not stack.active.effects


def check_steel():
    from bl_ui.properties_material import MATERIAL_PT_paint_stack
    from bl_ui.space_view3d_toolbar import VIEW3D_PT_paint_layers
    bpy.ops.wm.read_factory_settings()
    bpy.context.object.active_material.paint_stack.resolution = 64
    bpy.ops.object.mode_set(mode='TEXTURE_PAINT')
    setup = LayerLayout()
    VIEW3D_PT_paint_layers.draw(SimpleNamespace(layout=setup), bpy.context)
    assert 'paint_setup_options' not in setup.sections
    assert not any(name in {'material.apply_steel', 'wm.call_asset_shelf_popover'} or
                   kw.get('text') in {'Texture Sets', 'Material Assets'} for name, kw, op in setup.buttons)
    assert [op.editable for name, _, op in setup.buttons if name == 'material.paint_stack_setup'] == [True]
    assert bpy.ops.material.apply_steel() == {'FINISHED'}
    mat = bpy.context.object.active_material
    with bpy.context.temp_override(material=mat):
        for panel in (VIEW3D_PT_paint_layers, MATERIAL_PT_paint_stack):
            layout = LayerLayout()
            panel.draw(SimpleNamespace(layout=layout), bpy.context)
            assert {'Canvas', 'Scratches', 'Layer Coverage', 'Steel Settings'} <= set(layout.labels)
            assert 'material.export_template' in {name for name, _, _ in layout.buttons}
            assert {'color', 'wear', 'dirt', 'scale', 'seed'} <= layout.controls
            buttons = {name for name, _, _ in layout.buttons}
            assert {'material.recipe_rebake', 'material.paint_reference', 'material.paint_export'} <= buttons
            assert not {'material.paint_style', 'material.paint_stack_merge'} & buttons
            assert 'Mask & Effects' in layout.labels
            assert 'material.apply_steel' not in buttons
            assert any(op.name == 'MATERIAL_PT_texture_sets' for name, _, op in layout.buttons if name == 'wm.call_panel')
            if panel == VIEW3D_PT_paint_layers:
                assert any(kw.get('text') == 'Material Assets' for _, kw, _ in layout.buttons)
            assert {'material.paint_effect', 'material.paint_generator'} <= layout.controls
            assert {'material.paint_output_add', 'material.paint_flatten_copy', 'material.paint_anchor',
                    'material.paint_create_smart', 'material.bake_setup'} <= buttons
    assert bpy.ops.material.paint_effect(kind='FILL') == {'FINISHED'}
    layer = mat.paint_stack.active
    layer.effects[-1].mapping = 'UV'
    fill = LayerLayout()
    VIEW3D_PT_paint_layers.draw(SimpleNamespace(layout=fill), bpy.context)
    assert {'uv_map', 'mapping', 'tiling', 'angle', 'mix', 'texture'} <= fill.controls
    assert bpy.ops.material.paint_effect_remove(uid=layer.effects[-1].uid) == {'FINISHED'}
    assert bpy.ops.material.paint_proof(channel='roughness') == {'FINISHED'}
    preview = LayerLayout()
    VIEW3D_PT_paint_layers.draw(SimpleNamespace(layout=preview), bpy.context)
    assert 'Steel Settings' not in preview.labels
    assert any(op.channel == 'CLOSE' for name, _, op in preview.buttons if name == 'material.paint_proof')
    assert bpy.ops.material.paint_proof(channel='CLOSE') == {'FINISHED'}
    assert mat.node_tree.nodes.active.image == mat.paint_stack.active.coverage
    bpy.ops.object.mode_set(mode='OBJECT')


def check_paint_targets():
    import numpy as np
    from bl_ui.properties_material import draw_paint_canvas
    from strokes import paint, pixels, samples, set_view3d_context_override

    bpy.ops.wm.read_factory_settings()
    mat = bpy.context.object.active_material
    stack = mat.paint_stack
    stack.resolution = 128
    assert bpy.ops.material.paint_stack_setup() == {'FINISHED'}
    stack.active.fill = True
    assert bpy.ops.material.paint_style(create=True) == {'FINISHED'}
    assert bpy.ops.material.paint_style_convert() == {'FINISHED'}
    assert bpy.ops.material.paint_layer_mask() == {'FINISHED'}
    ctx = bpy.context.copy()
    set_view3d_context_override(ctx)
    with bpy.context.temp_override(**ctx):
        bpy.ops.view3d.view_axis(type='FRONT')
        bpy.ops.view3d.view_selected()
    bpy.ops.paint.texture_paint_toggle()
    ctx = bpy.context.copy()
    set_view3d_context_override(ctx)
    brush = activate(ctx, 'Gouache')
    brush.use_alpha = True
    bpy.ops.ed.undo_push(message="Paint targets")
    region = ctx['region']
    layer = stack.active
    for label, image, other in (('Layer Mask', layer.mask, layer.pigment), ('Image Color', layer.pigment, layer.mask)):
        layer.edit_mask = image == layer.mask
        brush.blend = 'ERASE_ALPHA' if layer.edit_mask else 'MIX'
        layout = LayerLayout()
        draw_paint_canvas(layout, bpy.context, stack)
        assert label in layout.labels, layout.labels
        before, untouched = pixels(image), pixels(other)
        paint(ctx, samples(lambda x, y: (region.width*x, region.height*y), 'line', 96))
        assert np.any(pixels(image) != before), label
        np.testing.assert_array_equal(pixels(other), untouched)

    # Keep drawing past the unlocked Base Color picker with a real, active brush.
    from bl_ui.space_view3d_toolbar import VIEW3D_PT_paint_layers
    bpy.ops.wm.read_factory_settings()
    mat = bpy.context.object.active_material
    stack = mat.paint_stack
    stack.resolution = 128
    bpy.ops.material.paint_stack_setup(editable=True, paint_rgb=True)
    ctx = bpy.context.copy()
    set_view3d_context_override(ctx)
    with bpy.context.temp_override(**ctx):
        bpy.ops.view3d.view_axis(type='FRONT')
        bpy.ops.view3d.view_selected()
    bpy.ops.paint.texture_paint_toggle()
    ctx = bpy.context.copy()
    set_view3d_context_override(ctx)
    brush = activate(ctx, 'Gouache')
    brush.use_alpha = True
    layer = stack.active
    layer.coverage.pixels[:4] = (1, 0, 0, 1)
    base = pixels(layer.coverage)
    brush.use_unified_color = False
    brush.color = (.9, .3, .1)
    for role in ('color', 'roughness', 'metallic', 'height'):
        assert bpy.ops.material.paint_channel_select(role=role) == {'FINISHED'}
        layout = LayerLayout()
        VIEW3D_PT_paint_layers.draw(SimpleNamespace(layout=layout), bpy.context)
        assert [op.role for name, _, op in layout.buttons if name == 'material.paint_channel_select'] == [
            'color', 'roughness', 'metallic', 'height']
        assert 'Mask & Effects' in layout.labels
        if role == 'color':
            continue
        target = layer.canvases[role]
        assert mat.texture_paint_images[mat.paint_active_slot] == target.image
        if role == 'height':
            target.height = .6  # Signed -1..1 maps to 0..1 on the canvas.
        else:
            target.value = .8
        np.testing.assert_allclose(brush.color[:], (.8,)*3, atol=1e-6)
        region = ctx['region']
        paint(ctx, samples(lambda x, y: (region.width*x, region.height*y), 'line', 72))
        assert np.any(pixels(target.image)[3::4] > 0)
        np.testing.assert_array_equal(pixels(layer.coverage), base)
    assert bpy.ops.material.paint_channel_select(role='color') == {'FINISHED'}
    np.testing.assert_allclose(brush.color[:], (.9, .3, .1), atol=1e-6)
    assert bpy.ops.material.paint_output_add(role='specular') == {'FINISHED'}
    layout = LayerLayout()
    VIEW3D_PT_paint_layers.draw(SimpleNamespace(layout=layout), bpy.context)
    assert 'Specular IOR Level' in layout.labels and 'Mask & Effects' in layout.labels
    roughness = pixels(layer.canvases['roughness'].image)
    paint(ctx, samples(lambda x, y: (region.width*x, region.height*y), 'line', 72))
    assert np.any(pixels(layer.canvases['specular'].image)[3::4] > 0)
    np.testing.assert_array_equal(pixels(layer.canvases['roughness'].image), roughness)
    np.testing.assert_array_equal(pixels(layer.coverage), base)


def check_designer_actions():
    from bl_operators import material_designer as md, material_templates, material_graph_paint
    bpy.ops.wm.read_factory_settings()
    for template, expected in (('TILE', {'material', 'fill'}), ('BRUSH', set()), ('FILTER', set())):
        tree = material_templates.create(template)
        md.activate(bpy.context, tree)
        layout = LayerLayout()
        material_graph_paint.NODE_PT_material_paint.draw(SimpleNamespace(layout=layout), bpy.context)
        assert {op.kind for name, _, op in layout.buttons if name == "material.use_graph"} == expected
        if template == 'BRUSH':
            assert "Select a layer to mask" in layout.labels
        if template == 'FILTER':
            assert "Add a base color layer first" in layout.labels
    assert bpy.ops.material.paint_stack_setup(editable=True) == {'FINISHED'}
    layout = LayerLayout()
    material_graph_paint.NODE_PT_material_paint.draw(SimpleNamespace(layout=layout), bpy.context)
    assert [op.kind for name, _, op in layout.buttons if name == "material.use_graph"] == ['filter']


if __name__ == '__main__':
    ctx, image, transform = setup(512, False, True)
    common = ['size', 'use_pressure_size', 'strength', 'use_pressure_strength']
    check_basics('PAINT_TEXTURE', bpy.context.tool_settings.image_paint.brush, common + ['blend'])
    sculpt = bpy.data.brushes.new('Test Draw', mode='SCULPT')
    check_basics('SCULPT', sculpt, common + ['use_locked_size'])
    brush = activate(ctx, 'Flat Bristle')
    check_basics('PAINT_TEXTURE', brush, ['size', 'use_pressure_size', 'flow', 'use_flow_pressure',
                                          'opacity', 'use_opacity_pressure', 'blend'])
    assert uses_paint_deposition(brush)
    brush.use_secondary_overlay = True
    props = brush.texture_paint_settings
    props.size_jitter = props.flow_jitter = .4
    props.use_build_up = True
    props.end_taper = .2
    props.grain_mapping = 'OBJECT'
    for mode in ('PAINT_TEXTURE', 'PAINT_2D'):
        layout = Layout()
        draw_paint_deposition(layout, brush)
        draw_texture_dynamics(layout, brush, mode)
        assert len(layout.sections) == 6
        assert {'use_build_up', 'use_spacing_compensation', 'paint.texture_brush_preview'} <= layout.controls
        assert {'opacity', 'flow', 'grain_mapping', 'extra_stamps', 'direction_smoothing',
                'mask_overlay_alpha', 'use_secondary_overlay', 'minimum_flow', 'tilt_influence', 'speed_size', 'end_taper'} <= layout.controls
    with bpy.context.temp_override(**ctx):
        check_details(bpy.context)
    brush.color_type = 'GRADIENT'
    assert not uses_paint_deposition(brush)

    smear = activate(ctx, 'Textured Smudge')
    smear.texture_paint_settings.use_deposition = True
    smear.flow = 0
    with bpy.context.temp_override(**ctx):
        assert not Tip.poll(bpy.context)
        behavior = Layout()
        draw_paint_behavior(behavior, bpy.context, smear, 'PAINT_TEXTURE',
                            bpy.context.tool_settings.image_paint, grouped=True)
        assert {'wet_mix', 'wet_persistence'} <= behavior.controls
        assert 'flow_jitter' not in behavior.controls

    with bpy.context.temp_override(**ctx):
        bpy.ops.object.mode_set(mode='SCULPT')
        for name in ('Draw', 'Grab'):
            identifier = 'brushes/essentials_brushes-mesh_sculpt.blend/Brush/' + name
            assert bpy.ops.brush.asset_activate(asset_library_type='ESSENTIALS',
                                                relative_asset_identifier=identifier) == {'FINISHED'}
            if name == 'Draw':
                check_details(bpy.context)
            elif Dynamics.poll(bpy.context):
                assert 'jitter' not in BrushPanel().controls(Dynamics.draw, bpy.context)

    check_layers()
    check_first_material()
    check_crease_controls()
    check_steel()
    check_paint_targets()
    check_designer_actions()
