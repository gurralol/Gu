# SPDX-License-Identifier: GPL-2.0-or-later
"""Small, editable examples using the same node menus and compiler as artist graphs."""

# Each row contains an operation ID, editable constants, and incoming links by row and socket.
TINY = {
    'Shapes': (
        ('Mask', 'height'),
        ('SHAPE', dict(Shape='STAR', Width=.94, Height=.94, Rotation=18., Inner=.58), {}),
        ('SHAPE', dict(Shape='ELLIPSE', Width=.29, Height=.29), {}),
        ('SDF', dict(Operation='DIFFERENCE'), {'A': (0, 'Distance'), 'B': (1, 'Distance')}),
    ),
    'Math': (
        ('Value', 'height'),
        ('COORDINATES', dict(Space='CENTERED'), {}),
        ('VECTOR_MATH', dict(Operation='LENGTH'), {'A': (0, 'Position')}),
        ('REMAP', dict(FromMin=.5, FromMax=0.), {'Value': (1, 'Value')}),
    ),
}


def tiny(family):
    """Create a short worked example for one family of operations."""
    from . import material_designer as md
    tree = md.new(family + " Example")
    output, *rows = TINY[family]
    nodes = []
    for index, (key, values, links) in enumerate(rows):
        node = md.add(tree, key, x=240*index, y=0, **values)
        for socket, (i, source) in links.items():
            md.link(tree, nodes[i], source, node, socket)
        nodes.append(node)
    md.output(tree, nodes[-1], *output)
    return tree
