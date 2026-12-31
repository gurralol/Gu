# SPDX-License-Identifier: GPL-2.0-or-later
"""Material Paint outputs. Keep the paintable shader and its original links intact."""
import bpy

from . import material_stack_v2 as v2


def validate_output(stack, context):
    """Recheck geometry at publication time, including effects outside the ORM preset."""
    if stack.version == 2 and stack.maps:
        from .paint_maps import validate_maps
        # A different user of this material must never invalidate its owner's bakes.
        problem = v2.binding_error(stack, context.object)
        if problem:
            raise ValueError(problem)
        validate_maps(context)
    v2.validate(stack, context.object)
    if stack.export_preset == 'ORM':
        from .material_bake import map_key
        from .paint_stack import tile_numbers
        if any(m.name.split('.')[0] == 'AO' for m in stack.maps):
            for number in tile_numbers(stack):
                ao = stack.maps.get(map_key('AO', number))
                if not ao or ao.stale or not ao.image:
                    raise ValueError(f"Rebake Ambient Occlusion on tile {number} before exporting ORM")


def evaluate_tile(stack, number, *, packed=False, bases=None):
    from .material_channels import evaluate
    if packed:
        bases = {'roughness': .5, 'metallic': 0.}
    result = v2.snapshot(v2.request(stack, tile=number), bases=bases)
    if not result:
        raise ValueError("Material changed during evaluation. Retry the export")
    from .material_sets import apply_overrides
    return apply_overrides(stack, number, evaluate(stack, number, result.channels))


def build_preview(stack):
    """Build privately. A failed tile never replaces the last complete preview."""
    import numpy as np
    from .material_channels import descriptors
    from .paint_stack import new_canvas, tile_buffer, tile_numbers
    from .material_channels import BUILTIN
    outputs = {**v2.CHANNELS, **descriptors(stack),
               **{i.role: BUILTIN[i.role] for i in stack.delivery.overrides if i.enabled and i.role in BUILTIN}}
    tree = bpy.data.node_groups.new("Paint · Evaluated Maps", 'ShaderNodeTree')
    created = []
    try:
        for index, (role, channel) in enumerate(outputs.items()):
            tree.interface.new_socket(name=channel.label, in_out='OUTPUT',
                                      socket_type='NodeSocketColor' if channel.components == 3 else 'NodeSocketFloat')
            node = tree.nodes.new("ShaderNodeTexImage")
            node.name = role
            node.location = -360, -310 * index
            image = new_canvas(stack, "Preview · " + channel.label, floating=True)
            created.append(image)
            image.alpha_mode = 'CHANNEL_PACKED'
            node.image = image
        out = tree.nodes.new("NodeGroupOutput")
        for role, channel in outputs.items():
            tree.links.new(tree.nodes[role].outputs['Color'], out.inputs[channel.label])
        size = stack.resolution
        rgba = np.empty((size, size, 4), dtype=np.float32)
        for number in tile_numbers(stack):
            channels = evaluate_tile(stack, number, packed=stack.export_preset == 'ORM')
            for role, (values, alpha) in channels.items():
                rgba[:, :, :3] = values
                rgba[:, :, 3:] = alpha
                tile_buffer(tree.nodes[role].image, number).pixels.foreach_set(rgba.ravel())
        for image in created:
            image.update()
            image.pack()
        return tree
    except Exception:
        bpy.data.node_groups.remove(tree)
        for image in created:
            if not image.users:
                bpy.data.images.remove(image)
        raise


def close_preview(mat):
    tree = mat.node_tree
    if not tree:
        return
    groups = []
    for node in list(tree.nodes):
        if node.get("material_preview_original"):
            node.is_active_output = True
            del node["material_preview_original"]
        elif node.get("material_preview"):
            if node.type == 'GROUP' and node.node_tree:
                groups.append(node.node_tree)
            tree.nodes.remove(node)
    for group in groups:
        if not group.users:
            images = [n.image for n in group.nodes if n.type == 'TEX_IMAGE' and n.image]
            bpy.data.node_groups.remove(group)
            for image in images:
                if not image.users:
                    bpy.data.images.remove(image)


