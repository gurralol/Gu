# SPDX-License-Identifier: GPL-2.0-or-later
"""Shared Surface Patterns material sampling."""
import bpy
from bpy.props import (CollectionProperty, EnumProperty, FloatProperty, IntProperty,
                       PointerProperty, StringProperty)


def connect(tree, socket, value):
    if isinstance(value, bpy.types.NodeSocket):
        tree.links.new(value, socket)
    else:
        socket.default_value = value


def operation(tree, kind, op, *args, output=0):
    node = tree.nodes.new("ShaderNode" + kind)
    node.operation = op
    for socket, value in zip(node.inputs, args):
        connect(tree, socket, value)
    return node.outputs[output]


def material_signal(tree, pattern):
    coord = tree.nodes.new("ShaderNodeTexCoord").outputs['Object']
    size = tree.nodes.new("ShaderNodeValue")
    size.name = 'Size'
    size.outputs[0].default_value = pattern.size
    seed = tree.nodes.new("ShaderNodeValue")
    seed.name = 'Seed'
    seed.outputs[0].default_value = pattern.seed
    if pattern.mapping == 'UV':
        uv = tree.nodes.new("ShaderNodeUVMap")
        uv.uv_map = pattern.uv_map
        coord = uv.outputs[0]
    if pattern.mapping != 'TRIPLANAR':
        return project(tree, pattern, coord, size.outputs[0], seed.outputs[0])

    # Project in object axes and blend using squared normal components.
    geometry = tree.nodes.new("ShaderNodeNewGeometry")
    transform = tree.nodes.new("ShaderNodeVectorTransform")
    transform.vector_type = 'NORMAL'
    transform.convert_from, transform.convert_to = 'WORLD', 'OBJECT'
    connect(tree, transform.inputs[0], geometry.outputs['Normal'])
    normal = tree.nodes.new("ShaderNodeSeparateXYZ")
    connect(tree, normal.inputs[0], transform.outputs[0])
    xyz = tree.nodes.new("ShaderNodeSeparateXYZ")
    connect(tree, xyz.inputs[0], coord)
    total = 0
    for axis, (u, v) in enumerate(((1, 2), (0, 2), (0, 1))):
        plane = tree.nodes.new("ShaderNodeCombineXYZ")
        connect(tree, plane.inputs[0], xyz.outputs[u])
        connect(tree, plane.inputs[1], xyz.outputs[v])
        value = project(tree, pattern, plane.outputs[0], size.outputs[0], seed.outputs[0])
        weight = operation(tree, 'Math', 'MULTIPLY', normal.outputs[axis], normal.outputs[axis])
        total = operation(tree, 'Math', 'MULTIPLY_ADD', weight, value, total)
    return total


def cell_controls(tree, cell, seed, delta, base_density):
    if 'pattern_uid' not in tree:
        return delta, 1

    def attribute(name):
        attr = tree.nodes.new("ShaderNodeAttribute")
        attr.attribute_name = "gu_" + name + "_" + tree["pattern_uid"]
        return attr.outputs['Fac']

    def math(op, *args):
        return operation(tree, 'Math', op, *args)

    scale = math('MINIMUM', 1.25, math('MAXIMUM', .25, math('ADD', 1, attribute("scale"))))
    random = tree.nodes.new("ShaderNodeTexWhiteNoise")
    random.noise_dimensions = '4D'
    connect(tree, random.inputs['Vector'], cell)
    connect(tree, random.inputs['W'], math('ADD', seed, 17))
    density = math('ADD', base_density, attribute("density"))
    keep = math('LESS_THAN', random.outputs['Value'], density)
    return operation(tree, 'VectorMath', 'DIVIDE', delta, scale), keep


def flow_direction(tree, angle):
    def vec(op, *args, output=0):
        return operation(tree, 'VectorMath', op, *args, output=output)

    def math(op, *args):
        return operation(tree, 'Math', op, *args)

    field = tree.nodes.new("ShaderNodeAttribute")
    field.attribute_name = "gu_flow_" + tree["pattern_uid"]
    flow = field.outputs['Vector']
    default = tree.nodes.new('ShaderNodeCombineXYZ')
    connect(tree, default.inputs[0], math('COSINE', angle))
    connect(tree, default.inputs[1], math('SINE', angle))
    empty = math('LESS_THAN', vec('LENGTH', flow, output=1), .00001)
    return vec('NORMALIZE', vec('ADD', flow, vec('MULTIPLY', default.outputs[0], empty)))


FUR = {'FUR', 'STRANDS', 'CLUMPS'}


def fur_nodes(tree, point, seed, angle, kind):
    def vec(op, *args, output=0):
        return operation(tree, 'VectorMath', op, *args, output=output)

    def math(op, *args):
        return operation(tree, 'Math', op, *args)

    p = vec('ADD', point, (.5,) * 3)
    cell = vec('FLOOR', p)
    noise = tree.nodes.new("ShaderNodeTexWhiteNoise")
    noise.noise_dimensions = '4D'
    connect(tree, noise.inputs['Vector'], cell)
    connect(tree, noise.inputs['W'], seed)
    center = vec('ADD', vec('MULTIPLY', noise.outputs['Color'], (.2, .2, .04)), (.4, .4, .48))
    d = vec('SUBTRACT', vec('SUBTRACT', p, cell), center)
    d, keep = cell_controls(tree, cell, seed, d, .65)
    direction = flow_direction(tree, angle)
    along = vec('DOT_PRODUCT', d, direction, output=1)
    radial = vec('SUBTRACT', d, vec('MULTIPLY', direction, along))
    width = {'FUR': 65, 'STRANDS': 220, 'CLUMPS': 28}[kind]
    dist = math('MULTIPLY_ADD', 6.25, math('MULTIPLY', along, along),
                math('MULTIPLY', width, vec('DOT_PRODUCT', radial, radial, output=1)))
    f = math('MAXIMUM', 0, math('SUBTRACT', 1, dist))
    if kind == 'CLUMPS':
        ridges = wave(tree, math('MULTIPLY', 9, vec('LENGTH', radial, output=1)), 1)
        keep = math('MULTIPLY', keep, math('MULTIPLY_ADD', .7, ridges, .3))
    return math('MULTIPLY', keep, math('MULTIPLY', f, f))


