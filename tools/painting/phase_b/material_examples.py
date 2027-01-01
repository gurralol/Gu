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
    # Parallel sources need a common column so links do not pass behind another node.
    offsets = {'Shapes': 190, 'Noise': 125}
    for index, (key, values, links) in enumerate(rows):
        x, y = 245*index, 0
        if family in offsets:
            x = max(0, index - 1)*275
            y = (1 - 2*index)*offsets[family] if index < 2 else 0
        node = md.add(tree, key, x=x, y=y, **values)
        for socket, (i, source) in links.items():
            md.link(tree, nodes[i], source, node, socket)
        nodes.append(node)
    md.output(tree, nodes[-1], *output)
    return tree


class _Surface:
    """Lay out three readable branches with a common height field and aligned output strip."""

    def __init__(self, name, size):
        from . import material_designer as md
        self.md = md
        self.tree = md.new(name)
        self.tree.size = size
        self.name = name

    def node(self, operation, label, column, y, **values):
        links = {key: pair for key, pair in values.items() if isinstance(pair, tuple) and len(pair) == 2}
        params = {key: value for key, value in values.items() if key not in links}
        node = self.md.add(self.tree, operation, x=column*258, y=y, **params)
        node.label = label
        node.width = 195
        for socket, (src, output) in links.items():
            self.md.link(self.tree, src, output, node, socket)
        return node

    def control(self, node, key, name, lo, hi, group, description):
        from uuid import uuid5, NAMESPACE_URL
        field = self.md.expose(node, key, name=name, minimum=lo, maximum=hi, group=group, description=description)
        # Rebuilding an example must preserve its published parameter identities.
        field.uid = uuid5(NAMESPACE_URL, f"gu/materials/{self.name}/{node.label}/{key}").hex

    def finish(self, color, height, depth, roughness, *, metallic=False):
        rough = self.node('REMAP', "Surface roughness", 7, -265, Value=height,
                          ToMin=roughness[0], ToMax=roughness[1])
        self.control(rough, 'ToMax', "Peak Roughness", .12, .95, "Finish",
                     "Roughness of the raised surface")
        normal = self.node('HEIGHT_NORMAL', "Tangent normal", 7, -650, Height=height, Strength=depth, Units='METERS')
        cavity = self.node('HEIGHT_AO', "Contact shading", 7, -910, Height=height,
                           Strength=depth, Units='METERS', Radius=4)
        metal = self.node('CONSTANT', "Metal" if metallic else "Nonmetal", 7, 360, Value=float(metallic))
        for y, (src, port, channel) in zip((320, 95, -130, -355, -580, -805), (
                (metal, 'Value', 'metallic'), (color, 'Color', 'color'), (rough, 'Value', 'roughness'),
                (*height, 'height'), (normal, 'Normal', 'normal'), (cavity, 'AO', 'ao'))):
            self.md.output(self.tree, src, port, channel, x=8*258, y=y)
        for node in self.tree.nodes:
            node.select = getattr(node, 'channel', '') == 'color'
            if node.select:
                self.tree.nodes.active = node
        self.md.validate(self.tree)
        return self.tree


def bricks():
    """Staggered clay bricks with stable island variation, worn edges and recessed joints."""
    g = _Surface("Chipped Brick", 1.)
    wall = g.node('BRICK', "Brick courses", 0, 100, Columns=5, Rows=10, Scale=.936, Bevel=.16, Radius=.1)
    g.control(wall, 'Scale', "Brick Size", .78, .995, "Masonry", "Larger bricks leave narrower mortar lines")
    g.control(wall, 'Offset', "Row Offset", 0., 1., "Masonry", "Shift alternating courses by a fraction of a brick")
    g.control(wall, 'Bevel', "Edge Width", .04, .4, "Masonry", "Width of the rounded edge relative to the brick")
    grain = g.node('GRUNGE', "Chipped edges", 0, -485, Scale=24, Octaves=5, Contrast=3.1)
    g.control(grain, 'Scale', "Chip Frequency", 6, 48, "Weathering", "Coarse damage at low values")
    g.control(grain, 'Seed', "Damage Seed", 0, 999, "Weathering", "Change wear without moving the bricks")
    cut = g.node('REMAP', "Chip depth", 1, -520, Value=(grain, 'Height'), ToMin=.02, ToMax=.38)
    g.control(cut, 'ToMax', "Chip Depth", .06, .65, "Weathering", "Vary the loss of material along edges")
    broken = g.node('MATH', "Chisel relief", 2, -285, Operation='SUBTRACT', A=(wall, 'Height'), B=(cut, 'Value'))
    height = g.node('LEVELS', "Raised faces", 3, -300, Value=(broken, 'Value'), InBlack=.1, InWhite=.96)
    mask = g.node('SCAN', "Mortar boundary", 4, -290, Value=(height, 'Value'), Position=.2, Width=.26)
    island = g.node('ISLAND_RANDOM', "Kiln variation", 1, 200, ID=(wall, 'ID'), Seed=78)
    g.control(island, 'Seed', "Firing Seed", 0, 999, "Clay", "Vary each brick's firing color")
    tone = g.node('REMAP', "Clay tones", 2, 200, Value=(island, 'Value'), ToMin=.14, ToMax=.6)
    variation = g.node('MATH', "Clay texture", 3, 170, A=(tone, 'Value'), B=(cut, 'Value'))
    clay = g.node('GRADIENT_MAP', "Fired terracotta", 4, 170, Value=(variation, 'Value'),
                  Low=(.104, .029, .012, 1.), Mid=(.33, .079, .032, 1.), High=(.56, .215, .105, 1.))
    mortar = g.node('GRADIENT_MAP', "Lime mortar", 4, -640, Value=(grain, 'Height'),
                    Low=(.11, .093, .074, 1.), Mid=(.23, .20, .158, 1.), High=(.37, .33, .28, 1.))
    color = g.node('BLEND', "Lay brick on mortar", 6, 140, A=(mortar, 'Color'), B=(clay, 'Color'),
                   Mask=(mask, 'Value'))
    return g.finish(color, (height, 'Value'), .0032, (.89, .64))


