# SPDX-FileCopyrightText: 2026 Blender Authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

import bpy
from bpy.props import BoolProperty, EnumProperty, StringProperty
from bpy.types import FileHandler, Operator
from math import atan2, cos, sin
from mathutils import Vector


class REFERENCES_FH_images(FileHandler):
    bl_idname = "REFERENCES_FH_images"
    bl_label = "Add Reference Images"
    bl_import_operator = "references.add"
    bl_file_extensions = ";".join(bpy.path.extensions_image)

    @classmethod
    def poll_drop(cls, context):
        return (context.area is not None and context.area.type == 'REFERENCES' and
                context.region is not None and context.region.type == 'WINDOW')


def _in_editor(context):
    return context.area is not None and context.area.type == 'REFERENCES'


def _redraw(context, board):
    for window in context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == 'REFERENCES' and area.spaces.active.board == board:
                area.tag_redraw()


def _mouse(event):
    return Vector((event.mouse_region_x, event.mouse_region_y))


def _middle(context):
    return Vector((context.region.width, context.region.height)) * 0.5


def _point(context, event):
    space = context.space_data
    return Vector(space.center) + (_mouse(event) - _middle(context)) / space.zoom


def _rotate(v, angle):
    c, s = cos(angle), sin(angle)
    return Vector((v.x * c - v.y * s, v.x * s + v.y * c))


def _bounds(images):
    low = Vector((float('inf'), float('inf')))
    high = -low
    for image in images:
        c, s = abs(cos(image.rotation)), abs(sin(image.rotation))
        w, h = image.size
        extent = Vector((c * w + s * h, s * w + c * h)) * 0.5
        for axis in (0, 1):
            low[axis] = min(low[axis], image.position[axis] - extent[axis])
            high[axis] = max(high[axis], image.position[axis] + extent[axis])
    return (low + high) * 0.5, high - low


def _hit(context, point):
    space = context.space_data
    unit = context.preferences.system.ui_scale / space.zoom
    for image in reversed(list(space.board.images)):
        local = _rotate(point - Vector(image.position), -image.rotation)
        w, h = Vector(image.size) * 0.5
        if image.selected:
            if (local - Vector((0, h + 24 * unit))).length <= 9 * unit:
                return image, 'ROTATE'
            if abs(abs(local.x) - w) <= 7 * unit and abs(abs(local.y) - h) <= 7 * unit:
                return image, 'SCALE'
        if abs(local.x) <= w and abs(local.y) <= h:
            return image, 'MOVE'
    return None, None


class REFERENCES_OT_existing(Operator):
    """Place a snapshot or a live image on the current board"""
    bl_idname = "references.existing"
    bl_label = "Add Blender Image"
    bl_options = {'INTERNAL'}

    image: StringProperty(name="Image")
    live: BoolProperty(
        name="Live Link",
        description="Follow changes to the original image",
        options={'SKIP_SAVE'},
    )

    @classmethod
    def poll(cls, context):
        return _in_editor(context)

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def draw(self, context):
        self.layout.prop_search(self, "image", bpy.data, "images")
        self.layout.prop(self, "live")

    def execute(self, context):
        source = bpy.data.images.get(self.image)
        if not source or source.source not in {'FILE', 'GENERATED'} or source.is_multiview:
            self.report({'WARNING'}, "Choose a single still image")
            return {'CANCELLED'}
        return bpy.ops.references.add(session_uid=source.session_uid, link=self.live)


