# SPDX-FileCopyrightText: 2027 Blender Authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Change or remove recorded strokes, fills and paths in the layer panel."""

import bpy
from bpy.props import EnumProperty, FloatProperty, IntProperty
from bl_operators.paint_surface import LABELS, painted_stack, path_targets

PAGE = 8
SAMPLED, RUNS = -1, -2
PATHS = ('RIBBON', 'STITCHES', 'TRAILS', 'DECAL', 'PROJECTION')


def records(image):
    """Yield (index, record, path) from the newest to the oldest stroke. Damaged entries have no record."""
    history = image.get('_gu_native_dabs') if image else None
    if not hasattr(history, 'get') or history.get('version') not in (1, 2, 3):
        return
    count = history.get('count')
    for index in reversed(range(count if isinstance(count, int) and 0 < count <= 2048 else 0)):
        record = history.get(str(index))
        path = history.get(f'path_{index}')
        yield (index, record if hasattr(record, '__len__') and len(record) >= 7 else None,
               PATHS[int(path[1])] if path is not None and len(path) > 1 and path[1] in range(5) else None)


def describe(record, path):
    if path:
        return LABELS[path]
    if record[4]:
        return "Erase"
    return "Fill" if record[6] == RUNS else "Textured Stroke" if record[6] == SAMPLED else "Stroke"


def active_image(stack):
    entry = stack.entries.get(stack.active_uid)
    return entry.image if entry else None


class PAINT_OT_recorded_stroke(bpy.types.Operator):
    bl_idname = "paint.recorded_stroke"
    bl_label = "Change Recorded Stroke"
    bl_options = {'UNDO', 'INTERNAL'}

    action: EnumProperty(items=(('TOGGLE', "Show or Hide", "Show or hide this stroke"),
                                ('EDIT', "Strength and Size", "Change the strength and size of this stroke"),
                                ('DELETE', "Delete", "Remove this stroke and keep the others")),
                         options={'SKIP_SAVE'})
    index: IntProperty(options={'SKIP_SAVE'})
    strength: FloatProperty(name="Strength", default=1, min=0, max=1, subtype='FACTOR', options={'SKIP_SAVE'})
    scale: FloatProperty(name="Size", default=1, min=.001, max=16, soft_min=.1, soft_max=4,
                         description="Size compared to the original stroke", options={'SKIP_SAVE'})

    @classmethod
    def description(cls, _context, properties):
        return cls.bl_rna.properties['action'].enum_items[properties.action].description

    @classmethod
    def poll(cls, context):
        stack = painted_stack(context)
        return stack is not None and active_image(stack) is not None

    def record(self, context):
        found = next((r for r in records(active_image(painted_stack(context))) if r[0] == self.index), None)
        return found[1] if found else None

    def invoke(self, context, _event):
        if self.action != 'EDIT':
            return self.execute(context)
        record = self.record(context)
        if record is None:
            self.report({'WARNING'}, "This stroke is no longer there")
            return {'CANCELLED'}
        self.strength = record[3]
        self.scale = record[6] if record[6] > 0 else 1
        return context.window_manager.invoke_props_dialog(self, title="Strength and Size" if record[6] > 0 else "Strength", width=260)

    def draw(self, context):
        col = self.layout.column()
        col.use_property_split = True
        col.prop(self, "strength")
        record = self.record(context)
        if record is not None and record[6] > 0:
            col.prop(self, "scale")

    def execute(self, context):
        stack = painted_stack(context)
        active = stack.active_uid
        entry = next((r for r in records(active_image(stack)) if r[0] == self.index), None)
        if not entry:
            self.report({'WARNING'}, "This stroke is no longer there")
            return {'CANCELLED'}
        _, record, path = entry
        settings = {}
        if self.action == 'EDIT':
            settings = dict(strength=self.strength, scale=self.scale if record is not None and record[6] > 0 else 1)
        # A path is stored in every channel that it painted.
        targets = [t.uid for t in path_targets(stack, self.index)] if path else [active]
        hide = record is not None and bool(record[5])
        try:
            for uid in targets:
                if stack.active_uid != uid:
                    bpy.ops.paint.native_layer(action='SELECT', uid=uid)
                if self.action == 'TOGGLE':
                    other = next(r[1] for r in records(stack.entries[uid].image) if r[0] == self.index)
                    if bool(other[5]) != hide:
                        continue
                bpy.ops.paint.native_record('EXEC_DEFAULT', False, action=self.action, index=self.index, **settings)
        except RuntimeError as error:
            self.report({'WARNING'}, str(error).removeprefix("Error: ").strip())
            return {'CANCELLED'}
        finally:
            if stack.active_uid != active:
                bpy.ops.paint.native_layer(action='SELECT', uid=active)
        return {'FINISHED'}


def draw_strokes(layout, context, stack):
    """One row per stroke: visibility, strength and size, handles and delete."""
    image = active_image(stack)
    rows = list(records(image))
    if not rows:
        return
    opt = context.scene.paint_surface
    pages = (len(rows)+PAGE-1)//PAGE
    page = min(opt.stroke_page, pages)-1
    col = layout.column(align=True)
    for index, record, path in rows[page*PAGE:(page+1)*PAGE]:
        row = col.row(align=True)
        if record is None:
            row.label(text="Damaged stroke", icon='ERROR')
            continue
        op = row.operator("paint.recorded_stroke", text="", icon='HIDE_OFF' if record[5] else 'HIDE_ON', emboss=False)
        op.action, op.index = 'TOGGLE', index
        sub = row.row(align=True)
        sub.active = bool(record[5])
        sub.label(text=f"{index + 1} · {describe(record, path)}")
        if path:
            row.operator("paint.surface_edit", text="", icon='CURVE_BEZCURVE').index = index
        op = row.operator("paint.recorded_stroke", text=f"{record[3]*100:.0f} %")
        op.action, op.index = 'EDIT', index
        op = row.operator("paint.recorded_stroke", text="", icon='X')
        op.action, op.index = 'DELETE', index
    if pages > 1:
        layout.prop(opt, "stroke_page", text=f"Page of {pages}")


classes = (PAINT_OT_recorded_stroke,)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