def project(tree, pattern, coord, size, seed):
    if pattern.kind == 'PORES':
        return pore_nodes(tree, coord, size, seed)
    point = operation(tree, 'VectorMath', 'DIVIDE', coord, size)
    if pattern.kind in FUR:
        return fur_nodes(tree, point, seed, tree.nodes['Angle'].outputs[0], pattern.kind)
    if pattern.kind == 'IMAGE':
        node = tree.nodes.new('ShaderNodeTexImage')
        node.image = pattern.image
        connect(tree, node.inputs['Vector'], point)
        mono = tree.nodes.new("ShaderNodeRGBToBW")
        connect(tree, mono.inputs[0], node.outputs['Color'])
        return mono.outputs[0]
    if pattern.kind in {'WRINKLE', 'GRAIN'}:
        fine = pattern.kind == 'GRAIN'
        freq = (5,) * 3 if fine else (.45, .8, .45)
        warp = noise_signal(tree, operation(tree, 'VectorMath', 'MULTIPLY', point, freq), seed)
        if fine:
            return warp
        y = component(tree, point, 1)
        return wave(tree, operation(tree, 'Math', 'MULTIPLY_ADD', warp, .7, y), 4)
    if pattern.kind in SCALES:
        direction = flow_direction(tree, tree.nodes['Angle'].outputs[0])
        rotate = tree.nodes.new('ShaderNodeVectorRotate')
        rotate.rotation_type = 'Z_AXIS'
        rotate.invert = True
        connect(tree, rotate.inputs['Vector'], point)
        angle = operation(tree, 'Math', 'ARCTAN2', component(tree, direction, 1), component(tree, direction, 0))
        connect(tree, rotate.inputs['Angle'], angle)
        local = tree.nodes.new('ShaderNodeAttribute')
        local.attribute_name = 'gu_scale_' + tree["pattern_uid"]
        scale = operation(tree, 'Math', 'MAXIMUM', .25, operation(tree, 'Math', 'ADD', 1, local.outputs['Fac']))
        point = operation(tree, 'VectorMath', 'DIVIDE', rotate.outputs[0], scale)
        return scale_nodes(tree, point, seed, pattern.kind)
    if pattern.kind in {'VEINS', 'CRACKS', 'CELLS'}:
        def m(op, *args):
            return operation(tree, 'Math', op, *args)

        if pattern.kind != 'CELLS':
            strength, frequency = (1.4, .65) if pattern.kind == 'VEINS' else (.09, 6)
            freq = operation(tree, 'VectorMath', 'MULTIPLY', point, (frequency,) * 3)
            warp = m('MULTIPLY', strength, noise_signal(tree, freq, seed))
            point = operation(tree, 'VectorMath', 'ADD', point, warp)
        width = {'VEINS': 14, 'CRACKS': 42, 'CELLS': 6}[pattern.kind]
        rim = m('MAXIMUM', 0, m('MULTIPLY_ADD', -width, edge_distance(tree, point, seed), 1))
        value = m('MULTIPLY', rim, rim)
        return m('SUBTRACT', 1, value) if pattern.kind == 'CELLS' else value
    if pattern.kind in {'BARK', 'ROCK', 'WOOD'}:
        def scalar(op, *args):
            return operation(tree, 'Math', op, *args)

        def vector(op, *args, output=0):
            return operation(tree, 'VectorMath', op, *args, output=output)

        if pattern.kind == 'WOOD':
            radial = vector('LENGTH', vector('MULTIPLY', point, (1, 0, 1)), output=1)
            return wave(tree, scalar('MULTIPLY_ADD', .65, noise_signal(tree, point, seed), radial), 3)
        if pattern.kind == 'ROCK':
            value = noise_signal(tree, point, seed, 4)
            return scalar('ABSOLUTE', scalar('MULTIPLY_ADD', 2, value, -1))
        warp = noise_signal(tree, vector('MULTIPLY', point, (.6,) * 3), seed)
        stretched = vector('ADD', vector('MULTIPLY', point, (2, .28, 2)), scalar('MULTIPLY', .55, warp))
        edge = scalar('MINIMUM', 1, scalar('MULTIPLY', 8, edge_distance(tree, stretched, seed)))
        grain = noise_signal(tree, vector('MULTIPLY', point, (4,) * 3), seed)
        return scalar('MULTIPLY', edge, scalar('MULTIPLY_ADD', .55, grain, .45))
    if pattern.kind == 'WHITE':
        white = tree.nodes.new("ShaderNodeTexWhiteNoise")
        white.noise_dimensions = '4D'
        connect(tree, white.inputs['Vector'], operation(tree, 'VectorMath', 'FLOOR', point))
        connect(tree, white.inputs['W'], seed)
        return white.outputs['Value']
    if pattern.kind == 'VORONOI':
        cells = tree.nodes.new("ShaderNodeTexVoronoi")
        cells.voronoi_dimensions = '4D'
        cells.inputs['Scale'].default_value = 1
        cells.inputs['Detail'].default_value = 0
        connect(tree, cells.inputs['Vector'], point)
        connect(tree, cells.inputs['W'], seed)
        return operation(tree, 'Math', 'MINIMUM', 1, cells.outputs['Distance'])
    value = noise_signal(tree, point, seed, 4 if pattern.kind == 'FBM' else 0)
    if pattern.kind == 'RIDGED':
        signed = operation(tree, 'Math', 'MULTIPLY_ADD', value, 2, -1)
        return operation(tree, 'Math', 'SUBTRACT', 1, operation(tree, 'Math', 'ABSOLUTE', signed))
    return value


SCALES = {'FISH', 'REPTILE', 'HEX', 'IRREGULAR'}


def edge_distance(tree, point, seed):
    cells = tree.nodes.new("ShaderNodeTexVoronoi")
    cells.voronoi_dimensions = '4D'
    cells.feature = 'DISTANCE_TO_EDGE'
    cells.inputs['Scale'].default_value = 1
    cells.inputs['Detail'].default_value = 0
    connect(tree, cells.inputs['Vector'], point)
    connect(tree, cells.inputs['W'], seed)
    return cells.outputs['Distance']


def scale_nodes(tree, point, seed, kind):
    def m(op, *args):
        return operation(tree, 'Math', op, *args)

    if kind == 'IRREGULAR':
        return m('MINIMUM', 1, m('MULTIPLY', 7, edge_distance(tree, point, seed)))
    warp = m('SUBTRACT', noise_signal(tree, point, seed), .5)
    y = m('MULTIPLY_ADD', component(tree, point, 1), 1.6 if kind == 'FISH' else 1.1547,
          m('MULTIPLY', .18, warp))
    u = m('MULTIPLY_ADD', .5, m('FLOOR', y), component(tree, point, 0))
    x = m('ABSOLUTE', m('SUBTRACT', m('FRACT', m('MULTIPLY_ADD', warp, .12, u)), .5))
    v = m('SUBTRACT', m('FRACT', y), .5)
    if kind == 'FISH':
        arc = m('FRACT', m('MULTIPLY_ADD', 1.4, m('MULTIPLY', x, x), m('FRACT', y)))
        return m('MULTIPLY', m('MINIMUM', 1, m('MULTIPLY', 16, arc)), m('MULTIPLY_ADD', -.7, arc, 1))
    if kind == 'REPTILE':
        dist = m('SQRT', m('ADD', m('MULTIPLY', x, x), m('MULTIPLY', v, v)))
    else:
        dist = m('MAXIMUM', x, m('MULTIPLY_ADD', .5, x, m('MULTIPLY', .85, m('ABSOLUTE', v))))
    rim = m('MINIMUM', 1, m('MAXIMUM', 0, m('MULTIPLY_ADD', -9, dist, 4.5)))
    return m('MULTIPLY', rim, m('MULTIPLY_ADD', -.55, dist, 1))


def component(tree, point, axis):
    split = tree.nodes.new("ShaderNodeSeparateXYZ")
    connect(tree, split.inputs[0], point)
    return split.outputs[axis]


def wave(tree, cycles, power):
    phase = operation(tree, 'Math', 'MULTIPLY', cycles, 6.2831853)
    cosine = operation(tree, 'Math', 'COSINE', phase)
    value = operation(tree, 'Math', 'MULTIPLY_ADD', cosine, .5, .5)
    return operation(tree, 'Math', 'POWER', value, power)


