# SPDX-License-Identifier: GPL-2.0-or-later
"""Plain, even light for judging paint. Only the viewport changes."""
import bpy
from bpy.app.translations import pgettext_rpt as rpt_
from bpy.types import Operator

NEUTRAL = {
    'type': 'MATERIAL', 'use_scene_lights': False, 'use_scene_world': False, 'studio_light': 'neutral.exr',
    'studiolight_rotate_z': 0., 'studiolight_intensity': 1., 'studiolight_background_alpha': 0.,
    'use_studiolight_view_rotation': False,
}
# What each viewport used before, for as long as Gu is open.
_before = {}


def viewport(context):
    """The viewport of this editor, or the largest one on the screen."""
    if context.space_data and context.space_data.type == 'VIEW_3D':
        return context.space_data
    areas = [area for area in context.screen.areas if area.type == 'VIEW_3D'] if context.screen else []
    return max(areas, key=lambda area: area.width*area.height).spaces.active if areas else None


def neutral(space):
    shading = space.shading
    return shading.type == 'MATERIAL' and all(
        abs(getattr(shading, name)-value) < 1e-5 if isinstance(value, float) else getattr(shading, name) == value
        for name, value in NEUTRAL.items())


def store(shading):
    """Studio lights differ between shading types, so read them as Material Preview has them."""
    kind = shading.type
    shading.type = 'MATERIAL'
    values = {name: getattr(shading, name) for name in NEUTRAL if name != 'type'}
    shading.type = kind
    return kind, values


def apply(shading, values):
    for name, value in values.items():
        try:
            setattr(shading, name, value)
        except TypeError:
            # A studio light that was removed from the preferences.
            pass


def library_light(space):
    """Name of the library light that is on, without the prefix and file ending."""
    shading = space.shading
    name = shading.studio_light
    if shading.type == 'MATERIAL' and not shading.use_scene_world and name.startswith("gu_"):
        return name[3:].rpartition('.')[0]
    return ""


def use_light(space, name):
    """Light the viewport with a studio light, and remember what it replaces."""
    shading = space.shading
    if not neutral(space) and not library_light(space):
        _before[space.as_pointer()] = store(shading)
    shading.type = 'MATERIAL'
    apply(shading, dict(use_scene_lights=False, use_scene_world=False, studio_light=name,
                        studiolight_rotate_z=0., studiolight_intensity=1., studiolight_background_alpha=0.))


def restore(space):
    shading = space.shading
    kind, values = _before.pop(space.as_pointer(), ('MATERIAL', {'use_scene_lights': True, 'use_scene_world': True}))
    apply(shading, values)
    shading.type = kind


class MATERIAL_OT_paint_library_light_off(Operator):
    """Return to the light from before"""
    bl_idname = "material.paint_library_light_off"
    bl_label = "Turn Off Library Light"

    def execute(self, context):
        space = viewport(context)
        if not space or not library_light(space):
            return {'CANCELLED'}
        restore(space)
        for area in context.screen.areas:
            area.tag_redraw()
        return {'FINISHED'}


class MATERIAL_OT_paint_neutral_light(Operator):
    bl_idname = "material.paint_neutral_light"
    bl_label = "Neutral Light"
    bl_description = ("Light the model evenly with a soft gray studio, without the lights and world of the scene. "
                      "Click again to return to the previous light")

    @classmethod
    def poll(cls, context):
        return viewport(context) is not None

    def execute(self, context):
        space = viewport(context)
        shading = space.shading
        if neutral(space):
            restore(space)
            self.report({'INFO'}, rpt_("Previous light restored"))
        else:
            if not library_light(space):
                _before[space.as_pointer()] = store(shading)
            shading.type = 'MATERIAL'
            apply(shading, {name: value for name, value in NEUTRAL.items() if name != 'type'})
        for area in context.screen.areas:
            area.tag_redraw()
        return {'FINISHED'}


@bpy.app.handlers.persistent
def forget(_):
    # Viewports of another file can reuse the same address.
    _before.clear()


def register():
    bpy.app.handlers.load_pre.append(forget)


def unregister():
    if forget in bpy.app.handlers.load_pre:
        bpy.app.handlers.load_pre.remove(forget)


classes = (MATERIAL_OT_paint_neutral_light, MATERIAL_OT_paint_library_light_off)
