# SPDX-License-Identifier: GPL-2.0-or-later
"""Small, editable example graphs for the filter library."""
import numpy as np
from bl_operators import material_designer as md


def graph(family):
    tree = md.new('Filters · ' + family)
    shape = md.add(tree, 'SHAPE', x=-460, y=0, Shape='STAR', Width=.7, Height=.7)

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
    elif family == '9.10':
        ids = filter_node('COMPONENTS', 'Mask')
        node = md.add(tree, 'ISLAND_GRADIENT', x=40, y=0, Angle=30.)
        md.link(tree, ids, 'ID', node, 'ID')
        md.output(tree, node, 'Value', 'height')
    elif family == '9.11':
        bevel = filter_node('BEVEL', 'Mask', Width=10.)
        node = md.add(tree, 'HEIGHT_NORMAL', x=40, y=0, Strength=8.)
        md.link(tree, bevel, 'Height', node, 'Height')
        md.output(tree, node, 'Normal', 'normal')
    elif family == '9.12':
        material = filter_node('BUNDLE', 'Roughness')
        node = md.add(tree, 'PACK_ORM', x=40, y=0)
        md.link(tree, material, 'Material', node, 'Material')
        md.output(tree, node, 'Color', 'orm')
    return tree


FAMILIES = ['9.7', '9.8', '9.9', '9.10', '9.11', '9.12']
if __name__ == '__main__':
    for family in FAMILIES:
        tree = graph(family)
        fields = md.evaluate(tree, width=167, height=131)
        assert any(np.ptp(field) > .001 for field in fields.values()), family
        print('PASS example', family)
