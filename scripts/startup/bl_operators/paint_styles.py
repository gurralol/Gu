# SPDX-License-Identifier: GPL-2.0-or-later
"""Six ready-made settings for the stylization layer, and turning its result into normal paint."""

from contextlib import contextmanager

import bpy
from bpy.app.translations import pgettext_rpt as rpt_, pgettext_iface as iface_
from bpy.props import EnumProperty

from . import paint_smart

# The stroke width is meant for a texture of this size and follows the resolution.
REFERENCE = 1024

DEFAULTS = dict(contrast=1.1, simplify=.35, levels=12, protect=.7, strokes=.65, size=9, grain=0, weave=0, palette=0,
                shadow=(.02, .03, .08), middle=(.42, .18, .09), light=(1, .84, .5))

STYLES = {
    'GOUACHE': ("Gouache", "Soft, flat shapes with visible brush marks",
                dict(levels=8, simplify=.74, strokes=.66, size=14, protect=.64, grain=.13)),
    'OIL': ("Bristle Oil", "Broad, thick strokes on canvas",
            dict(strokes=.92, size=19, protect=.32, simplify=.18, weave=.36)),
    'CEL': ("Cel Shading", "A few clean bands of color without brush marks",
            dict(levels=4, simplify=1, strokes=0, protect=.16, contrast=1.18)),
    'PASTEL': ("Pastel", "Low contrast and dry, grainy chalk",
               dict(contrast=.72, grain=.82, strokes=.54, size=6, palette=.24,
                    shadow=(.045, .023, .11), middle=(.47, .24, .33), light=(1, .9, .68))),
    'INK': ("Blue Ink", "Everything in shades of blue, like an ink drawing",
            dict(levels=6, simplify=.82, strokes=.28, size=4, palette=.95,
                 shadow=(.005, .012, .04), middle=(.08, .28, .46), light=(.83, .91, .95))),
    'PARCHMENT': ("Parchment", "Warm browns on rough, old paper",
                  dict(levels=9, simplify=.6, palette=.88, grain=.66, weave=.53,
                       shadow=(.04, .018, .008), middle=(.43, .23, .095), light=(1, .83, .55))),
}


def controls(stack, layer):
    """The settings of a stylization layer by role, empty for other layers."""
    if not layer or layer.kind != 'LAYER':
        return {}
    return {e.role: e for e in stack.entries
            if e.parent_uid == layer.uid and e.kind == 'EFFECT' and e.role.startswith('STYLE')}


def wanted(key, resolution):
    """Values of each control for a style."""
    style = DEFAULTS | STYLES[key][2]
    width = min(max(round(style['size']*resolution/REFERENCE), 2), 96)
    return {
        'STYLE': ({0: style['contrast'], 1: style['simplify'], 2: style['levels'], 3: style['protect']}, None),
        # The seed and the direction are choices of the artist.
        'STYLE_BRUSH': ({0: width, 3: style['grain']}, style['strokes']),
        'STYLE_PALETTE': ({0: style['weave']}, style['palette']),
        'STYLE_SHADOW': (dict(enumerate(style['shadow'])), None),
        'STYLE_MIDDLE': (dict(enumerate(style['middle'])), None),
        'STYLE_LIGHT': (dict(enumerate(style['light'])), None),
    }


def current(stack, found):
    """The style that the layer still matches."""
    for key in STYLES:
        if all(role in found and all(abs(found[role].value[i]-v) < 1e-4 for i, v in values.items()) and
               (opacity is None or abs(found[role].opacity-opacity) < 1e-4)
               for role, (values, opacity) in wanted(key, stack.resolution).items()):
            return key
    return None


def evaluated(mat, tile, quarter=False):
    """Straight linear color of all visible layers."""
    import numpy as np
    known = set(bpy.data.images)
    try:
        if bpy.ops.paint.native_evaluate('EXEC_DEFAULT', output="Paint Style", channel='color', tile=tile,
                                         quarter=quarter) != {'FINISHED'}:
            raise ValueError("Could not calculate the style")
        image, = set(bpy.data.images) - known
        values = paint_smart.pixels_of(image).reshape(-1, 4)
    except RuntimeError as error:
        raise ValueError(str(error).removeprefix("Error: ").strip()) from None
    finally:
        for image in set(bpy.data.images) - known:
            bpy.data.images.remove(image)
    values[:, :3] /= np.maximum(values[:, 3:], 1e-6)
    return values


@contextmanager
def alone(stack, layer):
    """Hide everything that changes the picture of the layer: its masks and strength, and the layers above."""
    rows = [e for e in stack.entries if e.kind in {'LAYER', 'GROUP'} and not e.parent_uid]
    hide = rows[[e.uid for e in rows].index(layer.uid)+1:]
    hide += [e for e in stack.entries if e.parent_uid == layer.uid and
             (e.kind == 'MASK' or e.kind == 'EFFECT' and e.role.startswith('MASK'))]
    hide = [e for e in hide if not e.hidden]
    names = ('opacity', 'hidden', 'clip', 'blend')
    before = [getattr(layer, name) for name in names]
    try:
        for entry in hide:
            entry.hidden = True
        layer.opacity, layer.hidden, layer.clip, layer.blend = 1, False, False, 'MIX'
        yield
    finally:
        for entry in hide:
            entry.hidden = False
        for name, value in zip(names, before):
            setattr(layer, name, value)


def editable(context):
    mat = context.object and context.object.active_material
    stack = mat and mat.native_paint
    return stack if stack and stack.entries and not stack.locked else None


