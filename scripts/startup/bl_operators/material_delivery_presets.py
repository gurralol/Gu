# SPDX-License-Identifier: GPL-2.0-or-later
"""Editable starting points for the texture export template, independent of the paint stack."""
import bpy
from bpy.props import EnumProperty

PRESETS = [
    ('PBR', "Separate PBR", "Independent 16-bit maps for a Principled material"),
    ('GLTF', "glTF · ORM", "Occlusion, roughness and metallic in RGB. OpenGL normals"),
    ('UNREAL', "Unreal · ORM", "Occlusion, roughness and metallic in RGB. DirectX normals"),
    ('UNITY', "Unity · Metallic / Smoothness", "Standard shader with metallic in red and smoothness in alpha"),
    ('UNLIT', "Unlit", "sRGB base color with straight alpha"),
    ('DISPLACEMENT', "Displacement", "Signed height in a linear float EXR"),
]


def apply(template, preset):
    from .material_delivery import add
    if preset not in {identifier for identifier, *_ in PRESETS}:
        raise ValueError(f"Unknown preset {preset}")
    template.index = 0
    template.maps.clear()
    template.convention = 'DIRECTX' if preset == 'UNREAL' else 'OPENGL'
    if preset == 'DISPLACEMENT':
        add(template, "Displacement", ('height',)*3+(1.,), fmt='EXR')
        return
    fmt = 'PNG16' if preset == 'PBR' else 'PNG8'
    add(template, "BaseColor", encoding='SRGB', fmt=fmt)
    if preset == 'UNLIT':
        return
    add(template, "Normal", ('normal.r', 'normal.g', 'normal.b', 1.), fmt=fmt)
    if preset == 'UNITY':
        add(template, "MetallicSmoothness", ('metallic', 0., 0., '!roughness'), fmt=fmt)
        add(template, "Occlusion", ('ao',)*3+(1.,), fmt=fmt)
    elif preset in {'GLTF', 'UNREAL'}:
        add(template, "ORM", ('ao', 'roughness', 'metallic', 1.), fmt=fmt)
    else:
        for name, role in [('Roughness', 'roughness'), ('Metallic', 'metallic'), ('Occlusion', 'ao')]:
            add(template, name, (role,)*3+(1.,), fmt=fmt)


class MATERIAL_OT_export_preset(bpy.types.Operator):
    """Replace the current outputs and normal convention. Keep the filename pattern and padding"""
    bl_idname = "material.export_preset"
    bl_label = "Apply Output Preset"
    bl_options = {'UNDO'}
    preset: EnumProperty(name="Preset", items=PRESETS)

    @classmethod
    def poll(cls, context):
        mat = getattr(context.object, 'active_material', None)
        return bool(mat and (mat.paint_stack.version == 2 or mat.native_paint.version))

    def invoke(self, context, event):
        if context.object.active_material.paint_stack.template.maps:
            return context.window_manager.invoke_confirm(
                self, event, title="Replace current outputs?", confirm_text="Replace",
                message="The preset replaces the file list, RGBA routes and normal format.")
        return self.execute(context)

    def execute(self, context):
        apply(context.object.active_material.paint_stack.template, self.preset)
        return {'FINISHED'}