def noise_signal(tree, point, seed, detail=0):
    noise = tree.nodes.new("ShaderNodeTexNoise")
    noise.noise_dimensions = '4D'
    noise.inputs['Scale'].default_value = 1
    noise.inputs['Detail'].default_value = detail
    connect(tree, noise.inputs['Vector'], point)
    connect(tree, noise.inputs['W'], seed)
    return noise.outputs['Fac']


def pattern_group(layer, pattern=None):
    pattern = pattern if pattern is not None else layer.pattern
    tree = bpy.data.node_groups.new(layer.name, 'ShaderNodeTree')
    tree.interface.new_socket(name="Alpha", in_out='OUTPUT', socket_type='NodeSocketFloat')
    result = tree.nodes.new('NodeGroupOutput')
    tree["pattern_uid"] = layer.uid
    angle = tree.nodes.new("ShaderNodeValue")
    angle.name = "Angle"
    angle.outputs[0].default_value = pattern.angle
    signal = material_signal(tree, pattern)
    connect(tree, result.inputs['Alpha'], signal)
    for index, node in enumerate(tree.nodes):
        node.location = (index // 4 * 230, -(index % 4) * 350)
    result.location = (len(tree.nodes) * 60, 0)
    return tree


def update_brush(pattern, context):
    brush = pattern.id_data
    if not isinstance(brush, bpy.types.Brush) or brush != active_brush(context):
        return
    prop = 'texture' if context.mode == 'SCULPT' else 'mask_texture'
    tex = getattr(brush, prop)
    if not tex or not tex.get("gu_surface_brush"):
        return
    if tex.users > 1:
        tex = tex.copy()
        setattr(brush, prop, tex)
    if pattern.kind != 'IMAGE':
        tex.noise_scale = pattern.size
        for key in ('gu_pores_seed_v1', 'gu_fur_seed_v1', 'gu_seed'):
            if key in tex:
                tex[key] = pattern.seed
        tex.update_tag()
    if pattern.mode != 'SURFACE':
        getattr(brush, prop + '_slot').angle = pattern.angle
    if pattern.mode in {'STROKE', 'SCATTER'}:
        brush.spacing = pattern.spacing
    if pattern.mode == 'SCATTER':
        brush.jitter = pattern.scatter
        brush['gu_scatter_seed'] = pattern.seed
        brush['gu_scatter_size'] = pattern.variation
    brush.update_tag()


def sync_group_parameters(nodes, pattern):
    nodes["Size"].outputs[0].default_value = pattern.size
    nodes["Seed"].outputs[0].default_value = pattern.seed
    if "Angle" in nodes:
        nodes["Angle"].outputs[0].default_value = pattern.angle


def update_pattern(pattern, context):
    if isinstance(pattern.id_data, bpy.types.Brush):
        update_brush(pattern, context)
        return
    mat = pattern.id_data
    if not isinstance(mat, bpy.types.Material) or not mat.node_tree:
        return
    uid = next((layer.uid for layer in mat.paint_stack.layers if layer.pattern == pattern), None)
    if uid:
        for node in mat.node_tree.nodes:
            if node.get("paint_uid") == uid and node.get("paint_role") == "pattern":
                if node.node_tree.users > 1:
                    node.node_tree = node.node_tree.copy()
                sync_group_parameters(node.node_tree.nodes, pattern)


def bake_signals(context, obj, layer, group, image, *, binding=None):
    """Emit the pattern and local coverage into separate linear channels in a scratch scene."""
    scene = bpy.data.scenes.new("Pattern Bake")
    mesh = obj.data.copy()
    copy = bpy.data.objects.new("Pattern Bake", mesh)
    mat = bpy.data.materials.new("Pattern Bake")
    try:
        scene.render.engine = 'CYCLES'
        scene.cycles.samples = 1
        scene.collection.objects.link(copy)
        copy.matrix_world = obj.matrix_world
        mesh.materials.clear()
        mesh.materials.append(mat)
        view = scene.view_layers[0]
        view.objects.active = copy
        copy.select_set(True, view_layer=view)
        tree = mat.node_tree
        if binding:
            signal = binding(tree)
        else:
            sample = tree.nodes.new("ShaderNodeGroup")
            sample.node_tree = group
            mask = tree.nodes.new("ShaderNodeAttribute")
            mask.attribute_name = "gu_mask_" + layer.uid
            color = tree.nodes.new("ShaderNodeCombineXYZ")
            connect(tree, color.inputs[0], sample.outputs['Alpha'])
            connect(tree, color.inputs[1], operation(tree, 'Math', 'SUBTRACT', 1, mask.outputs['Fac']))
            signal = color.outputs[0]
        emit = tree.nodes.new("ShaderNodeEmission")
        connect(tree, emit.inputs[0], signal)
        connect(tree, tree.get_output_node('ALL').inputs['Surface'], emit.outputs[0])
        target = tree.nodes.new("ShaderNodeTexImage")
        target.image = image
        tree.nodes.active = target
        with context.temp_override(scene=scene, view_layer=view, object=copy, active_object=copy,
                                   selected_objects=[copy], selected_editable_objects=[copy]):
            result = bpy.ops.object.bake(type='EMIT', margin=4, use_clear=True,
                                         uv_layer=mesh.uv_layers.active.name)
            if result != {'FINISHED'}:
                raise RuntimeError("Could not bake the selected UV map")
    finally:
        bpy.data.objects.remove(copy, do_unlink=True)
        bpy.data.meshes.remove(mesh)
        bpy.data.materials.remove(mat)
        bpy.data.scenes.remove(scene)


class MATERIAL_OT_pattern_bake(bpy.types.Operator):
    bl_idname = "material.pattern_bake"
    bl_label = "Bake Pattern to Paint Layer"
    bl_description = "Bake enabled channels to editable coverage images using the active UV map"
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        mat = getattr(context.object, "active_material", None)
        return bool(mat and mat.is_editable and mat.paint_stack.active and
                    mat.paint_stack.active.pattern.kind != 'NONE' and mat.paint_stack.inspection == 'MATERIAL')

    def execute(self, context):
        from .paint_stack import (new_canvas, tile_buffer, tile_numbers,
                                  select_canvas, sync_layer, layer_node)
        import numpy as np

        obj = context.object
        mat = obj.active_material
        stack = mat.paint_stack
        layer = stack.active
        if not obj.data.uv_layers.active:
            self.report({'WARNING'}, "Unwrap the mesh before baking to a texture")
            return {'CANCELLED'}
        tree = mat.node_tree
        nodes = {n.get("paint_role"): n for n in tree.nodes if n.get("paint_uid") == layer.uid}
        if layer.pattern.missing() or not all(k in nodes for k in ("pattern", "surface_keep", "surface_mask")):
            self.report({'WARNING'}, "Repair the source image or layer graph before baking")
            return {'CANCELLED'}
        source = nodes['pattern']
        temp = new_canvas(stack, "Pattern Signals", floating=True)
        outputs = []
        try:
            bake_signals(context, obj, layer, source.node_tree, temp)
            outputs.append(new_canvas(stack, layer.name + " Coverage", floating=True))
            outputs.append(new_canvas(stack, layer.name + " Local Mask", floating=True))
            data = np.empty((stack.resolution ** 2, 4), dtype=np.float32)
            rgba = np.ones_like(data)
            for tile in tile_numbers(stack):
                tile_buffer(temp, tile).pixels.foreach_get(data.ravel())
                if not np.isfinite(data).all():
                    raise ValueError("Non-finite samples in baked texture")
                for channel, image in enumerate(outputs):
                    rgba[:, 3] = np.clip(data[:, channel], 0, 1)
                    tile_buffer(image, tile).pixels.foreach_set(rgba.ravel())
            for image in outputs:
                image.update()
                image.pack()
        except (RuntimeError, ValueError) as error:
            for image in outputs:
                bpy.data.images.remove(image)
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}
        finally:
            bpy.data.images.remove(temp)

        for role, old, output, image in (("canvas", source, "Alpha", outputs[0]),
                                         ("baked_mask", nodes["surface_keep"], 0, outputs[1])):
            tex = layer_node(tree, layer, "ShaderNodeTexImage", role, old.location)
            tex.image = image
            for link in list(old.outputs[output].links):
                tree.links.new(tex.outputs['Alpha'], link.to_socket)
            tree.nodes.remove(old)
        tree.nodes.remove(nodes['surface_mask'])
        layer.coverage, layer.baked_mask = outputs
        layer.pattern.kind = 'NONE'
        layer.pattern.image = None
        sync_layer(layer, context)
        context.view_layer.update()
        select_canvas(mat)
        return {'FINISHED'}