class REFERENCES_OT_view(Operator):
    """Navigate this view without moving images on the board"""
    bl_idname = "references.view"
    bl_label = "Navigate Board"

    action: EnumProperty(items=(
        ('PAN', "Pan", ""), ('IN', "Zoom In", ""), ('OUT', "Zoom Out", ""),
        ('ALL', "Frame All", ""), ('SELECTED', "Frame Selected", ""), ('IMAGE', "Frame Image", ""),
    ), options={'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return _in_editor(context) and context.region is not None and context.region.type == 'WINDOW'

    def execute(self, context):
        space = context.space_data
        if not space.board:
            return {'CANCELLED'}
        if self.action not in {'ALL', 'SELECTED'}:
            return {'CANCELLED'}
        return self._frame(context, [item for item in space.board.images if self.action == 'ALL' or item.selected])

    @staticmethod
    def _frame(context, images):
        space = context.space_data
        if not images:
            return {'CANCELLED'}
        center, size = _bounds(images)
        space.center = center
        space.zoom = 0.88 * min(context.region.width / max(size.x, 0.001),
                                context.region.height / max(size.y, 0.001))
        context.area.tag_redraw()
        return {'FINISHED'}

    def invoke(self, context, event):
        space = context.space_data
        if self.action == 'PAN':
            self.start = _mouse(event)
            self.center = Vector(space.center)
            context.window_manager.modal_handler_add(self)
            return {'RUNNING_MODAL'}
        if self.action in {'IN', 'OUT'}:
            before = _point(context, event)
            space.zoom *= 1.2 if self.action == 'IN' else 1 / 1.2
            space.center = Vector(space.center) + before - _point(context, event)
            context.area.tag_redraw()
            return {'FINISHED'}
        if self.action == 'IMAGE':
            if not space.board:
                return {'CANCELLED'}
            target, _ = _hit(context, _point(context, event))
            return self._frame(context, [target] if target else [])
        return self.execute(context)

    def modal(self, context, event):
        space = context.space_data
        if event.type == 'MIDDLEMOUSE' and event.value == 'RELEASE':
            return {'FINISHED'}
        if event.type == 'ESC':
            space.center = self.center
            context.area.tag_redraw()
            return {'CANCELLED'}
        if event.type == 'MOUSEMOVE':
            space.center = self.center + (self.start - _mouse(event)) / space.zoom
            context.area.tag_redraw()
        return {'RUNNING_MODAL'}


class REFERENCES_OT_select_all(Operator):
    """Select all references or clear the selection"""
    bl_idname = "references.select_all"
    bl_label = "Select All"
    bl_options = {'UNDO'}

    deselect: BoolProperty(options={'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return (_in_editor(context) and context.space_data.board is not None and
                context.space_data.board.is_editable)

    def execute(self, context):
        board = context.space_data.board
        for item in board.images:
            item.selected = not self.deselect
        _redraw(context, board)
        return {'FINISHED'}


class REFERENCES_OT_equalize_size(Operator):
    """Match the average width or height of selected references while keeping their proportions"""
    bl_idname = "references.equalize_size"
    bl_label = "Equalize Size"
    bl_options = {'UNDO', 'REGISTER'}

    dimension: EnumProperty(
        name="Dimension",
        items=(('WIDTH', "Width", "Match widths"), ('HEIGHT', "Height", "Match heights")),
        default='WIDTH',
        options={'SKIP_SAVE'},
    )

    @classmethod
    def poll(cls, context):
        return (REFERENCES_OT_select_all.poll(context) and
                sum(item.selected for item in context.space_data.board.images) >= 2)

    def execute(self, context):
        board = context.space_data.board
        selected = [item for item in board.images if item.selected]
        axis = 0 if self.dimension == 'WIDTH' else 1
        target = sum(item.size[axis] for item in selected) / len(selected)
        for item in selected:
            size = list(item.size)
            size[1 - axis] *= target / size[axis]
            size[axis] = target
            item.size = size
        _redraw(context, board)
        return {'FINISHED'}


class REFERENCES_OT_transform(Operator):
    """Select and drag references, or transform the selection around its center"""
    bl_idname = "references.transform"
    bl_label = "Transform References"
    bl_options = {'UNDO', 'BLOCKING'}

    mode: EnumProperty(items=(
        ('PICK', "Select", ""), ('MOVE', "Move", ""), ('SCALE', "Scale", ""), ('ROTATE', "Rotate", ""),
    ), options={'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return (REFERENCES_OT_select_all.poll(context) and context.region is not None and
                context.region.type == 'WINDOW')

    def invoke(self, context, event):
        board = context.space_data.board
        self.start = _point(context, event)
        self.action = self.mode
        self.initial = [(Vector(i.position), Vector(i.size), i.rotation, i.selected) for i in board.images]
        if self.mode == 'PICK':
            hit, self.action = _hit(context, self.start)
            if not hit:
                # Leave empty-space clicks and drags to the keymap.
                return {'PASS_THROUGH'}
            if event.shift:
                hit.selected = not hit.selected
            elif not hit.selected:
                for item in board.images:
                    item.selected = item == hit
            _redraw(context, board)
            if not hit.selected:
                return {'FINISHED'}
        selected = [item for item in board.images if item.selected]
        if not selected:
            return {'CANCELLED'}
        self.pivot, _ = _bounds(selected)
        self.board_uid = board.session_uid
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def cancel(self, context):
        board = context.space_data.board
        if board and board.session_uid == self.board_uid:
            for item, initial in zip(board.images, self.initial):
                item.position, item.size, item.rotation, item.selected = initial
            _redraw(context, board)

    def modal(self, context, event):
        board = context.space_data.board
        if not board or board.session_uid != self.board_uid or len(board.images) != len(self.initial):
            return {'CANCELLED'}
        if event.type in {'ESC', 'RIGHTMOUSE'}:
            self.cancel(context)
            return {'CANCELLED'}
        if event.type in {'RET', 'NUMPAD_ENTER'} or (
                event.type == 'LEFTMOUSE' and event.value == ('RELEASE' if self.mode == 'PICK' else 'PRESS')):
            return {'FINISHED'}
        if event.type != 'MOUSEMOVE':
            return {'RUNNING_MODAL'}

        point = _point(context, event)
        a, b = self.start - self.pivot, point - self.pivot
        angle = atan2(a.cross(b), a.dot(b)) if self.action == 'ROTATE' else 0
        scale = max(0.001, b.length / max(a.length, 0.001)) if self.action == 'SCALE' else 1
        delta = point - self.start if self.action == 'MOVE' else Vector((0, 0))
        for item, (position, size, rotation, _) in zip(board.images, self.initial):
            if item.selected:
                item.position = self.pivot + _rotate(position - self.pivot, angle) * scale + delta
                item.size = size * scale
                item.rotation = rotation + angle
        _redraw(context, board)
        return {'RUNNING_MODAL'}


classes = (
    REFERENCES_FH_images,
    REFERENCES_OT_existing,
    REFERENCES_OT_view,
    REFERENCES_OT_select_all,
    REFERENCES_OT_equalize_size,
    REFERENCES_OT_transform,
)
