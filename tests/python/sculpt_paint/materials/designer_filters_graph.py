# SPDX-License-Identifier: GPL-2.0-or-later
"""Small, editable example graphs for the filter library."""
import numpy as np
from bl_operators import material_designer as md


def graph(family):
    tree = md.new('Filters · ' + family)
    position = md.add(tree, 'COORDINATES', x=-955, y=0, Space='CENTERED')
    length = md.add(tree, 'VECTOR_MATH', x=-710, y=0, Operation='LENGTH')
    shape = md.add(tree, 'COMPARE', x=-460, y=0, Operation='LESS', B=.36)
    md.link(tree, position, 'Position', length, 'A')
    md.link(tree, length, 'Value', shape, 'A')

    def filter_node(key, socket, **params):
        node = md.add(tree, key, x=-200, y=0, **params)
        md.link(tree, shape, 'Mask', node, socket)
        return node

    if family == '9.7':
        node = filter_node('GAUSSIAN_BLUR', 'Value', Radius=14)
        md.output(tree, node, 'Value', 'height')
    elif family == '9.8':
        node = filter_node('SWIRL', 'Value', Strength=200.)
        md.output(tree, node, 'Value', 'height')
    elif family == '9.9':
        node = filter_node('BEVEL', 'Mask', Width=15.)
        md.output(tree, node, 'Height', 'height')
    return tree


FAMILIES = ['9.7', '9.8', '9.9']
if __name__ == '__main__':
    for family in FAMILIES:
        tree = graph(family)
        fields = md.evaluate(tree, width=167, height=131)
        assert any(np.ptp(field) > .001 for field in fields.values()), family
        print('PASS example', family)
