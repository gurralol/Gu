# SPDX-License-Identifier: GPL-2.0-or-later
"""Texture source preflight and isolated Cycles RGB baking."""
import bpy
import numpy as np


def unsupported(socket, name):
    linked = socket.links[0].from_node.name if socket.is_linked else socket.node.name
    raise ValueError(f"{name}: unsupported input from {linked}. Choose Paint Only or Bake Shader")


def constant(socket, name):
    if socket.is_linked:
        if socket.links[0].from_node.type not in {'VALUE', 'RGB'}:
            unsupported(socket, name)
        socket = socket.links[0].from_socket
    value = socket.default_value
    return tuple(value[:3]) if hasattr(value, '__len__') else float(value)


def principled_bases(stack):
    from .paint_stack import CHANNELS, principled
    shader = principled(stack.id_data)
    if not shader:
        raise ValueError("Material Channels requires a Principled surface. Choose Paint Only or Bake Shader")
    bases = {}
    for role, name in CHANNELS.items():
        socket = shader.inputs[name if role != 'height' else 'Normal']
        if role == 'height':
            if not socket.is_linked or socket.links[0].from_node.get('paint_role') != 'bump':
                unsupported(socket, 'Normal')
            bump = socket.links[0].from_node
            if bump.inputs['Normal'].is_linked:
                unsupported(bump.inputs['Normal'], 'Normal')
            socket = bump.inputs['Height']
        for layer in reversed(stack.layers):
            node = socket.links[0].from_node if socket.is_linked else None
            if not node or node.get('paint_uid') != layer.uid or node.get('paint_role') != role:
                unsupported(socket, name)
            socket = node.inputs[6 if node.data_type == 'RGBA' else 2]
        value = constant(socket, name)
        if role != 'color' and isinstance(value, tuple):
            if min(value) != max(value):
                unsupported(socket, name)
            value = value[0]
        bases[role] = value
    alpha = constant(shader.inputs['Alpha'], "Alpha")
    strength = constant(shader.inputs['Emission Strength'], "Emission Strength")
    if isinstance(alpha, tuple) or isinstance(strength, tuple):
        raise ValueError("Use scalar Principled alpha and emission strength")
    emission = np.asarray(constant(shader.inputs['Emission Color'], "Emission Color"), np.float32)*strength
    return bases, alpha, emission


def preflight(stack):
    mode = stack.template.source
    if mode == 'MATERIAL':
        principled_bases(stack)
    elif mode == 'BAKE':
        tree = stack.id_data.node_tree
        output = tree.get_output_node('CYCLES') if tree else None
        if not output or not output.inputs['Surface'].is_linked:
            raise ValueError("Connect a material surface for Cycles")
        for item in stack.template.maps:
            if not item.enabled:
                continue
            for index, route in enumerate(item.routes):
                if index == 3 and item.alpha == 'OPAQUE':
                    continue
                if route.source not in {'constant', 'alpha', 'coverage', 'color.r', 'color.g', 'color.b'}:
                    raise ValueError(f"{item.name}: shader baking delivers RGBA only. Apply the Unlit preset")


def evaluated(stack, tile):
    from .material_output import evaluate_tile
    from . import material_stack_v2 as v2
    bases, alpha, emission = principled_bases(stack)
    fields = evaluate_tile(stack, tile, bases=bases)
    coverage = fields['color'][1]
    if any(r.source == 'coverage' for m in stack.template.maps if m.enabled for r in m.routes):
        result = v2.snapshot(v2.request(stack, 'color', tile=tile))
        if not result:
            raise ValueError("Material changed during evaluation. Retry the export")
        fields['coverage'] = result.channels['color'][1], coverage
    fields.setdefault('opacity', (coverage*alpha, coverage))
    fields.setdefault('emission', (np.broadcast_to(emission, fields['color'][0].shape), coverage))
    return fields