class MATERIAL_OT_pattern_layer(bpy.types.Operator):
    bl_idname = "material.pattern_layer"
    bl_label = "Add Pattern Layer"
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        from .paint_stack import principled
        mat = getattr(context.object, 'active_material', None)
        if mat and mat.paint_stack.version == 2:
            from .paint_stack import MATERIAL_OT_paint_layer_add
            return MATERIAL_OT_paint_layer_add.poll(context)
        return bool(mat and mat.is_editable and mat.paint_stack.version in {0, 1} and
                    mat.paint_stack.inspection == 'MATERIAL' and principled(mat))

    def execute(self, context):
        from .paint_stack import append_layer, principled
        source = context.scene.surface_pattern
        if source.kind == 'NONE' or source.missing():
            self.report({'WARNING'}, "Choose a pattern or relink the source image")
            return {'CANCELLED'}
        mat = context.object.active_material
        if source.mapping == 'UV' and source.uv_map not in context.object.data.uv_layers:
            self.report({'WARNING'}, "Select a UV map or use surface mapping")
            return {'CANCELLED'}
        stack = mat.paint_stack
        index = stack.active_index + 1
        append_layer(mat, principled(mat), source)
        if stack.version == 2:
            from .paint_stack import reorder_layers
            if index < stack.active_index:
                reorder_layers(mat, stack.active_index, index)
        else:
            stack.version = 1
        context.view_layer.update()
        return {'FINISHED'}


def pore_nodes(tree, position, size, seed):
    """Match bke::surface_pattern::pores, including the 4D cell hash."""
    def vector(op, *args, output=0):
        return operation(tree, 'VectorMath', op, *args, output=output)

    def scalar(op, *args):
        return operation(tree, 'Math', op, *args)

    q = vector('DIVIDE', position, size if isinstance(size, bpy.types.NodeSocket) else (size,) * 3)
    rotated = tree.nodes.new('ShaderNodeCombineXYZ')
    for axis, row in enumerate(((2, -2, 1), (2, 1, -2), (1, 2, 2))):
        connect(tree, rotated.inputs[axis], vector('DOT_PRODUCT', q, row, output=1))
    p = vector('ADD', vector('DIVIDE', rotated.outputs[0], (3,) * 3), (.5,) * 3)
    cell = vector('FLOOR', p)
    noise = tree.nodes.new('ShaderNodeTexWhiteNoise')
    noise.noise_dimensions = '4D'
    connect(tree, noise.inputs['Vector'], cell)
    connect(tree, noise.inputs['W'], seed)
    center = vector('ADD', vector('MULTIPLY', noise.outputs['Color'], (.5,) * 3), (.25,) * 3)
    d = vector('SUBTRACT', vector('SUBTRACT', p, cell), center)
    d, keep = cell_controls(tree, cell, seed, d, 1)
    radius = vector('DOT_PRODUCT', d, d, output=1)
    f = scalar('MAXIMUM', 0, scalar('SUBTRACT', 1, scalar('MULTIPLY', 16, radius)))
    return scalar('MULTIPLY', keep, scalar('MULTIPLY', f, f))


KINDS = [('NONE', 'None', ''), ('PORES', 'Skin Pores', 'Seeded surface pores'),
         ('NOISE', 'Perlin Noise', 'Smooth noise'), ('IMAGE', 'Image', 'Grayscale image'),
         ('FUR', 'Short Fur', 'Combable fur tufts'),
         ('FBM', 'Fractal Noise', 'Noise over five frequencies'),
         ('VORONOI', 'Voronoi', 'Cell distance'),
         ('RIDGED', 'Ridged Noise', 'Folded Perlin ridges'),
         ('WHITE', 'White Noise', 'Independent values per cell'),
         ('WRINKLE', 'Wrinkles', 'Wavy skin folds'),
         ('GRAIN', 'Fine Grain', 'Fine skin variation'),
         ('FISH', 'Fish Scales', 'Overlapping scalloped rows'),
         ('REPTILE', 'Reptile Scales', 'Raised rounded plates'),
         ('HEX', 'Hex Scales', 'Staggered hexagonal armor'),
         ('IRREGULAR', 'Irregular Scales', 'Irregular cellular plates'),
         ('STRANDS', 'Fur Strands', 'Fine directional strands'),
         ('CLUMPS', 'Fur Clumps', 'Tufts with three parallel ridges'),
         ('VEINS', 'Veins', 'Meandering branching veins'),
         ('CRACKS', 'Cracks', 'Narrow fractures'),
         ('CELLS', 'Cells', 'Rounded cell membranes'),
         ('BARK', 'Bark', 'Long weathered fissures'),
         ('ROCK', 'Rock', 'Layered mineral ridges'),
         ('WOOD', 'Wood Grain', 'Warped growth rings')]


UV_KINDS = [
    ('STRIPES', "Stripes", "Smooth bands across U"),
    ('CHECKER', "Checker", "Alternating squares"),
    ('DOTS', "Dots", "Repeating spots"),
    ('WEAVE', "Weave", "Interleaved soft bands"),
]


MAPPINGS = [('OBJECT', 'Object', 'Model coordinates'), ('TRIPLANAR', 'Triplanar', 'Blend three projections'),
            ('UV', 'UV', 'Use a named UV map')]


