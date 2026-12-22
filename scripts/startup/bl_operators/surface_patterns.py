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
