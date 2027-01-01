# SPDX-License-Identifier: GPL-2.0-or-later
"""Material Designer starting graphs, channel checks and a non-destructive object preview."""
import bpy
from bpy.props import EnumProperty

from . import material_examples, material_graph as graph, material_style_nodes as painterly


_TEMPLATES = (
    ('TILE', "Tileable Material", "A repeating glazed tile with roughness, height and normal", 'MATERIAL', 0),
    ('GENERATOR', "Mesh Generator", "A wear mask driven by a curvature map on the active mesh", 'MOD_MASK', 1),
    ('FILTER', "Image Filter", "Adjust color over a painted base layer", 'IMAGE_DATA', 2),
    ('DECAL', "Decal", "A colored mark with separate opacity", 'IMAGE_ALPHA', 3),
    ('BRUSH', "Brush Alpha", "A soft circular mask broken up by grain", 'BRUSH_DATA', 4),
    ('BRICKS', "Chipped Brick", "Uneven terracotta and recessed mortar", 'MATERIAL', 5),
    ('FABRIC', "Woven Twill", "Directional warp and weft", 'MATERIAL', 6),
    ('SCALES', "Layered Reptile Scales", "Overlapping scales driven by a shared relief", 'MATERIAL', 7),
) + painterly.TEMPLATES
_NUMERIC = {'SCALAR', 'HEIGHT', 'MASK'}
_EXPECTED = {
    'color': {'COLOR'}, 'emission': {'COLOR'}, 'normal': {'NORMAL'},
    'roughness': _NUMERIC, 'height': _NUMERIC, 'metallic': _NUMERIC,
    'opacity': _NUMERIC, 'ao': _NUMERIC, 'mask': _NUMERIC, 'material': {'MATERIAL'},
}


def _uses_source(plan):
    return any(getattr(node, 'op', '') == 'SOURCE' for node in plan.steps) or any(
        _uses_source(child) for child in plan.groups.values())


def validate_outputs(tree, kind='procedural'):
    """Check channel semantics before preview and publication, independent of the current selection."""
    fields = graph.outputs(tree)
    for channel, socket in fields.items():
        expected = _EXPECTED.get(channel)
        if expected and socket not in expected:
            need = "a scalar" if expected == _NUMERIC else next(iter(expected)).title()
            raise ValueError(f"{channel.title()} needs {need}, got {socket.title()}. Reconnect Material Output")
    if kind == 'filter':
        if 'color' not in fields or not _uses_source(graph.Plan(tree, ['color'])):
            raise ValueError("Connect a Source Image to the filter's color output")
    elif _uses_source(graph.Plan(tree)):
        raise ValueError("Choose Filter Graph to publish a graph that uses Source Image")
    if kind in {'mask', 'brush'} and not ({'mask', 'height', 'opacity'} & fields.keys()):
        raise ValueError("Connect a scalar mask, height or opacity output")
    if kind == 'decal' and not {'color', 'opacity'} <= fields.keys():
        raise ValueError("A decal needs color and opacity outputs")
    return fields


def _tile(md, tree):
    tree.size = .48
    tile = md.add(tree, 'TILE_GENERATOR', Columns=4, Rows=4, Scale=.948, Bevel=.09)
    tone = md.add(tree, 'GRADIENT_MAP', x=255, y=225, Low=(.23, .23, .21, 1.),
                  Mid=(.028, .129, .142, 1.), High=(.065, .285, .307, 1.))
    rough = md.add(tree, 'REMAP', x=255, y=-155, ToMin=.84, ToMax=.25)
    normal = md.add(tree, 'HEIGHT_NORMAL', x=255, y=-500, Units='METERS', Strength=.0015)
    md.expose(tile, 'Scale', name="Tile Size", minimum=.7, maximum=1., group="Tiles",
              description="Widen tiles to narrow the joints")
    md.expose(rough, 'ToMax', name="Glaze Roughness", minimum=.05, maximum=.9, group="Finish",
              description="Raise to soften reflections")
    for node in (tone, rough, normal):
        md.link(tree, tile, 'Height', node, 'Height' if node == normal else 'Value')
    md.output(tree, tone, 'Color', 'color', x=530, y=200)
    md.output(tree, rough, 'Value', 'roughness', x=530, y=0)
    md.output(tree, tile, 'Height', 'height', x=530, y=-200)
    md.output(tree, normal, 'Normal', 'normal', x=530, y=-400)


