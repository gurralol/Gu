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
    'Transform': (
        ('Color', 'color'),
        ('SHAPE', dict(Shape='CAPSULE', Width=.6, Height=.24), {}),
        ('COMBINE', dict(R=.16, G=.49), {'B': (0, 'Mask')}),
        ('TRANSFORM', dict(Rotation=45.), {'Color': (1, 'Color')}),
        ('REPEAT', dict(Columns=5, Rows=5), {'Color': (2, 'Color')}),
    ),
    'Noise': (
        ('Value', 'height'),
        ('CLOUDS', dict(Scale=5, Octaves=5), {}),
        ('CELLS', dict(Scale=7, Jitter=.7), {}),
        ('MATH', dict(Operation='MULTIPLY'), {'A': (0, 'Height'), 'B': (1, 'Height')}),
    ),
    'Distribution': (
        ('Height', 'height'),
        ('SHAPE', dict(Shape='STAR', Width=.95, Height=.95, Inner=.55), {}),
        ('TILE_SAMPLER', dict(Columns=8, Rows=8, Offset=.5, ScaleJitter=.5, RotationJitter=90.),
         {'Pattern': (0, 'Mask')}),
    ),
    'Color': (
        ('Color', 'color'),
        ('FRACTAL', dict(Scale=7, Octaves=6), {}),
        ('LEVELS', dict(InBlack=.24, InWhite=.76), {'Value': (0, 'Height')}),
        ('GRADIENT_MAP', dict(Low=(.018, .031, .05, 1.), Mid=(.07, .35, .39, 1.),
                              High=(.96, .76, .28, 1.)), {'Value': (1, 'Value')}),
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