def show_preview(stack, role):
    from .material_channels import descriptors
    from .paint_stack import select_canvas
    mat = stack.id_data
    validate_output(stack, bpy.context)
    from .material_channels import BUILTIN
    outputs = {**v2.CHANNELS, **descriptors(stack),
               **{i.role: BUILTIN[i.role] for i in stack.delivery.overrides if i.enabled and i.role in BUILTIN}}
    if role != 'MATERIAL' and role not in outputs:
        raise ValueError("Enable this output on at least one layer first")
    tree = mat.node_tree
    # Resolve the output that will survive removal of either temporary inspector.
    # Validate before allocating images or discarding the last complete preview.
    original = tree.get_output_node('ALL')
    if original and original.get("material_preview"):
        original = next((node for node in tree.nodes if node.get("material_preview_original")), None)
    elif original and original.get("paint_inspection"):
        original = next((node for node in tree.nodes if node.get("paint_original_output")), None)
    if not original or original.type != 'OUTPUT_MATERIAL' or original.target != 'ALL':
        raise ValueError("Restore the original Material Output and set its Target to All")
    group = build_preview(stack)
    close_preview(mat)
    if stack.inspection != 'MATERIAL':
        stack.inspection = 'MATERIAL'
    original["material_preview_original"] = True

    def add(kind, dx, dy=0):
        node = tree.nodes.new(kind)
        node["material_preview"] = True
        node.location = original.location.x + dx, original.location.y - 1150 + dy
        return node

    maps = add("ShaderNodeGroup", -800)
    maps["material_output_version"] = 1
    maps.node_tree = group
    if role == 'MATERIAL':
        shader = add("ShaderNodeBsdfPrincipled", -340)
        for name in ('Base Color', 'Roughness', 'Metallic'):
            tree.links.new(maps.outputs[name], shader.inputs[name])
        if 'opacity' in outputs:
            tree.links.new(maps.outputs["Material Opacity"], shader.inputs["Alpha"])
        if 'emission' in outputs:
            tree.links.new(maps.outputs["Emission"], shader.inputs["Emission Color"])
            shader.inputs["Emission Strength"].default_value = 1.
        from .material_channels import PRINCIPLED
        for key, (name, _) in PRINCIPLED.items():
            if key in outputs:
                source = maps.outputs[outputs[key].label]
                if key == 'coat_normal':
                    normal = add("ShaderNodeNormalMap", -570, -520)
                    tree.links.new(source, normal.inputs['Color'])
                    source = normal.outputs[0]
                tree.links.new(source, shader.inputs[name])
        if 'ao' in outputs:
            tint = add("ShaderNodeMixRGB", -570, 230)
            tint.blend_type = 'MULTIPLY'
            tint.inputs[0].default_value = 1.
            tree.links.new(maps.outputs["Base Color"], tint.inputs[1])
            tree.links.new(maps.outputs["Ambient Occlusion"], tint.inputs[2])
            tree.links.new(tint.outputs[0], shader.inputs["Base Color"])
        if 'normal' in outputs:
            normal = add("ShaderNodeNormalMap", -570, -240)
            color = maps.outputs["Tangent Normal"]
            if stack.normal_convention == 'DIRECTX':
                flip = add("ShaderNodeVectorMath", -570, -540)
                flip.operation = 'MULTIPLY_ADD'
                flip.inputs[1].default_value = (1, -1, 1)
                flip.inputs[2].default_value = (0, 1, 0)
                tree.links.new(color, flip.inputs[0])
                color = flip.outputs[0]
            tree.links.new(color, normal.inputs["Color"])
        else:
            normal = add("ShaderNodeBump", -570, -240)
            normal.inputs["Distance"].default_value = .02
            tree.links.new(maps.outputs["Height"], normal.inputs["Height"])
        tree.links.new(normal.outputs["Normal"], shader.inputs["Normal"])
    else:
        shader = add("ShaderNodeEmission", -340)
        value = maps.outputs[outputs[role].label]
        if role == 'height':
            center = add("ShaderNodeMath", -570)
            center.operation = 'MULTIPLY_ADD'
            center.inputs[1].default_value = center.inputs[2].default_value = .5
            tree.links.new(value, center.inputs[0])
            value = center.outputs[0]
        tree.links.new(value, shader.inputs['Color'])
    output = add("ShaderNodeOutputMaterial", 0)
    tree.links.new(shader.outputs[0], output.inputs["Surface"])
    output.is_active_output = True
    select_canvas(mat)
    return group


class MATERIAL_OT_paint_proof(bpy.types.Operator):
    """Preview a snapshot of the evaluated paint contribution or return to the editable shader"""
    bl_idname = "material.paint_proof"
    bl_label = "Preview Export"
    bl_options = {'UNDO'}

    channel: bpy.props.EnumProperty(items=[
        ('MATERIAL', "Material", "Shaded paint contribution"),
        *((role, desc.label, "Inspect evaluated values") for role, desc in v2.CHANNELS.items()),
        ('CLOSE', "Return to Live Material", "Restore the editable shader"),
    ])

    def execute(self, context):
        mat = getattr(context.object, "active_material", None)
        if not mat or mat.paint_stack.version != 2 or not mat.is_editable:
            return {'CANCELLED'}
        try:
            if self.channel == 'CLOSE':
                close_preview(mat)
            else:
                show_preview(mat.paint_stack, self.channel)
        except (ValueError, RuntimeError, MemoryError) as error:
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}