class SurfacePattern(bpy.types.PropertyGroup):
    mapping: EnumProperty(items=MAPPINGS)
    uv_map: StringProperty(name="UV Map")
    version: IntProperty(default=1)
    kind: EnumProperty(items=KINDS, default='NONE')
    seed: IntProperty(name="Seed", min=0, max=16777215, default=7, update=update_pattern)
    size: FloatProperty(name="Size", min=.0001, soft_max=2, default=.12, precision=4, update=update_pattern)
    image: PointerProperty(type=bpy.types.Image)
    angle: FloatProperty(name="Rotation", subtype='ANGLE', min=0, max=6.283185, update=update_pattern)
    spacing: IntProperty(name="Spacing", default=50, min=1, max=1000, subtype='PERCENTAGE', update=update_brush)
    scatter: FloatProperty(name="Scatter", min=0, max=2, default=.35, update=update_brush)
    variation: FloatProperty(name="Size Variation", min=0, max=.95, default=.4, update=update_brush)
    mode: EnumProperty(name="Application", items=[
        ('SURFACE', 'Surface', 'Keep placement fixed to the model'),
        ('STENCIL', 'Stencil', 'Project a movable pattern from the viewport'),
        ('SCATTER', 'Scatter', 'Vary position, angle and size with a fixed seed'),
        ('STAMP', 'Stamp', 'Drag to set the size and angle of a single impression'),
        ('STROKE', 'Stroke', 'Repeat along the stroke direction'),
    ])
    local_scale: FloatProperty(name="Scale", default=.65, min=.25, max=1.25)
    local_density: FloatProperty(name="Density Change", default=-.45, min=-1, max=.35)
    radius: FloatProperty(name="Radius", min=.0001, default=.15, subtype='DISTANCE')
    depth: FloatProperty(name="Relief", default=-.01, soft_min=-.1, soft_max=.1, precision=4)
    previous: PointerProperty(type=bpy.types.Texture)
    previous_mapping: StringProperty()

    def assign(self, source):
        for key in ('version', 'kind', 'size', 'seed', 'mode', 'scatter', 'variation', 'angle', 'spacing', 'image', 'mapping', 'uv_map'):
            setattr(self, key, getattr(source, key))

    def missing(self):
        if self.kind != 'IMAGE':
            return False
        image = self.image
        if not image:
            return True
        if image.source != 'FILE' or image.packed_file:
            return False
        from os.path import isfile
        return not isfile(bpy.path.abspath(image.filepath, library=image.library))


def make_texture(pattern):
    image = pattern.kind == 'IMAGE'
    tex = bpy.data.textures.new("Surface " + pattern.kind.title(), 'IMAGE' if image else 'CLOUDS')
    if image:
        tex.image = pattern.image
        tex.extension = 'REPEAT'
    else:
        tex.noise_scale = pattern.size
        if pattern.kind == 'PORES':
            tex['gu_pores_seed_v1'] = pattern.seed
        elif pattern.kind in FUR:
            tex['gu_fur_seed_v1'] = pattern.seed
            tex['gu_fur_profile'] = next(i for i, k in enumerate(KINDS) if k[0] == pattern.kind)
        else:
            tex['gu_pattern_v1'] = next(i for i, entry in enumerate(KINDS) if entry[0] == pattern.kind)
            tex['gu_seed'] = pattern.seed
    return tex


_previews = None


STAMPS = {'PLATES_IMG': ('Plate Stamp', 'FISH'), 'TUFT_IMG': ('Tuft Stamp', 'FUR'),
          'SKIN_IMG': ('Skin Stamp', 'WRINKLE')}


def sample_pixels(pattern, resolution, stamp):
    tex = make_texture(pattern)
    extent = .6 if pattern.kind in FUR else 1
    try:
        values = []
        for y in range(resolution):
            for x in range(resolution):
                u, v = (x + .5) / resolution, (y + .5) / resolution
                value = tex.evaluate((u * extent, v * extent, 0))[3]
                if stamp:
                    radius_sq = (2*u - 1)**2 + (2*v - 1)**2
                    value *= min(1, max(0, 2 * (1 - radius_sq)))
                values.extend((value, value, value, 1))
        return values
    finally:
        bpy.data.textures.remove(tex)


def stamp_pattern(key):
    from types import SimpleNamespace
    return SimpleNamespace(kind=STAMPS[key][1], seed=7, size=.17)


def thumbnail(pattern, stamp=None):
    global _previews
    import bpy.utils.previews
    if _previews is None:
        _previews = bpy.utils.previews.new()
    key = stamp or pattern.kind
    if key not in _previews:
        preview = _previews.new(key)
        preview.image_size = (48, 48)
        if key in UV_KEYS:
            import numpy as np
            from .paint_stack import pattern_pixels
            signal = pattern_pixels(pattern, np.s_[0:48, 0:48], 48, 1, 1001)
            rgba = np.ones((48, 48, 4), dtype=np.float32)
            rgba[:, :, :3] = signal
            preview.image_pixels_float = rgba.ravel()
        else:
            preview.image_pixels_float = sample_pixels(pattern, 48, stamp)
    return _previews[key].icon_id


UV_KEYS = {key for key, _, _ in UV_KINDS}
CHANNEL_LABELS = {key: label for key, label, _ in KINDS + UV_KINDS}


def catalog_icon(kind):
    from types import SimpleNamespace
    if kind in STAMPS:
        return thumbnail(stamp_pattern(kind), kind)
    return thumbnail(SimpleNamespace(kind=kind, seed=7, size=.12, pattern=kind, scale=4, strength=1))


# Sampling creates temporary textures, which Blender disallows during panel drawing.
_pending_icons = set()


def load_channel_icons():
    while _pending_icons:
        catalog_icon(_pending_icons.pop())
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type in {'PROPERTIES', 'VIEW_3D', 'IMAGE_EDITOR'}:
                area.tag_redraw()


def channel_icon(settings):
    kind = settings.pattern
    icon = 0
    if kind == 'IMAGE' and settings.image:
        icon = bpy.types.UILayout.icon(settings.image)
    elif kind not in {'NONE', 'IMAGE'}:
        if _previews and kind in _previews:
            icon = _previews[kind].icon_id
        else:
            _pending_icons.add(kind)
            if not bpy.app.timers.is_registered(load_channel_icons):
                bpy.app.timers.register(load_channel_icons)
    return icon


def draw_channel_picker(row, settings, channel):
    kind = settings.pattern
    label = "Pattern" if kind == 'NONE' else CHANNEL_LABELS[kind]
    button = row.operator("paint.pattern_browser", text=label, icon='TEXTURE' if kind == 'NONE' else 'NONE')
    button.channel = channel
    if kind != 'NONE':
        clear = row.operator("paint.pattern_choose", text="", icon='X')
        clear.selection = 'NONE'
        clear.channel = channel


def active_brush(context):
    if context.mode == 'SCULPT':
        return context.tool_settings.sculpt.brush
    if context.mode == 'PAINT_TEXTURE':
        return context.tool_settings.image_paint.brush