class MATERIAL_OT_paint_style(bpy.types.Operator):
    """Give all layers below a painted look"""
    bl_idname = "material.paint_style"
    bl_label = "Painting Style"
    bl_options = {'REGISTER', 'UNDO'}

    style: EnumProperty(name="Style", items=[(key, name, text) for key, (name, text, _) in STYLES.items()])

    @classmethod
    def description(cls, _context, properties):
        return STYLES[properties.style][1]

    @classmethod
    def poll(cls, context):
        return bool(editable(context))

    def execute(self, context):
        from .material_workspace import stack_tiles
        mat = context.object.active_material
        stack = mat.native_paint
        layer = paint_smart.selected(stack)
        found = controls(stack, layer)
        if found and layer.locked:
            self.report({'WARNING'}, "This layer is locked")
            return {'CANCELLED'}
        name = iface_(STYLES[self.style][0])
        command = bpy.ops.paint.native_layer
        try:
            with paint_smart.adding(mat):
                if not found:
                    if command('EXEC_DEFAULT', False, action='STYLE', name=name) != {'FINISHED'}:
                        raise ValueError("Could not add the style")
                    layer = paint_smart.selected(stack)
                    found = controls(stack, layer)
                elif layer.name in {iface_(style[0]) for style in STYLES.values()}:
                    command('EXEC_DEFAULT', False, action='RENAME', uid=layer.uid, name=name)
                for role, (values, opacity) in wanted(self.style, stack.resolution).items():
                    entry = found[role]
                    entry.hidden = False
                    for index, value in values.items():
                        entry.value[index] = value
                    if opacity is not None:
                        entry.opacity = opacity
                with alone(stack, layer):
                    empty = not any(evaluated(mat, tile, quarter=True)[:, 3].any() for tile in stack_tiles(stack))
            paint_smart.show(mat, layer.uid)
        except (RuntimeError, ValueError, MemoryError) as error:
            self.report({'WARNING'}, str(error).removeprefix("Error: ").strip())
            return {'CANCELLED'}
        if empty:
            self.report({'INFO'}, rpt_("Paint or add a fill below {:s} to see it").format(layer.name))
        return {'FINISHED'}


class MATERIAL_OT_paint_style_convert(bpy.types.Operator):
    """Turn the styled picture into a normal paint layer that you can paint on. """ \
        """It no longer follows changes in the layers below"""
    bl_idname = "material.paint_style_convert"
    bl_label = "Convert to Paint"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        stack = editable(context)
        layer = stack and paint_smart.selected(stack)
        return bool(layer and not layer.locked and controls(stack, layer))

    def execute(self, context):
        import numpy as np
        from .material_workspace import stack_tiles
        from .paint_maps import store_tiles
        mat = context.object.active_material
        stack = mat.native_paint
        layer = paint_smart.selected(stack)
        size = stack.resolution
        context.window.cursor_set('WAIT') if context.window else None
        try:
            with paint_smart.adding(mat):
                # The layer keeps its masks and opacity, so the picture is taken without them.
                pictures = {}
                with alone(stack, layer):
                    for tile in stack_tiles(stack):
                        values = np.clip(evaluated(mat, tile), 0, 1)
                        # The canvas stores display colors.
                        color = values[:, :3]
                        values[:, :3] = np.where(color <= .0031308, color*12.92, 1.055*color**(1/2.4) - .055)
                        pictures[tile] = values
                known = {e.uid for e in stack.entries}
                if bpy.ops.paint.native_layer('EXEC_DEFAULT', False, action='CANVAS', uid=layer.uid, channel='color',
                                              name=layer.name) != {'FINISHED'}:
                    raise ValueError("Could not make a paint canvas")
                image = next(e.image for e in stack.entries if e.uid not in known and e.image)
                if image.size[0] != size:
                    raise ValueError("Could not make a paint canvas")
                store_tiles(image, pictures)
                layer.fill, layer.paint_rgb = False, True
                gone = [e.uid for e in stack.entries if e.parent_uid == layer.uid and e.kind == 'EFFECT' and
                        (e.role.startswith('STYLE') or e.role == 'PIGMENT')]
                for uid in gone:
                    for child in [e.uid for e in stack.entries if e.parent_uid == uid] + [uid]:
                        stack.entries[child].locked = False
                        stack.remove(stack.entries[child])
            paint_smart.show(mat, layer.uid)
        except (RuntimeError, ValueError, MemoryError) as error:
            self.report({'WARNING'}, str(error).removeprefix("Error: ").strip())
            return {'CANCELLED'}
        finally:
            context.window.cursor_set('DEFAULT') if context.window else None
        self.report({'INFO'}, rpt_("{:s} is now a paint layer").format(layer.name))
        return {'FINISHED'}


class MATERIAL_MT_paint_style(bpy.types.Menu):
    bl_label = "Painting Style"

    def draw(self, context):
        layout = self.layout
        stack = context.object.active_material.native_paint
        for key, (name, _, _) in STYLES.items():
            layout.operator("material.paint_style", text=name).style = key
        if not controls(stack, paint_smart.selected(stack)):
            layout.separator()
            from bl_ui.properties_material import native_command, native_name
            native_command(layout, 'STYLE', "Custom", icon='SHADERFX', name=native_name(stack, "Stylization"))


def draw_choice(layout, stack, found):
    """The style on top of the settings of the layer."""
    key = current(stack, found)
    layout.menu("MATERIAL_MT_paint_style", text=STYLES[key][0] if key else "Custom Style", icon='BRUSHES_ALL')


classes = (MATERIAL_OT_paint_style, MATERIAL_OT_paint_style_convert, MATERIAL_MT_paint_style)
