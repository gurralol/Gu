# SPDX-License-Identifier: GPL-2.0-or-later
"""Explicit surface-pattern masters shared by native sculpt and Material Paint layers."""
import bpy
from bpy.props import EnumProperty, FloatProperty, IntProperty, PointerProperty
from bpy.types import Operator, PropertyGroup

from . import surface_patterns


class MaterialPatternLink(PropertyGroup):
    texture: PointerProperty(type=bpy.types.Texture, name="Pattern Asset")
    kind: EnumProperty(name="Pattern", items=[item for item in surface_patterns.KINDS
                                              if item[0] not in {'NONE', 'IMAGE'}], default='WRINKLE')
    size: FloatProperty(name="Master Size", default=.3, min=.001, max=2., precision=4)
    seed: IntProperty(name="Seed", min=0, max=16777215, default=7)
    sculpt_scale: FloatProperty(name="Sculpt Scale", default=1., min=.05, max=10.)
    paint_scale: FloatProperty(name="Paint Scale", default=1., min=.05, max=10.)
    relief: FloatProperty(name="Relief", default=.036, soft_min=-.2, soft_max=.2, precision=4)


def pair(context, create):
    from . import material_surface_mesh
    obj = context.object
    stack = material_surface_mesh.target(obj, obj.active_material)
    if context.mode != 'SCULPT' or not bpy.ops.sculpt.layer_edit.poll():
        raise ValueError("Enter Sculpt Mode on the painted mesh")
    if (obj.use_dynamic_topology_sculpting or
            any(m.type == 'MULTIRES' and m.show_viewport and m.sculpt_levels for m in obj.modifiers)):
        raise ValueError("Share patterns on a regular mesh")
    if create and not bpy.ops.material.pattern_layer.poll():
        raise ValueError("Restore the managed material before adding a pattern")
    options = context.scene.material_pattern_link
    asset = options.texture
    if not create and (not asset or not asset.get('gu_pattern_kind')):
        raise ValueError("Choose a shared surface pattern")
    kind = options.kind if create else asset['gu_pattern_kind']
    index = next(i for i, item in enumerate(surface_patterns.KINDS) if item[0] == kind)
    sculpt = obj.data.get('_bp_sculpt_layers', {})
    targets = [i for i in sculpt.get('order', ()) if
               asset and sculpt['layer_%d' % i].get('gu_pattern_asset') == asset]
    paint = [l for l in stack.layers if asset and l.pattern_linked and l.pattern_asset == asset]
    if not create:
        if not (targets or paint):
            raise ValueError("Select the original mesh and linked paint material")
        if any(sculpt['layer_%d' % i].get('locked') for i in targets) or any(l.locked for l in paint):
            raise ValueError("Unlock the linked layers before applying the master")
    title = next(title for key, title, _ in surface_patterns.KINDS if key == kind)
    args = dict(pattern_type=index, pattern_size=options.size*options.sculpt_scale,
                pattern_seed=options.seed, height_scale=options.relief, name=title)
    edit = bpy.ops.sculpt.layer_edit
    if create:
        if edit(action='PATTERN', **args) != {'FINISHED'}:
            raise ValueError("Could not create the mesh sculpt pattern")
        source = context.scene.surface_pattern
        previous = source.kind, source.mapping, source.angle, source.size, source.seed
        try:
            source.kind, source.mapping, source.angle = kind, 'OBJECT', 0.
            source.size, source.seed = options.size, options.seed
            asset = surface_patterns.make_texture(source)
            asset['gu_pattern_kind'] = kind
            asset.use_fake_user = True
            options.texture = asset
            source.size *= options.paint_scale
            if bpy.ops.material.pattern_layer() != {'FINISHED'}:
                raise ValueError("Undo the sculpt pattern and restore the active paint stack")
        finally:
            source.kind, source.mapping, source.angle, source.size, source.seed = previous
        stack.active.pattern_asset = asset
        stack.active.pattern_linked = True
        sculpt = obj.data['_bp_sculpt_layers']
        sculpt['layer_%d' % sculpt['active']]['gu_pattern_asset'] = asset
    else:
        for i in targets:
            if edit(action='UPDATE_PATTERN', layer=i, **args) != {'FINISHED'}:
                raise ValueError("Restore the linked sculpt layer")
        for layer in paint:
            layer.pattern.size = options.size*options.paint_scale
            layer.pattern.seed = options.seed
    asset.noise_scale = options.size
    for key in ('gu_pores_seed_v1', 'gu_fur_seed_v1', 'gu_seed'):
        if key in asset:
            asset[key] = options.seed
    asset.update_tag()
    stack.id_data.update_tag()
    obj.data.update_tag()
    return asset


class MATERIAL_OT_shared_pattern(Operator):
    """Make a shared object-space pattern, apply independent sizes or detach a paint layer"""
    bl_idname = "material.shared_pattern"
    bl_label = "Shared Surface Pattern"
    bl_options = {'UNDO'}

    action: EnumProperty(items=[('CREATE', "Create Pair", ""), ('UPDATE', "Apply Master", ""),
                                ('DETACH', "Detach Paint", ""), ('REJOIN', "Rejoin Pattern", "")])

    def execute(self, context):
        try:
            if self.action in {'DETACH', 'REJOIN'}:
                layer = context.object.active_material.paint_stack.active
                if not layer.pattern_asset:
                    raise ValueError("Select a linked paint pattern layer")
                layer.pattern_linked = self.action == 'REJOIN'
                layer.id_data.update_tag()
            else:
                enter = context.mode == 'OBJECT'
                if enter:
                    bpy.ops.object.mode_set(mode='SCULPT')
                try:
                    pair(context, self.action == 'CREATE')
                finally:
                    if enter:
                        bpy.ops.object.mode_set(mode='OBJECT')
        except (ValueError, RuntimeError) as error:
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}


def draw(layout, context, stack):
    opt = context.scene.material_pattern_link
    layout.prop(opt, 'kind')
    layout.prop(opt, 'size')
    layout.prop(opt, 'seed')
    layout.prop(opt, 'sculpt_scale')
    layout.prop(opt, 'paint_scale')
    layout.prop(opt, 'relief')
    if context.mode == 'OBJECT':
        layout.operator("material.shared_pattern", text="New Shared Pattern", icon='ADD').action = 'CREATE'
    else:
        layout.label(text="Use Object Mode to link", icon='INFO')
    if opt.texture:
        layout.prop_search(opt, 'texture', bpy.data, "textures", text="")
        if context.mode == 'OBJECT':
            layout.operator("material.shared_pattern", text="Apply to Linked Layers").action = 'UPDATE'
    if stack.active.pattern_asset:
        if context.mode == 'SCULPT':
            layout.label(text="Detach in Object Mode", icon='INFO')
        else:
            linked = stack.active.pattern_linked
            button = layout.operator("material.shared_pattern", text="Detach Paint" if linked else "Relink Paint",
                                     icon='UNLINKED' if linked else 'LINKED')
            button.action = 'DETACH' if linked else 'REJOIN'


classes = MaterialPatternLink, MATERIAL_OT_shared_pattern