class PAINT_OT_surface_pattern(bpy.types.Operator):
    bl_idname = "paint.surface_pattern"
    bl_label = "Surface Patterns"
    bl_options = {'UNDO'}

    action: EnumProperty(items=[('APPLY', 'Use on Brush', ''), ('CLEAR', 'Clear Pattern', '')])

    @classmethod
    def poll(cls, context):
        return active_brush(context) is not None

    def execute(self, context):
        brush = active_brush(context)
        source = context.scene.surface_pattern
        if self.action == 'APPLY' and (source.kind == 'NONE' or source.missing()):
            self.report({'WARNING'}, "Choose an available pattern or relink the image")
            return {'CANCELLED'}
        if brush.library and self.action == 'APPLY':
            paint = context.tool_settings.sculpt if context.mode == 'SCULPT' else context.tool_settings.image_paint
            ref = paint.brush_asset_reference
            local = brush.copy()
            local.name = brush.name + " · Pattern"
            local.asset_mark()
            local["gu_pattern_origin"] = {key: getattr(ref, key) for key in (
                'asset_library_type', 'asset_library_identifier', 'relative_asset_identifier')}
            if bpy.ops.brush.asset_activate(asset_library_type='LOCAL',
                                            relative_asset_identifier="Brush/" + local.name) != {'FINISHED'}:
                bpy.data.brushes.remove(local)
                return {'CANCELLED'}
            brush = local
        settings = brush.surface_pattern
        sculpt = context.mode == 'SCULPT'
        prop = 'texture' if sculpt else 'mask_texture'
        slot = getattr(brush, prop + '_slot')
        current = getattr(brush, prop)
        for key in ('gu_scatter_seed', 'gu_scatter_size'):
            if key in brush:
                del brush[key]
        if self.action == 'CLEAR':
            if settings.kind == 'NONE':
                return {'CANCELLED'}
            setattr(brush, prop, settings.previous)
            slot.map_mode = settings.previous_mapping
            for key, value in settings.get('saved_slot', {}).items():
                setattr(slot, key, value)
            for key, value in settings.get('saved_stroke', {}).items():
                setattr(brush, key, value)
            settings.previous = None
            settings.kind = 'NONE'
            settings.image = None
            if "gu_pattern_origin" in brush:
                bpy.ops.brush.asset_activate(**brush["gu_pattern_origin"].to_dict())
                if active_brush(context) != brush and brush.users == 1 and brush.use_fake_user:
                    brush.asset_clear()
                    brush.use_fake_user = False
        else:
            if settings.kind == 'NONE':
                settings.previous = current
                settings.previous_mapping = slot.map_mode
                settings['saved_slot'] = {key: getattr(slot, key) for key in ('angle', 'use_rake', 'use_random', 'random_angle')}
                settings['saved_stroke'] = {key: getattr(brush, key) for key in ('stroke_method', 'spacing', 'jitter', 'jitter_unit')}
            # The callbacks must not edit the texture being replaced.
            if current and current.get('gu_surface_brush'):
                setattr(brush, prop, None)
            settings.assign(source)
            tex = make_texture(settings)
            tex['gu_surface_brush'] = True
            setattr(brush, prop, tex)
            slot.map_mode = {'SURFACE': '3D', 'STENCIL': 'STENCIL'}.get(source.mode, 'VIEW_PLANE')
            slot.use_rake = source.mode == 'STROKE'
            slot.use_random = source.mode == 'SCATTER'
            if slot.use_random:
                brush['gu_scatter_seed'] = source.seed
                brush['gu_scatter_size'] = source.variation
                brush.jitter_unit = 'BRUSH'
                brush.jitter = source.scatter
                slot.random_angle = 6.283185
            else:
                brush.jitter_unit = settings['saved_stroke']['jitter_unit']
                brush.jitter = settings['saved_stroke']['jitter']
            slot.angle = source.angle
            brush.stroke_method = {'STAMP': 'ANCHORED', 'STROKE': 'SPACE', 'SCATTER': 'SPACE'}.get(
                source.mode, settings['saved_stroke']['stroke_method'])
            brush.spacing = source.spacing if source.mode in {'STROKE', 'SCATTER'} else settings['saved_stroke']['spacing']
        if current and current.get('gu_surface_brush') and not current.users:
            bpy.data.textures.remove(current)
        return {'FINISHED'}


FAMILIES = {
    'Noise': {'NOISE', 'FBM', 'WHITE', 'RIDGED', 'VORONOI'},
    'Skin': {'PORES', 'WRINKLE', 'GRAIN'},
    'Scales': SCALES,
    'Fur': FUR,
    'Organic': {'VEINS', 'CRACKS', 'CELLS'},
    'Natural': {'WOOD', 'BARK', 'ROCK'},
    'Images': {'IMAGE'},
}


class PAINT_OT_pattern_browser(bpy.types.Operator):
    bl_idname = "paint.pattern_browser"
    bl_label = "Surface Patterns"
    bl_options = {'INTERNAL'}

    channel: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    family: EnumProperty(name="Category", items=[('ALL', 'All', '')] +
                         [(name, name, '') for name in FAMILIES])
    search: StringProperty(name="Search", options={'TEXTEDIT_UPDATE'})

    def invoke(self, context, event):
        entries = KINDS + UV_KINDS if self.channel else KINDS
        self.icons = {kind: catalog_icon(kind) for kind, _, _ in entries if kind not in {'NONE', 'IMAGE'}}
        self.icons.update({key: catalog_icon(key) for key in STAMPS})
        return context.window_manager.invoke_popup(self, width=520)

    def draw(self, context):
        from .paint_stack import CHANNELS
        title = CHANNELS[self.channel] + " Patterns" if self.channel else "Surface Patterns"
        self.layout.label(text=title, icon='TEXTURE')
        self.layout.prop(self, "search", icon='VIEWZOOM')
        self.layout.prop(self, "family")
        grid = self.layout.grid_flow(row_major=True, columns=5, even_columns=True, even_rows=True)

        def entry(kind, label):
            if self.search.casefold() not in label.casefold():
                return
            col = grid.column()
            if kind in self.icons:
                col.template_icon(icon_value=self.icons[kind], scale=4.5)
            else:
                col.label(text="Import", icon='IMAGE_DATA')
            choose = col.operator('paint.pattern_choose', text=label)
            choose.selection = kind
            choose.channel = self.channel

        if self.channel and self.family == 'ALL':
            for key, label, _ in UV_KINDS:
                entry(key, label)
        for family, kinds in FAMILIES.items():
            if self.family in {'ALL', family}:
                for key, label, _ in KINDS:
                    if key in kinds:
                        entry(key, label)
        if self.family in {'ALL', 'Images'}:
            for key, (label, _) in STAMPS.items():
                entry(key, label)

    def execute(self, context):
        return {'FINISHED'}


class PAINT_OT_pattern_choose(bpy.types.Operator):
    bl_idname = "paint.pattern_choose"
    bl_label = "Choose Surface Pattern"
    bl_options = {'UNDO'}

    channel: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    selection: EnumProperty(items=KINDS + [(k, v[0], "Packed grayscale stamp") for k, v in STAMPS.items()] + UV_KINDS)

    def execute(self, context):
        from .paint_stack import CHANNELS
        target = context.scene.surface_pattern
        if self.channel:
            mat = getattr(context.object, "active_material", None)
            if self.channel not in CHANNELS or not mat or not mat.is_editable or not mat.paint_stack.active:
                return {'CANCELLED'}
            target = getattr(mat.paint_stack.active, self.channel + "_settings")
        elif self.selection in UV_KEYS:
            return {'CANCELLED'}
        if self.selection in STAMPS:
            key = self.selection
            image = next((im for im in bpy.data.images if im.get('gu_stamp_v1') == key and
                          not im.is_dirty and im.packed_file), None)
            if not image:
                pixels = sample_pixels(stamp_pattern(key), 256, True)
                image = bpy.data.images.new(STAMPS[key][0], 256, 256, alpha=False)
                image.colorspace_settings.name = 'Non-Color'
                image.pixels.foreach_set(pixels)
                image.update()
                image.pack()
                image['gu_stamp_v1'] = key
            target.image = image
        kind = 'IMAGE' if self.selection in STAMPS else self.selection
        if self.channel:
            if target.pattern != kind:
                target.pattern = kind
            return {'FINISHED'}
        context.scene.surface_pattern.kind = kind
        context.scene.surface_pattern.mode = ('STAMP' if kind == 'IMAGE' else
                                              'STROKE' if kind in FUR else 'SURFACE')
        context.scene.surface_pattern.mapping = 'TRIPLANAR' if kind in SCALES | {'IMAGE', 'BARK', 'WOOD'} else 'OBJECT'
        return {'FINISHED'}


