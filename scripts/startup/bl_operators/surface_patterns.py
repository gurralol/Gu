# SPDX-License-Identifier: GPL-2.0-or-later
"""Shared Surface Patterns material sampling."""
import bpy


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


def pore_nodes(tree, position, size, seed):
    """Match bke::surface_pattern::pores, including the 4D cell hash."""
    def vector(op, *args, output=0):
        return operation(tree, 'VectorMath', op, *args, output=output)

    def scalar(op, *args):
        return operation(tree, 'Math', op, *args)

    q = vector('DIVIDE', position, (size,) * 3)
    rotated = tree.nodes.new('ShaderNodeCombineXYZ')
    for axis, row in enumerate(((2, -2, 1), (2, 1, -2), (1, 2, 2))):
        connect(tree, rotated.inputs[axis], vector('DOT_PRODUCT', q, row, output=1))
    p = vector('ADD', vector('DIVIDE', rotated.outputs[0], (3,) * 3), (.5,) * 3)
    cell = vector('FLOOR', p)
    noise = tree.nodes.new('ShaderNodeTexWhiteNoise')
    noise.noise_dimensions = '4D'
    connect(tree, noise.inputs['Vector'], cell)
    noise.inputs['W'].default_value = seed
    center = vector('ADD', vector('MULTIPLY', noise.outputs['Color'], (.5,) * 3), (.25,) * 3)
    d = vector('SUBTRACT', vector('SUBTRACT', p, cell), center)
    radius = vector('DOT_PRODUCT', d, d, output=1)
    f = scalar('MAXIMUM', 0, scalar('SUBTRACT', 1, scalar('MULTIPLY', 16, radius)))
    return scalar('MULTIPLY', f, f)


from bpy.props import (CollectionProperty, EnumProperty, FloatProperty, IntProperty,
                       PointerProperty, StringProperty)


KINDS = [('NONE', 'None', ''), ('PORES', 'Skin Pores', 'Seeded surface pores'),
         ('NOISE', 'Noise', 'Smooth noise'), ('IMAGE', 'Image', 'Grayscale image')]


class SurfacePattern(bpy.types.PropertyGroup):
    version: IntProperty(default=1)
    kind: EnumProperty(items=KINDS, default='NONE')
    seed: IntProperty(name="Seed", min=0, max=16777215, default=7)
    size: FloatProperty(name="Size", min=.0001, soft_max=2, default=.12, precision=4)
    image: PointerProperty(type=bpy.types.Image)
    mode: EnumProperty(items=[('SURFACE', 'Surface', 'Keep placement fixed to the model')])
    previous: PointerProperty(type=bpy.types.Texture)
    previous_mapping: StringProperty()

    def assign(self, source):
        for key in ('version', 'kind', 'size', 'seed', 'mode', 'image'):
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


classes = (SurfacePattern,)


def register():
    bpy.types.Scene.surface_pattern = PointerProperty(type=SurfacePattern)
    bpy.types.Brush.surface_pattern = PointerProperty(type=SurfacePattern)
    bpy.types.Mesh.surface_patterns = CollectionProperty(type=SurfacePattern)


def unregister():
    del bpy.types.Mesh.surface_patterns
    del bpy.types.Brush.surface_pattern
    del bpy.types.Scene.surface_pattern
