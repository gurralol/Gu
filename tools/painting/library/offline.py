# SPDX-License-Identifier: GPL-2.0-or-later
"""Add the six native editable materials to a validated 114-item core in a fresh directory."""
from collections import Counter
import csv
from pathlib import Path
import shutil
import sys
import tempfile
import zipfile

from bl_operators import material_designer as md, material_examples as examples
from bl_operators import material_pack as pack, material_publish as library


def wood():
    g = examples._Surface("Growth-Ring Wood", .42)
    knots = g.node('DIRECTIONAL', "Knots and growth", 0, 170, Scale=2, Stretch=3, Seed=7)
    g.control(knots, 'Stretch', "Elongation", 1, 6, "Growth", "Stretch the grain along the board")
    g.control(knots, 'Seed', "Knot Seed", 0, 999, "Growth", "Choose another section of timber")
    phase = g.node('REMAP', "Growth cycles", 1, 170, Value=(knots, 'Height'), ToMax=64.)
    g.control(phase, 'ToMax', "Ring Frequency", 24., 110., "Growth", "More cycles give narrower growth rings")
    rings = g.node('MATH', "Seasonal growth", 2, 170, A=(phase, 'Value'), Operation='SIN')
    late = g.node('LEVELS', "Latewood", 3, 170, Value=(rings, 'Value'), InBlack=-1., OutWhite=.63, Gamma=1.6)
    g.control(late, 'Gamma', "Light Wood", .3, 3., "Growth", "Increase the pale band between dark rings")
    fiber = g.node('DIRECTIONAL', "Fine fibers", 1, -220, Scale=17, Stretch=20, Seed=5)
    grain = g.node('REMAP', "Fiber contrast", 2, -220, Value=(fiber, 'Height'), ToMax=.37)
    g.control(grain, 'ToMax', "Grain Contrast", .08, .5, "Finish", "Emphasize fine grain along the board")
    field = g.node('MATH', "Fibrous grain", 4, 170, A=(late, 'Value'), B=(grain, 'Value'))
    color = g.node('GRADIENT_MAP', "Oiled walnut", 6, 170, Value=(field, 'Value'),
                   Low=(.028, .009, .004, 1.), Mid=(.215, .077, .028, 1.), High=(.57, .278, .112, 1.))
    return g.finish(color, (field, 'Value'), .0003, (.55, .28))


def hammered():
    g = examples._Surface("Hammered Metal", .26)
    blows = g.node('CELLS', "Hammer marks", 0, 150, Scale=18, Jitter=.98, Seed=19)
    g.control(blows, 'Scale', "Strike Count", 5, 48, "Hammer", "Strikes per side of the tile")
    g.control(blows, 'Jitter', "Irregularity", .1, 1., "Hammer", "Move blows off the regular grid")
    g.control(blows, 'Seed', "Pattern Seed", 0, 999, "Hammer", "Redistribute individual strikes")
    bowl = g.node('LEVELS', "Rounded dents", 1, 150, Value=(blows, 'Height'), Gamma=.56, InWhite=.83)
    g.control(bowl, 'Gamma', "Hammer Profile", .35, 1.2, "Hammer", "Shape the curve of each dent")
    oxidation = g.node('FRACTAL', "Fine oxidation", 0, -270, Scale=17, Octaves=5, Seed=4)
    specks = g.node('REMAP', "Pitting", 1, -270, Value=(oxidation, 'Height'), ToMax=.12)
    g.control(specks, 'ToMax', "Pitting", 0., .24, "Finish", "Vary the relief across a dent")
    height = g.node('MATH', "Forged relief", 3, -120, A=(bowl, 'Value'), B=(specks, 'Value'))
    stain = g.node('MATH', "Burnished rims", 4, 150, A=(height, 'Value'), B=(oxidation, 'Height'))
    tint = g.node('LEVELS', "Tarnish", 5, 150, Value=(stain, 'Value'), InBlack=.35, InWhite=1.28)
    color = g.node('GRADIENT_MAP', "Pewter", 6, 150, Value=(tint, 'Value'),
                   Low=(.136, .164, .171, 1.), Mid=(.4, .435, .463, 1.), High=(.8, .785, .72, 1.))
    return g.finish(color, (height, 'Value'), .0021, (.45, .19), metallic=True)


