# SPDX-License-Identifier: GPL-2.0-or-later
"""The texture sets of an object: one painted material per set."""
import bpy


def materials(obj):
    """Each material once, with its first slot."""
    found = {}
    for index, slot in enumerate(obj.material_slots):
        if slot.material:
            found.setdefault(slot.material, index)
    return list(found.items())


def status(mat):
    """Short text, and whether it needs attention."""
    from .material_workspace import stack_tiles
    stack = mat.native_paint
    if not mat.is_editable or mat.override_library:
        return "Linked", True
    if not stack.version:
        return "Not started", False
    if stack.version != 1 or not stack.is_valid:
        return "Unrecognized", True
    if any(e.kind in {'TARGET', 'MASK'} and not e.image for e in stack.entries):
        return "Missing image", True
    if not mat.get("_gu_native_live_v1"):
        return "Preview off", True
    tiles = len(stack_tiles(stack))
    return f"{stack.resolution} px" + (f", {tiles} tiles" if tiles > 1 else ""), False


def draw_row(layout, mat):
    """Resolution or problem, and the lock, in the material list of the object."""
    if not mat.native_paint.version:
        return
    text, problem = status(mat)
    row = layout.row(align=True)
    row.alignment = 'RIGHT'
    row.label(text=text, icon='ERROR' if problem else 'NONE')
    if mat.is_editable and not mat.override_library:
        row.prop(mat.native_paint, "locked", text="", emboss=False)


def waiting(obj):
    """Materials that could start together."""
    return [mat for mat, _ in materials(obj)
            if not mat.native_paint.version and mat.is_editable and not mat.override_library]


class MATERIAL_OT_start_all(bpy.types.Operator):
    """Start painting on every material of this object that has no paint layers yet, with this resolution"""
    bl_idname = "material.start_all"
    bl_label = "Start All Materials"
    bl_options = {'UNDO'}
    resolution: bpy.props.IntProperty(default=2048, min=32, max=8192)

    @classmethod
    def poll(cls, context):
        return bpy.ops.material.native_start.poll()

    def execute(self, context):
        obj = context.object
        active, chosen = obj.active_material, {}
        for mat in waiting(obj):
            chosen[mat] = mat.paint_checked, mat.paint_resolution
            mat.paint_checked, mat.paint_resolution = mat != active, self.resolution
        try:
            bpy.ops.material.set_batch()
        finally:
            for mat, (checked, resolution) in chosen.items():
                mat.paint_checked, mat.paint_resolution = checked, resolution
        missing = [mat.name for mat in chosen if mat != active and not mat.native_paint.version]
        if missing:
            self.report({'WARNING'}, "Could not start " + ", ".join(missing))
        # Last, because this also shows the paint and switches to the brush.
        return bpy.ops.material.native_start(resolution=self.resolution, tiles=active.paint_tiles)


classes = (MATERIAL_OT_start_all,)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