def fabric():
    """A two-thread twill with warp and weft fibers following the raised yarn."""
    g = _Surface("Woven Twill", .08)
    weave = g.node('WEAVE', "Twill crossing", 0, 300, Columns=24, Rows=24, Twill=2)
    g.control(weave, 'Twill', "Twill Run", 1, 4, "Weave", "Number of crossings before changing thread direction")
    g.control(weave, 'Scale', "Thread Width", .84, 1.05, "Weave", "Vary the gaps between threads")
    weft = g.node('DIRECTIONAL', "Weft fibers", 0, -290, Scale=13, Stretch=14, Seed=8)
    warp = g.node('DIRECTIONAL', "Warp fibers", 0, -630, Scale=13, Stretch=14, Seed=3, Direction='VERTICAL')
    g.control(weft, 'Stretch', "Weft Grain", 3, 18, "Yarn", "Fine horizontal strands within the weft")
    g.control(warp, 'Stretch', "Warp Grain", 3, 18, "Yarn", "Fine vertical strands within the warp")
    blend = g.node('BLEND', "Follow the yarn", 1, -320, A=(weft, 'Height'), B=(warp, 'Height'), Mask=(weave, 'Warp'))
    fibers = g.node('SPLIT', "Fiber grain", 2, -320, Color=(blend, 'Color'))
    variation = g.node('REMAP', "Fiber strength", 3, -380, Value=(fibers, 'R'), ToMin=.64, ToMax=1.)
    height = g.node('MATH', "Thread relief", 4, -320, Operation='MULTIPLY',
                    A=(weave, 'Height'), B=(variation, 'Value'))
    tint = g.node('REMAP', "Dye the warp", 3, 180, Value=(weave, 'Warp'), ToMin=0., ToMax=.36)
    g.control(tint, 'ToMax', "Warp Contrast", 0., .6, "Yarn", "Lighten the warp against the weft")
    stain = g.node('REMAP', "Thread shading", 4, 180, Value=(height, 'Value'), ToMin=.04, ToMax=.72)
    value = g.node('MATH', "Interlaced dyes", 5, 180, A=(stain, 'Value'), B=(tint, 'Value'))
    color = g.node('GRADIENT_MAP', "Indigo and linen", 6, 180, Value=(value, 'Value'),
                   Low=(.012, .023, .06, 1.), Mid=(.052, .125, .225, 1.), High=(.67, .73, .72, 1.))
    return g.finish(color, (height, 'Value'), .00034, (.91, .75))


def scales():
    """Overlapping scales with a shared profile driving color, roughness, normals and occlusion."""
    g = _Surface("Layered Reptile Scales", .18)
    tiles = g.node('TILE_GENERATOR', "Scale rows", 0, 180, Shape='SCALE', Columns=10, Rows=12,
                   Offset=.5, Scale=1.38, ScaleJitter=.08, RotationJitter=5., Bevel=.2)
    g.control(tiles, 'Scale', "Overlap", 1.14, 1.64, "Scales", "Size each scale relative to its neighbors")
    g.control(tiles, 'RotationJitter', "Rotation Jitter", 0., 20., "Scales", "Vary individual scale angles")
    g.control(tiles, 'Bevel', "Edge Softness", .08, .5, "Scales", "Round the thin edge of each scale")
    islands = g.node('ISLAND_RANDOM', "Per-scale color", 1, 230, ID=(tiles, 'ID'), Seed=22)
    g.control(islands, 'Seed', "Marking Seed", 0, 999, "Pigment", "Redistribute the scale markings")
    tones = g.node('REMAP', "Pigment variation", 2, 200, Value=(islands, 'Value'), ToMin=-.04, ToMax=.27)
    pores = g.node('CELLS', "Fine pores", 0, -420, Scale=107, Seed=4)
    g.control(pores, 'Scale', "Pore Frequency", 32, 180, "Texture", "Number of pore cells across the tile")
    texture = g.node('REMAP', "Pore depth", 1, -430, Value=(pores, 'Height'), ToMin=.91, ToMax=1.)
    height = g.node('MATH', "Scale relief", 3, -340, Operation='MULTIPLY',
                    A=(tiles, 'Height'), B=(texture, 'Value'))
    value = g.node('MATH', "Tint the ridges", 4, 130, A=(height, 'Value'), B=(tones, 'Value'))
    color = g.node('GRADIENT_MAP', "Jade scales", 6, 110, Value=(value, 'Value'),
                   Low=(.012, .026, .017, 1.), Mid=(.047, .165, .095, 1.), High=(.51, .49, .151, 1.))
    return g.finish(color, (height, 'Value'), .0014, (.58, .26))