def bake(context, stack, tile, *, owner=None, pack=None):
    """Use a separate UV layer as destination. The source shader still reads the original UVs."""
    import bmesh
    from .material_graph import pixels

    preflight(stack)
    native = stack.id_data.native_paint
    obj = owner if native.version else stack.source_object
    if not obj or not obj.data.uv_layers.active:
        raise ValueError("Select the source UV map for baking")
    uv_map = obj.data.uv_layers.active.name if native.version else stack.uv_map
    size = native.resolution if native.version else stack.resolution
    outputs = []
    scene = bpy.data.scenes.new("Texture Export")
    mesh = obj.data.copy()
    copy = bpy.data.objects.new("Texture Export", mesh)
    mat = stack.id_data.copy()
    image = bpy.data.images.new("Texture Export", size, size, alpha=True, float_buffer=True)
    world = bpy.data.worlds.new("Texture Export")
    try:
        scene.render.engine = 'CYCLES'
        scene.cycles.device = 'CPU'
        scene.cycles.samples = 1 if stack.template.pass_type == 'EMIT' else 16
        scene.cycles.use_denoising = False
        scene.world = world
        world.color = (1., 1., 1.)
        scene.collection.objects.link(copy)
        copy.matrix_world = obj.matrix_world
        slots = {i for i, slot in enumerate(obj.material_slots) if slot.material == stack.id_data}
        bm = bmesh.new()
        try:
            bm.from_mesh(mesh)
            others = [f for f in bm.faces if f.material_index not in slots]
            bmesh.ops.delete(bm, geom=others, context='FACES')
            if not bm.faces:
                raise ValueError("Assign this material to faces before baking")
            bm.to_mesh(mesh)
        finally:
            bm.free()
        mesh.materials.clear()
        mesh.materials.append(mat)
        src = mesh.uv_layers[uv_map]
        coords = np.empty((len(mesh.loops), 2), np.float32)
        src.uv.foreach_get('vector', coords.ravel())
        coords -= ((tile-1001) % 10, (tile-1001) // 10)
        dest = mesh.uv_layers.new(name="Export Tile", do_init=False)
        if not dest:
            raise ValueError("Leave a free UV layer for isolated shader baking")
        dest.uv.foreach_set('vector', coords.ravel())
        mesh.uv_layers[uv_map].active_render = True
        view = scene.view_layers[0]
        view.objects.active = copy
        copy.select_set(True, view_layer=view)
        tree = mat.node_tree
        if native.version:
            if not pack:
                raise ValueError("Use native map packing for a painted material")
            previous = set(bpy.data.images)
            copy.active_material_index = 0
            with context.temp_override(scene=scene, view_layer=view, object=copy, active_object=copy):
                if bpy.ops.paint.native_publish('EXEC_DEFAULT', False, live=False) != {'FINISHED'}:
                    raise ValueError("Could not publish native channels for the bake")
            outputs = [node.image for node in tree.nodes if node.type == 'TEX_IMAGE'
                       and node.image and node.image not in previous and node.get("_gu_native_output_v1")]
        target = tree.nodes.new("ShaderNodeTexImage")
        target.image = image
        tree.nodes.active = target
        with context.temp_override(scene=scene, view_layer=view, object=copy, active_object=copy,
                                   selected_objects=[copy], selected_editable_objects=[copy]):
            result = bpy.ops.object.bake('EXEC_DEFAULT', False, type=stack.template.pass_type,
                                         margin=0, use_clear=True, uv_layer=dest.name)
            if result != {'FINISHED'}:
                raise RuntimeError("Cycles could not bake the selected UV map")
        if pack:
            return pack(image)
        rgba = pixels(image)
        alpha = rgba[..., 3:]
        return {'color': rgba[..., :3], 'alpha': alpha, 'coverage': alpha}
    finally:
        bpy.data.objects.remove(copy, do_unlink=True)
        bpy.data.meshes.remove(mesh)
        bpy.data.materials.remove(mat)
        for output in outputs:
            if not output.users:
                bpy.data.images.remove(output)
        bpy.data.images.remove(image)
        bpy.data.scenes.remove(scene)
        bpy.data.worlds.remove(world)