def clay():
    g = examples._Surface("Cracked Clay", .48)
    tiles = g.node('CELLS', "Drying clay", 0, 130, Scale=8, Jitter=1., Seed=17)
    g.control(tiles, 'Scale', "Patch Count", 3, 28, "Cracks", "Patches per side of the tile")
    g.control(tiles, 'Seed', "Fracture Seed", 0, 999, "Cracks", "Redistribute cracks without changing the dust")
    sand = g.node('FRACTAL', "Sandy grain", 0, -280, Scale=39, Octaves=5, Persistence=.61, Seed=3)
    g.control(sand, 'Scale', "Sand Frequency", 6, 95, "Dust", "Scale of roughness along the fissures")
    dust = g.node('REMAP', "Debris", 1, -280, Value=(sand, 'Height'), ToMin=-.049, ToMax=.049)
    edge = g.node('MATH', "Crumbling rims", 2, 130, A=(tiles, 'Edge'), B=(dust, 'Value'))
    seam = g.node('SCAN', "Fissures", 3, 130, Value=(edge, 'Value'), Position=.031, Width=.05)
    g.control(seam, 'Position', "Crack Width", .012, .089, "Cracks", "Upper limit of the recessed seam")
    g.control(seam, 'Width', "Edge Softness", .016, .12, "Cracks", "Round sharp boundaries")
    flecks = g.node('REMAP', "Dried sediment", 3, -270, Value=(sand, 'Height'), ToMin=.39, ToMax=.98)
    height = g.node('MATH', "Rough plateau", 4, 130, A=(seam, 'Value'), B=(flecks, 'Value'), Operation='MULTIPLY')
    color = g.node('GRADIENT_MAP', "Terracotta", 6, 130, Value=(height, 'Value'),
                   Low=(.026, .013, .008, 1.), Mid=(.32, .096, .039, 1.), High=(.87, .46, .22, 1.))
    return g.finish(color, (height, 'Value'), .0034, (.94, .71))


GRAPHS = (
    (examples.bricks, ('masonry', 'brick'), "Narrow Mortar", {'Brick Size': .98, 'Chip Depth': .15}),
    (examples.fabric, ('cloth', 'denim'), "Fine Twill", {'Twill Run': 1, 'Thread Width': .92}),
    (wood, ('wood', 'walnut'), "Tight Grain", {'Ring Frequency': 93., 'Light Wood': 1.1}),
    (hammered, ('metal', 'pewter'), "Planished", {'Strike Count': 31, 'Peak Roughness': .14}),
    (examples.scales, ('scales', 'organic'), "Armor", {'Overlap': 1.52, 'Rotation Jitter': 2.}),
    (clay, ('clay', 'earth'), "Parched Earth", {'Crack Width': .059, 'Edge Softness': .032}),
)


def ledger():
    with Path(__file__).with_name('ledger.csv').open(encoding='utf-8', newline='') as file:
        rows = [row for row in csv.DictReader(file) if row['pack'] == 'offline']
    if len(rows) != 120 or len({row['id'] for row in rows}) != 120:
        raise ValueError("Check offline ledger size and identifiers")
    return rows


def check(report, rows):
    expected = {row['id']: row['kind'] for row in rows}
    counts = Counter(expected.values())
    if (report['id'] != 'paint-core' or report['counts'] != counts or
            {i['id']: i['kind'] for i in report['items']} != expected):
        raise ValueError(f"Expected paint-core with exact ledger IDs and counts {counts}")


def build(source, root):
    root, source = root.resolve(), source.resolve()
    archive = root.with_suffix('.zip')
    if root.exists() or archive.exists() or source in root.parents:
        raise ValueError("Choose a fresh output folder and ZIP outside the source")
    rows = ledger()
    check(pack.validate_pack(source), [r for r in rows if r['kind'] != 'procedural'])
    graphs = sorted((r for r in rows if r['kind'] == 'procedural'), key=lambda r: r['id'])
    with tempfile.TemporaryDirectory(dir=root.parent) as temp:
        stage = Path(temp)/'Core'
        shutil.copytree(source/'assets', stage/'assets')
        for row, (constructor, tags, name, preset) in zip(graphs, GRAPHS, strict=True):
            tree = constructor()
            print(row['id'], tree.name, flush=True)
            params = {p.name: p.uid for p in md.parameters(tree)}
            overrides = {params[key]: value for key, value in preset.items()}
            record = 'scripts/startup/bl_operators/material_examples.py' if constructor.__module__ == examples.__name__ \
                else 'tools/painting/library/offline.py'
            library.write(stage, tree, uid=row['id'], title=row['brief'], tags=tags, presets={name: overrides},
                          record=record, origin='original', catalog='Material Paint/Procedural Materials')
        report = pack.build_pack(stage, uid='paint-core', version=2)
        check(report, rows)
        pack.validate_pack(stage, inspect=True)
        compressed = stage.with_suffix('.zip')
        size = 0
        with zipfile.ZipFile(compressed, 'x', zipfile.ZIP_DEFLATED) as out:
            for path in sorted(stage.rglob('*')):
                if path.is_file():
                    out.write(path, path.relative_to(stage))
                    size += path.stat().st_size
        print(report['counts'], 'bytes', size, 'compressed', compressed.stat().st_size)
        stage.rename(root)
        compressed.rename(archive)


if __name__ == '__main__':
    build(*map(Path, sys.argv[sys.argv.index('--')+1:]))