def control_dab(point, xy=(0, 0)):
    return dict(name="Surface", location=point, mouse=xy, mouse_event=xy, is_start=False,
                pressure=1, size=1, time=0, x_tilt=0, y_tilt=0)


class PAINT_OT_pattern_control(bpy.types.Operator):
    """Drag on the surface to hide detail. Hold Ctrl to restore it. Esc cancels"""
    bl_idname = "paint.pattern_control"
    bl_label = "Mask Brush"
    bl_options = {'BLOCKING'}
    control: EnumProperty(items=[('MASK', 'Mask', ''), ('FLOW', 'Flow', ''),
                                 ('SCALE', 'Scale', ''), ('DENSITY', 'Density', '')])

    def invoke(self, context, event):
        self.area = context.area if context.area.type == 'VIEW_3D' else None
        if not self.area:
            self.report({'WARNING'}, "Start this brush in the 3D View")
            return {'CANCELLED'}
        self.region = next(r for r in self.area.regions if r.type == 'WINDOW')
        self.obj = context.object
        self.dabs = []
        self.drag = False
        context.window.cursor_modal_set('PAINT_BRUSH')
        self.area.header_text_set("Drag to paint a local control  •  Ctrl to restore  •  Esc to cancel")
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def cancel(self, context):
        context.window.cursor_modal_restore()
        self.area.header_text_set(None)

    def modal(self, context, event):
        from bpy_extras.view3d_utils import region_2d_to_origin_3d, region_2d_to_vector_3d
        if event.type in {'ESC', 'RIGHTMOUSE'} or context.object != self.obj:
            self.cancel(context)
            return {'CANCELLED'}
        region = self.region
        pattern = context.scene.surface_pattern
        if event.type == 'LEFTMOUSE' and event.value == 'PRESS':
            self.drag = True
            self.weight = 0 if event.ctrl else {
                'SCALE': pattern.local_scale - 1, 'DENSITY': pattern.local_density}.get(self.control, 1)
        if not self.drag:
            return {'RUNNING_MODAL'}
        if event.type == 'LEFTMOUSE' and event.value == 'RELEASE':
            self.cancel(context)
            if not self.dabs:
                return {'CANCELLED'}
            args = dict(control=self.control, stroke=self.dabs, radius=pattern.radius, weight=self.weight)
            if context.mode == 'SCULPT':
                return bpy.ops.sculpt.layer_edit('EXEC_DEFAULT', True, action='CONTROL', **args)
            layer = self.obj.active_material.paint_stack.active
            return bpy.ops.paint.pattern_field('EXEC_DEFAULT', True, uid=layer.uid, **args)
        if event.type in {'LEFTMOUSE', 'MOUSEMOVE'}:
            xy = (event.mouse_x - region.x, event.mouse_y - region.y)
            view = self.area.spaces.active.region_3d
            inv = self.obj.matrix_world.inverted_safe()
            origin = inv @ region_2d_to_origin_3d(region, view, xy)
            ray = inv.to_3x3() @ region_2d_to_vector_3d(region, view, xy)
            hit, point, normal, face = self.obj.ray_cast(origin, ray)
            if hit:
                self.dabs.append(control_dab(point, xy))
        return {'RUNNING_MODAL'}


def draw_controls(layout, context, kind):
    layout.prop(context.scene.surface_pattern, "radius", text="Brush Radius")
    row = layout.row(align=True)
    row.operator("paint.pattern_control", icon='BRUSH_DATA').control = 'MASK'
    if kind in SCALES | FUR:
        row.operator("paint.pattern_control", text="Flow Brush").control = 'FLOW'
    if kind in SCALES | FUR | {'PORES'}:
        for control in (('SCALE',) if kind in SCALES else ('SCALE', 'DENSITY')):
            row = layout.row(align=True)
            row.prop(context.scene.surface_pattern, "local_" + control.lower())
            row.operator("paint.pattern_control", text=control.title() + " Brush").control = control


class SCULPT_OT_pattern_settings(bpy.types.Operator):
    bl_idname = "sculpt.pattern_settings"
    bl_label = "Load Layer Settings"

    def execute(self, context):
        stack = context.object.data["_bp_sculpt_layers"]
        item = stack["layer_%d" % stack["active"]]
        source = context.scene.surface_pattern
        source.kind = KINDS[item["pattern"]][0]
        source.mapping = MAPPINGS[item.get("mapping", 0)][0]
        source.angle = item.get("angle", 0)
        source.uv_map = item.get("uv_map", "")
        source.image = item.get("image")
        source.size, source.seed, source.depth = item["size"], item["seed"], item["depth"]
        return {'FINISHED'}


class MATERIAL_OT_review_pattern_uv(bpy.types.Operator):
    bl_idname = "material.review_pattern_uv"
    bl_label = "Review Pattern Mapping"
    bl_options = {'UNDO'}

    choice: EnumProperty(items=[('KEEP', 'Keep UVs', ''), ('PROJECT', 'Use Triplanar', '')])

    def execute(self, context):
        mat = context.object.active_material
        layer = mat.paint_stack.active
        if not layer or layer.pattern.mapping != 'UV':
            return {'CANCELLED'}
        if self.choice == 'PROJECT':
            group = next((node for node in mat.node_tree.nodes if node.get("paint_uid") == layer.uid
                          and node.get("paint_role") == "pattern"), None)
            if not group:
                return {'CANCELLED'}
            layer.pattern.mapping = 'TRIPLANAR'
            group.node_tree = pattern_group(layer)
        layer.pattern['uv_reviewed'] = True
        return {'FINISHED'}


def draw_uv_review(layout, obj, uv_map, sculpt=False):
    stack = obj.data.get("_bp_sculpt_layers", {})
    if uv_map in obj.data.uv_layers and uv_map not in stack.get('uv_risk', '').splitlines():
        return
    box = layout.box()
    box.label(text="UV placement may have shifted", icon='ERROR')
    box.label(text="Triplanar changes pattern placement")
    row = box.row(align=True)
    if sculpt:
        row.operator("sculpt.layer_edit", text="Keep UVs").action = 'KEEP_UV'
        row.operator("sculpt.layer_edit", text="Use Triplanar").action = 'TRIPLANAR'
    else:
        row.operator("material.review_pattern_uv", text="Keep UVs").choice = 'KEEP'
        row.operator("material.review_pattern_uv", text="Use Triplanar").choice = 'PROJECT'


