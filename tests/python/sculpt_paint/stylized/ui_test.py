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

    def operator_menu_enum(self, *args, **kwargs):
        pass

    def label(self, *, text, **kwargs):
        self.labels.append(text)

    def template_sculpt_layer_influence(self, index):
        self.order.append(index)


def check_layers():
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
        expected = ['Layer Settings', 'Mask', 'Layer Operations', 'Transfer', 'Advanced']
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
            assert {'Target', 'Layer', 'Effect', 'Reveal', 'Brush Stencil', 'Mask Settings'} <= set(layout.labels)
            assert {'invert_mask', 'use_mask', 'edit_mask', 'stencil_image'} <= layout.controls
            assert any(name == 'material.paint_layer_mask_clear' for name, _, _ in layout.buttons)
            assert 'Opacity' not in layout.labels and layout.order.count('opacity') == 2
            select = next(op for _, kw, op in layout.buttons if kw.get('text') == 'Lower')
            bpy.ops.wm.context_set_int(data_path=select.data_path, value=select.value)
            assert mat.paint_stack.active.name == 'Lower'
            assert mat.node_tree.nodes.active.image == mat.paint_stack.active.coverage
        bpy.ops.object.mode_set(mode='OBJECT')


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