def _generator(md, tree):
    mesh = md.add(tree, 'MESH_MAP', Role='CURVATURE')
    wear = md.add(tree, 'SCAN', x=245, Position=.56, Width=.12)
    flecks = md.add(tree, 'GRUNGE', x=245, y=-255, Scale=13)
    mix = md.add(tree, 'MATH', x=490, Operation='MULTIPLY')
    md.link(tree, mesh, 'Value', wear, 'Value')
    md.link(tree, wear, 'Value', mix, 'A')
    md.link(tree, flecks, 'Height', mix, 'B')
    md.output(tree, mix, 'Value', 'mask')
    md.expose(wear, 'Position', name="Wear Threshold", minimum=.3, maximum=.95, group="Wear",
              description="Favor sharper convex edges at higher values")
    md.expose(flecks, 'Scale', name="Grain Frequency", minimum=1, maximum=64, group="Wear",
              description="Number of grain periods across the material")


def _filter(md, tree):
    source = md.add(tree, 'SOURCE')
    effect = md.add(tree, 'COLOR_ADJUST', x=240, Saturation=.45, Contrast=1.03)
    md.link(tree, source, 'Color', effect, 'Color')
    md.output(tree, effect, 'Color', 'color')
    md.expose(effect, 'Saturation', minimum=0., maximum=2., group="Tone", description="Reduce toward grayscale")
    md.expose(effect, 'Exposure', minimum=-3., maximum=3., group="Tone", description="Brighten or darken in stops")


def _decal(md, tree):
    tree.wrap = False
    outer = md.add(tree, 'SHAPE', Shape='STAR', Width=.9, Height=.9, Rotation=18., Inner=.58)
    inner = md.add(tree, 'SHAPE', Shape='ELLIPSE', Width=.28, Height=.28, y=-450)
    cut = md.add(tree, 'SDF', x=250, y=-240, Operation='DIFFERENCE')
    ink = md.add(tree, 'COLOR', x=250, y=100, R=.94, G=.37, B=.049)
    md.link(tree, outer, 'Distance', cut, 'A')
    md.link(tree, inner, 'Distance', cut, 'B')
    md.output(tree, ink, 'Color', 'color', x=505, y=100)
    md.output(tree, cut, 'Mask', 'opacity', x=505, y=-240)
    md.expose(outer, 'Sides', name="Points", minimum=3, maximum=12, group="Mark",
              description="Number of tips on the star")
    md.expose(outer, 'Rotation', minimum=-180., maximum=180., group="Mark",
              description="Rotate the mark around its center")


def _brush(md, tree):
    tree.wrap = False
    disk = md.add(tree, 'SHAPE', Shape='ELLIPSE', Width=.89, Height=.89)
    soft = md.add(tree, 'REMAP', x=240, FromMin=-.32, FromMax=0., ToMin=1., ToMax=0.)
    grain = md.add(tree, 'FRACTAL', x=240, y=-335, Scale=27, Seed=4)
    tip = md.add(tree, 'MATH', x=480, Operation='MULTIPLY')
    md.link(tree, disk, 'Distance', soft, 'Value')
    md.link(tree, soft, 'Value', tip, 'A')
    md.link(tree, grain, 'Height', tip, 'B')
    md.output(tree, tip, 'Value', 'mask')
    md.expose(soft, 'FromMin', name="Falloff Start", minimum=-.44, maximum=-.03, group="Alpha",
              description="Start the fade at this signed distance from the edge")
    md.expose(grain, 'Scale', name="Grain Frequency", minimum=3, maximum=96, group="Alpha",
              description="Number of texture periods across the tip")