def draw_live_relief(layout, context):
    if context.object.use_dynamic_topology_sculpting:
        layout.label(text="Disable Dyntopo to add procedural relief", icon='INFO')
        return
    if any(m.type == 'MULTIRES' and m.show_viewport and m.sculpt_levels for m in context.object.modifiers):
        layout.label(text="Procedural relief needs a regular mesh", icon='INFO')
        return
    stack = context.object.data.get("_bp_sculpt_layers")
    item = stack and stack.get("layer_%d" % stack["active"])
    live = item and item.get("pattern")
    if live:
        box = layout.box()
        box.label(text="Live · " + item.get("name", KINDS[live][1]), icon='TEXTURE')
        if item.get('locked'):
            box.label(text="Unlock to edit", icon='LOCKED')
            return True
        box.column(align=True).template_sculpt_pattern()
        if item.get('mapping') == 2 and not item.get('uv_reviewed'):
            draw_uv_review(box, context.object, item.get('uv_map', ''), sculpt=True)
        draw_controls(box, context, KINDS[live][0])
        box.operator("sculpt.layer_edit", text="Bake Pattern").action = 'BAKE_PATTERN'
    return bool(live)


def draw_relief(box, context, source, live):
    if source.kind == 'NONE' or source.missing():
        return
    box.prop(source, 'depth')
    for update in range(2 if live else 1):
        op = box.operator("sculpt.layer_edit", text="Replace Active Pattern" if update else "Add Pattern Layer")
        op.action = 'UPDATE_PATTERN' if update else 'PATTERN'
        op.pattern_type = next(i for i, k in enumerate(KINDS) if k[0] == source.kind)
        op.name = KINDS[op.pattern_type][1]
        op.pattern_mapping = next(i for i, m in enumerate(MAPPINGS) if m[0] == source.mapping)
        op.pattern_angle = source.angle
        op.pattern_uv = source.uv_map
        op.pattern_image = source.image.name if source.image else ""
        op.pattern_seed, op.pattern_size, op.height_scale = source.seed, source.size, source.depth


def draw_material_parameters(layout, settings):
    layout.prop(settings, 'size')
    if settings.kind in SCALES | FUR:
        layout.prop(settings, 'angle')
    if settings.kind != 'IMAGE':
        layout.prop(settings, 'seed')


def draw_picker(layout, context, *, layer=False):
    source = context.scene.surface_pattern
    brush = active_brush(context)
    live = False
    if layer and context.mode == 'SCULPT':
        live = draw_live_relief(layout, context)
        if live is None:
            return
    elif layer:
        mat = context.object.active_material
        active = mat and mat.paint_stack.active
        live = active and active.pattern.kind != 'NONE'
        if live:
            box = layout.box()
            box.label(text="Live · " + active.name, icon='TEXTURE')
            settings = active.pattern
            draw_material_parameters(box, settings)
            if settings.mapping == 'UV' and not settings.get('uv_reviewed'):
                draw_uv_review(box, context.object, settings.uv_map)
            if context.area.type == 'VIEW_3D':
                draw_controls(box, context, settings.kind)
    elif brush and brush.surface_pattern.kind != 'NONE':
        live = True
        settings = brush.surface_pattern
        box = layout.box()
        name = next(label for key, label, _ in KINDS if key == settings.kind)
        box.label(text="On Brush · " + name, icon='BRUSH_DATA')
        if settings.kind != 'IMAGE':
            box.prop(settings, 'size')
        if settings.kind != 'IMAGE' or settings.mode == 'SCATTER':
            box.prop(settings, 'seed')
        if settings.mode != 'SURFACE':
            box.prop(settings, 'angle')
        if settings.mode in {'STROKE', 'SCATTER'}:
            box.prop(settings, 'spacing')
        if settings.mode == 'SCATTER':
            box.prop(settings, 'scatter')
            box.prop(settings, 'variation')
        if settings.mode == 'STENCIL':
            prefix = '' if context.mode == 'SCULPT' else 'mask_'
            box.prop(brush, prefix + 'stencil_pos', text="Position")
            box.prop(brush, prefix + 'stencil_dimension', text="Size")
        box.operator('paint.surface_pattern', text="Clear Pattern", icon='X').action = 'CLEAR'
    if live:
        header, panel = layout.panel("surface_new_layer" if layer else "surface_change_brush",
                                     default_closed=True)
        header.label(text="Add or Replace Pattern" if layer and context.mode == 'SCULPT' else
                     "Add Pattern Layer" if layer else "Change Brush Pattern")
        if not panel:
            return
        layout = panel
        if layer and context.mode == 'SCULPT':
            layout.operator("sculpt.pattern_settings", icon='EYEDROPPER')
    box = layout.box()
    box.operator("paint.pattern_browser", icon='TEXTURE')
    if source.kind != 'NONE':
        box.prop(source, 'kind', text="Pattern")
        if source.kind == 'IMAGE':
            box.template_ID_preview(source, 'image', open="image.open", rows=2, cols=4)
            if source.missing():
                box.label(text="Open or relink an image", icon='INFO')
        else:
            box.prop(source, 'size')
            box.prop(source, 'seed')
        if layer:
            if source.kind == 'IMAGE':
                box.prop(source, 'size')
            if source.kind in SCALES | FUR:
                box.prop(source, 'angle')
            box.prop(source, 'mapping', text="Mapping")
            if source.mapping == 'UV':
                box.prop_search(source, 'uv_map', context.object.data, 'uv_layers')
        if not layer:
            box.prop(source, 'mode')
            if source.mode != 'SURFACE':
                box.prop(source, 'angle')
            if source.mode in {'STROKE', 'SCATTER'}:
                box.prop(source, 'spacing')
            if source.mode == 'SCATTER':
                box.prop(source, 'scatter')
                box.prop(source, 'variation')
                if source.kind == 'IMAGE':
                    box.prop(source, 'seed')
            box.operator('paint.surface_pattern', text="Use on Brush").action = 'APPLY'
    if layer and context.mode != 'SCULPT' and source.kind != 'NONE':
        box.operator('material.pattern_layer', icon='ADD')
    if layer and context.mode == 'SCULPT':
        draw_relief(box, context, source, live)


classes = (
    SurfacePattern,
    MATERIAL_OT_review_pattern_uv,
    MATERIAL_OT_pattern_bake,
    PAINT_OT_pattern_control,
    MATERIAL_OT_pattern_layer,
    SCULPT_OT_pattern_settings,
    PAINT_OT_surface_pattern,
    PAINT_OT_pattern_browser,
    PAINT_OT_pattern_choose,
)



def register():
    bpy.types.Scene.surface_pattern = PointerProperty(type=SurfacePattern)
    bpy.types.Brush.surface_pattern = PointerProperty(type=SurfacePattern)
    bpy.types.Mesh.surface_patterns = CollectionProperty(type=SurfacePattern)


def unregister():
    global _previews
    if bpy.app.timers.is_registered(load_channel_icons):
        bpy.app.timers.unregister(load_channel_icons)
    _pending_icons.clear()
    if _previews is not None:
        from bpy.utils import previews
        previews.remove(_previews)
        _previews = None
    del bpy.types.Mesh.surface_patterns
    del bpy.types.Brush.surface_pattern
    del bpy.types.Scene.surface_pattern