def create(template):
    from . import material_designer as md
    examples = {'BRICKS': material_examples.bricks, 'FABRIC': material_examples.fabric,
                'SCALES': material_examples.scales}
    if template in examples:
        return examples[template]()
    builders = {'TILE': _tile, 'GENERATOR': _generator, 'FILTER': _filter, 'DECAL': _decal, 'BRUSH': _brush}
    if template in painterly.KEYS:
        builders[template] = lambda md, tree: painterly.build(md, tree, template)
    if template not in builders:
        raise ValueError("Choose a material template")
    tree = md.new(next(label for key, label, *_ in _TEMPLATES if key == template))
    kind = 'filter' if template in painterly.KEYS else 'material'
    tree['designer_use'] = {'GENERATOR': 'mask', 'FILTER': 'filter',
                            'BRUSH': 'brush', 'DECAL': 'decal'}.get(template, kind)
    try:
        builders[template](md, tree)
        fields = validate_outputs(tree, tree['designer_use'])
        channel = 'opacity' if template == 'DECAL' else 'color' if 'color' in fields else 'mask'
        for node in tree.nodes:
            node.select = getattr(node, 'channel', '') == channel
            if node.select:
                tree.nodes.active = node
        return tree
    except Exception:
        bpy.data.node_groups.remove(tree)
        raise


class MATERIAL_OT_designer_template(bpy.types.Operator):
    """Start an independent editable graph from a template"""
    bl_idname = "material.designer_template"
    bl_label = "New Graph from Template"
    bl_options = {'UNDO'}

    template: EnumProperty(items=_TEMPLATES)

    @classmethod
    def description(cls, _context, properties):
        return next((info for key, _, info, *_ in _TEMPLATES if key == properties.template), cls.__doc__)

    def execute(self, context):
        from . import material_designer as md
        try:
            tree = create(self.template)
            md.activate(context, tree)
            if not bpy.app.background and context.area and context.area.ui_type == md.TREE:
                # The editor needs one draw to calculate node dimensions before framing.
                window, area, uid = context.window, context.area, tree.session_uid

                def frame():
                    ctx = bpy.context
                    if window not in ctx.window_manager.windows[:] or area not in window.screen.areas[:]:
                        return
                    if area.ui_type != md.TREE:
                        return
                    current = area.spaces.active.edit_tree
                    if current and current.session_uid == uid:
                        region = next(r for r in area.regions if r.type == 'WINDOW')
                        with ctx.temp_override(window=window, area=area, region=region):
                            if bpy.ops.node.view_all.poll():
                                bpy.ops.node.view_all()
                bpy.app.timers.register(frame, first_interval=.18)
        except (RuntimeError, ValueError) as error:
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}


class MATERIAL_MT_designer_templates(bpy.types.Menu):
    bl_label = "Templates"

    def draw(self, context):
        for key, label, _info, icon, _number in _TEMPLATES:
            if key == 'BRICKS':
                self.layout.separator()
                self.layout.label(text="Examples")
            elif key == painterly.TEMPLATES[0][0]:
                self.layout.separator()
                self.layout.label(text="Painterly Filters")
            button = self.layout.operator('material.designer_template', text=label, icon=icon)
            button.template = key


class MATERIAL_OT_designer_preview_object(bpy.types.Operator):
    """Preview on the active mesh in Designer without changing its material"""
    bl_idname = "material.designer_preview_object"
    bl_label = "Preview on Object"

    @classmethod
    def poll(cls, context):
        if bpy.app.background or not getattr(context, 'window', None):
            return False
        obj = context.object
        if not obj or obj.type != 'MESH' or not obj.data.uv_layers.active:
            cls.poll_message_set("Select an unwrapped mesh")
            return False
        return True

    def execute(self, context):
        from . import material_designer as md, material_designer_space as workspace
        tree = md.active(context)
        if not tree:
            self.report({'WARNING'}, "Create or open a material graph")
            return {'CANCELLED'}
        old = tree.preview_shape
        try:
            graph.validate(tree)
            tree.preview_shape = 'SELECTED'
            if not workspace.enabled(context):
                if 'FINISHED' not in bpy.ops.material.designer_workspace(graph=tree.name):
                    raise ValueError("Open the Material Designer workspace to preview this graph")
            else:
                workspace.refresh(context, tree, force=True)
                state = workspace.view(context)
                if state.error:
                    raise ValueError(state.error)
        except (ValueError, RuntimeError) as error:
            tree.preview_shape = old
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}


def draw_templates(layout, tree):
    row = layout.row(align=True)
    row.menu("MATERIAL_MT_designer_templates", text="Templates")
    if tree:
        row.operator("material.designer_preview_object", text="", icon='OBJECT_DATA')


classes = (MATERIAL_OT_designer_template, MATERIAL_MT_designer_templates, MATERIAL_OT_designer_preview_object)
