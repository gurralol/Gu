# SPDX-License-Identifier: GPL-2.0-or-later
"""Native material generators. Dependencies bind to the destination and never own hand paint."""
from typing import NamedTuple

import numpy as np
from . import material_recipe as recipe, material_stack_v2 as v2, material_eval_masks, paint_maps
from .material_cache import Budget, MIB


CREASE_GENERATORS = {'RECESS', 'EDGE', 'EDGE_BREAK', 'WEAR', 'DIRT'}
_crease_cache = Budget(128 * MIB)


def manual_map(entry):
    return bool(entry and entry.image and entry.signature.startswith('MB3/'))


def baked_source(entry, effect):
    return manual_map(entry) and not entry.stale and effect.use_baked_map


def crease_map(inputs, effect, role, entry):
    """Keep local radii independent of other layers, the inspector and explicit high-poly bakes."""
    if baked_source(entry, effect):
        return paint_maps.map_values(inputs.stack, role, inputs.tile)
    if (entry and not entry.stale and entry.signature.startswith(paint_maps.CREASE_SIGNATURES[role]) and
            effect.crease_radius == paint_maps.CREASE_RADIUS):
        return paint_maps.map_values(inputs.stack, role, inputs.tile)

    import bpy
    from .material_bake import evaluated
    from .material_bake_surface import geometry_map
    obj = inputs.obj
    slots = {i for i, slot in enumerate(obj.material_slots) if slot.material == inputs.stack.id_data}
    with evaluated(bpy.context, obj, inputs.stack.uv_map) as mesh:
        key = (paint_maps.fingerprint(mesh, slots, inputs.size), inputs.tile, role, effect.crease_radius)
        data = _crease_cache.get(key)
        if data is None:
            data = geometry_map(mesh, slots, inputs.size, role, effect.crease_radius, inputs.tile)
            _crease_cache.put(key, data, data.nbytes)
        return data


class Generator(NamedTuple):
    label: str
    maps: tuple
    sample: object
    optional: tuple = ()
    outputs: tuple = ('mask',)
    threshold: float = .5
    width: float = .15
    noise: float = 0.


def _edge(g):
    return g.field('CURVATURE')


GENERATORS = {'EDGE': Generator("Edge Band", ('CURVATURE',), _edge, threshold=.59, width=.075)}
PRESETS = {'offline-generator-001': 'EDGE'}
SMART = {}


def issues(stack, effect):
    spec = GENERATORS.get(effect.generator)
    if not spec:
        yield f"{effect.name}: unavailable generator {effect.generator}"
        return
    for role in spec.maps:
        item = stack.maps.get(role)
        if effect.generator in CREASE_GENERATORS and manual_map(item):
            continue
        if not item or not item.image or item.stale:
            yield f"{effect.name}: rebake {role.replace('_', ' ').title()}"


def bind(context, stack, required):
    # Stale high-poly or hand-configured bakes belong to the artist. Live crease
    # masks can fall back to the local geometry without overwriting those images.
    required = tuple(role for role in dict.fromkeys(required)
                     if role not in paint_maps.CREASE_ROLES or not manual_map(stack.maps.get(role)))
    if not required:
        return
    if all(key in (*recipe.MAPS, 'NORMAL', 'POSITION', 'COVERAGE') for key in required):
        if recipe.bind_maps(context, stack, required) and stack.layers:
            recipe.refresh(stack)
    else:
        from .material_bake import bake_roles
        bake_roles(context, required)


class Samples:
    def __init__(self, inputs, effect):
        self.inputs = inputs
        self.effect = effect
        self.obj = inputs.obj
        self.size = inputs.size
        self.tile = inputs.tile
        self.valid = None
        self.fields = {}
        # Map frequency to the object's longest physical dimension, retaining UV tiling.
        self.frequency = min(4096, max(self.obj.dimensions) / effect.size * effect.scale / 8.)

    def field(self, role, *, vector=False, fallback=None):
        if role not in self.fields:
            from .paint_maps import map_values
            key = role if self.tile == 1001 else f"{role}.{self.tile}"
            entry = self.inputs.stack.maps.get(key)
            if fallback is not None and (not entry or entry.stale or not entry.image):
                return fallback
            if self.effect.generator in CREASE_GENERATORS and role in paint_maps.CREASE_ROLES:
                data = crease_map(self.inputs, self.effect, role, entry)
                if self.inputs.pad_creases:
                    self.inputs.crease_coverage = data[..., 3] > 0
            else:
                data = map_values(self.inputs.stack, key)
            if data.shape != (self.size, self.size, 4):
                raise ValueError(f"{role}: rebake at the texture set resolution")
            valid = data[:, :, 3]
            self.valid = valid if self.valid is None else np.minimum(self.valid, valid)
            self.fields[role] = data
        return self.fields[role][..., :3] if vector else self.fields[role][..., 0]

    def noise(self, factor=1., delta=0):
        return .5 + material_eval_masks._breakup(self.size, self.tile, self.frequency*factor,
                                                   (self.effect.seed + delta) % 16777216)

    def coordinates(self):
        y, x = np.ogrid[:self.size, :self.size]
        return tuple(((v.astype(np.float32) + .5)/self.size + off) * self.frequency for v, off in
                     ((x, (self.tile-1001) % 10), (y, (self.tile-1001) // 10)))


def evaluate(inputs, effect):
    reason = next(issues(inputs.stack, effect), None)
    if reason:
        raise ValueError(reason)
    fields = Samples(inputs, effect)
    value = GENERATORS[effect.generator].sample(fields)
    if value.shape != (inputs.size, inputs.size) or not np.isfinite(value).all():
        raise ValueError("Invalid generator output: " + effect.name)
    floor = None
    if effect.generator in CREASE_GENERATORS:
        floor = 0. if effect.generator in {'RECESS', 'DIRT'} else .5
    breakup = fields.noise() - .5 if effect.generator == 'EDGE_BREAK' and effect.noise else None
    return material_eval_masks.mask(effect, value.astype(np.float32), inputs.tile, fields.valid,
                                    floor=floor, breakup=breakup)


def attach(layer, key, *, seed=7, size=.1, **values):
    spec = GENERATORS[key]
    options = dict(kind='GENERATOR', generator=key, size=size, seed=seed, threshold=spec.threshold,
                   width=spec.width, noise=spec.noise)
    options.update(values)
    return v2.add_effect(layer, spec.label, **options)


def roles(kind, preset):
    if kind == 'smart':
        return recipe.MAPS if preset == 'offline-smart-001' else tuple(dict.fromkeys(
            role for row in SMART[preset][1] for key in row[4] for role in GENERATORS[key].maps))
    return GENERATORS[PRESETS.get(preset, preset)].maps


def make(context, kind, preset, *, insert=True, resolution=1024):
    if kind == 'smart':
        if preset == 'offline-smart-001':
            return recipe.apply_steel(context, insert=insert, resolution=resolution)
        return make_smart(context, preset, insert, resolution)
    key = PRESETS.get(preset, preset)
    if key not in GENERATORS or kind not in {'mask', 'generator'}:
        raise ValueError("Choose a supported mask or generator")
    current = recipe.target(context).active_material
    if current and current.native_paint.version:
        spec = GENERATORS[key]
        required = set(spec.maps)
        if 'AO' in spec.optional and any(e.role == 'AO' for e in current.native_paint.entries):
            required.add('AO')
        return recipe.native_recipe(context, current, 'SHELF_MASK', required=required, effect=key)
    if not current or not current.paint_stack.active:
        raise ValueError("Select the target layer for this mask")
    with recipe.destination(context, current.name, True, current.paint_stack.resolution) as mat:
        stack = mat.paint_stack
        bind(context, stack, GENERATORS[key].maps)
        if not stack.active.visible or all(getattr(stack.active, 'lock_'+role) for role in v2.ROLES):
            raise ValueError("Show the layer and unlock a channel before applying a mask")
        attach(stack.active, key)
        recipe.sync_effects(stack.active)
    return mat


def directional(normal, direction, transform=None):
    """Signed cosine using inverse-transpose normals. Non-uniform and mirrored scale matter."""
    axis = np.asarray(direction, np.float32)
    if np.linalg.norm(axis) <= 1e-8:
        raise ValueError("Choose a nonzero direction")
    axis = axis / np.linalg.norm(axis)
    if transform is not None:
        matrix = np.asarray(transform, np.float32)[:3, :3]
        try:
            normal = normal @ np.linalg.inv(matrix)
        except np.linalg.LinAlgError as error:
            raise ValueError("The object has a zero scale axis") from error
    length = np.maximum(1e-8, np.linalg.norm(normal, axis=-1))
    return np.clip(normal @ axis / length, -1, 1)


def slope(g):
    matrix = g.obj.matrix_world if g.effect.world else None
    normal = 2*g.field('NORMAL', vector=True) - 1
    return .5 + .5 * directional(normal, g.effect.direction, matrix)


def elevation(g):
    # The position map contains normalized bounding-box coordinates.
    p = g.field('POSITION', vector=True)
    axis = np.asarray(g.effect.direction, np.float32)
    if g.effect.world:
        axis = np.asarray(g.obj.matrix_world, np.float32)[:3, :3].T @ axis
    extent = np.asarray(g.obj.bound_box[6]) - np.asarray(g.obj.bound_box[0])
    axis = axis * np.abs(extent)
    length = np.abs(axis).sum()
    return .5 + (p - .5) @ (axis / max(1e-8, length))


def selection(g):
    return (g.field('MATERIAL_ID') == g.effect.selection).astype(np.float32)


def recess(g):
    return np.sqrt(np.clip(g.field('CAVITY'), 0, 1))


def streaks(g):
    # Project onto planes along gravity. The same 3D position has the same stripe across UV cuts.
    axis = np.array(g.effect.direction, dtype=np.float32)
    if g.effect.world:
        axis = np.asarray(g.obj.matrix_world.inverted_safe(), np.float32)[:3, :3] @ axis
    axis /= max(np.linalg.norm(axis), 1e-8)
    base = np.eye(3, dtype=np.float32)[np.argmin(np.abs(axis))]
    side = np.cross(axis, base)
    cross = np.cross(axis, side)
    p = g.field('POSITION', vector=True)
    x = p @ (side + cross*.37)
    y = p @ axis
    phase = x * g.frequency * np.pi * 2 + g.effect.seed
    return (.5 + .19*np.sin(phase + np.sin(y*4)) + .2*np.sin(phase * 2.37)
            + .09*np.cos(phase * 4.14 + 3*y)).astype(np.float32)


GENERATORS.update({
    'RECESS': Generator("Recess Depth", ('CAVITY',), recess, threshold=.16),
    'SLOPE': Generator("Slope", ('NORMAL',), slope, threshold=.78, width=.42),
    'ELEVATION': Generator("Elevation", ('POSITION',), elevation, width=.8),
    'EDGE_BREAK': Generator("Curvature Breakup", ('CURVATURE',), _edge, threshold=.57, width=.09, noise=.32),
    'STREAKS': Generator("Directional Streaks", ('POSITION',), streaks, threshold=.7, width=.3),
    'MATERIAL_ID': Generator("Material ID", ('MATERIAL_ID',), selection, width=0.),
    'THICKNESS': Generator("Thickness", ('THICKNESS',), lambda g: g.field('THICKNESS')),
    'DIRECTIONAL': Generator("Directional Falloff", ('NORMAL',),
                             lambda g: np.maximum(2*slope(g)-1, 0), width=1.),
})
PRESETS.update({f"offline-generator-{i:03d}": key for i, key in enumerate(
    ('EDGE', 'RECESS', 'SLOPE', 'ELEVATION', 'EDGE_BREAK', 'STREAKS'), 1)})


def scratches(g):
    x, y = g.coordinates()
    offset = g.effect.seed * .312
    line = np.abs(np.sin((y + .24*x)*np.pi + offset))
    stops = np.sin(x*.76 + offset) * np.sin(y*4.32)
    return np.clip(1 - line * 7, 0, 1) * np.clip(stops * 2.4, 0, 1)


def chips(g):
    return .34 + (_edge(g) - .5) * 1.25 + (g.noise()-.5)*.8 + (g.noise(4, 13)-.5)*.34


def oxidation(g):
    return g.noise(.43) * .75 + recess(g)*.42 + g.noise(2.5, 37)*.25


def exposure(g):
    return np.maximum(chips(g), scratches(g))


GENERATORS.update({
    'WEAR': Generator("Convex Wear", ('CURVATURE',), _edge, threshold=.56, width=.05, noise=.16),
    'DIRT': Generator("Cavity Dirt", ('CAVITY',), recess, threshold=.14, width=.28, noise=.18),
    'CHIPS': Generator("Paint Chips", ('CURVATURE',), chips, threshold=.59, width=.035),
    'SCRATCH': Generator("Scratches", (), scratches, threshold=.28, width=.3),
    'EXPOSE': Generator("Metal Exposure", ('CURVATURE',), exposure, threshold=.61, width=.12),
    'OXIDE': Generator("Patchy Oxidation", ('CAVITY',), oxidation, threshold=.56, width=.17),
})
PRESETS.update({'offline-mask-001': 'WEAR', 'offline-mask-002': 'DIRT', 'offline-mask-004': 'OXIDE'})

# Each finish lists editable layers in build order. The channel constants are linear.
SMART['offline-smart-002'] = ("Tarnished Brass", (
    ("Burnished brass", (.76, .46, .125), .29, 1., (), 0.),
    ("Verdigris", (.047, .21, .155), .88, .04, ('OXIDE',), .043),
    ("Dark deposits", (.042, .018, .008), .73, .1, ('DIRT',), .025),
    ("Polished edges", (.93, .69, .25), .2, 1., ('EXPOSE',), -.03),
))


def make_smart(context, preset, insert, resolution):
    if preset not in SMART:
        raise ValueError("Unavailable material recipe")
    name, rows = SMART[preset]
    current = recipe.target(context).active_material
    if insert and current and current.native_paint.version:
        required = set(roles('smart', preset))
        if any('AO' in GENERATORS[key].optional for row in rows for key in row[4]) and any(
                e.role == 'AO' for e in current.native_paint.entries):
            required.add('AO')
        return recipe.native_recipe(context, current, 'SHELF_MATERIAL', required=required, effect=preset)
    with recipe.destination(context, name, insert, resolution) as mat:
        stack = mat.paint_stack
        bind(context, stack, roles('smart', preset))
        group = recipe.new_group(stack, name)
        group.recipe = preset
        for index, (label, color, roughness, metallic, keys, height) in enumerate(rows):
            layer = recipe.insert_layer(mat, label, group=group.name)
            layer.color = color
            layer.roughness, layer.metallic, layer.height = roughness, metallic, height
            for key in keys:
                attach(layer, key, seed=7+index*17, size=max(.00001, max(context.object.dimensions)/25))
            if keys:
                recipe.sync_effects(layer)
        mat.diffuse_color = (*rows[0][1], 1)
    return mat


def accumulation(g, kind):
    """Gravity, local occlusion and independent coarse and fine breakup."""
    up = slope(g)
    occlusion = 1 - g.field('AO', fallback=1.)
    fine = g.noise(1.7)
    if kind == 'DUST':
        return up*.73 + occlusion*.23 + fine*.27
    if kind == 'SNOW':
        return up + (fine-.5)*.24 + occlusion*.08
    if kind == 'RUNOFF':
        wall = 1 - np.abs(2*up-1)
        return streaks(g)*(.42 + wall*.58) + occlusion*.18
    broad = g.noise(.38, 51)
    low = 1-elevation(g)
    if kind == 'MUD':
        return low*.76 + .32*(broad-.5) + .21*fine + .16*occlusion
    return .23*low + .22*up + .34*broad + .18*fine + .23*occlusion


for key, label, cutoff, width in (
        ('DUST', "Upward Dust", .73, .38), ('SNOW', "Fresh Snow", .83, .09),
        ('RUNOFF', "Runoff", .62, .2), ('MUD', "Splashed Mud", .69, .14),
        ('MOSS', "Moss", .5, .15)):
    required = ('NORMAL',) if key in {'DUST', 'SNOW'} else ('NORMAL', 'POSITION')
    GENERATORS[key] = Generator(label, required, lambda g, k=key: accumulation(g, k),
                                optional=('AO',), threshold=cutoff, width=width)

PRESETS['offline-mask-003'] = 'DUST'
SMART['offline-smart-004'] = ("Dusty Stone", (
    ("Limestone", (.38, .32, .24), .76, 0., (), 0.),
    ("Mineral veins", (.19, .145, .092), .61, 0., ('STREAKS',), -.014),
    ("Deposits", (.14, .096, .049), .87, 0., ('DIRT',), .01),
    ("Chalk dust", (.69, .59, .43), .94, 0., ('DUST',), .027),
))


def from_surface(layer, settings):
    """Snapshot shared Surface Pattern controls, independent of the scene and brush."""
    kind = {'GRAIN': 'SKIN', 'REPTILE': 'RIDGES', 'FISH': 'RIDGES'}.get(settings.kind, settings.kind)
    if kind not in GENERATORS:
        raise ValueError("Choose Skin Pores, Grain, Veins, Scales or Wood Grain")
    return attach(layer, kind, seed=settings.seed, size=settings.size, angle=settings.angle)


def detail(g, kind):
    u, v = g.coordinates()
    c, s = np.cos(g.effect.angle), np.sin(g.effect.angle)
    x = u*c - v*s + (g.effect.seed % 103) * .17
    y = u*s + v*c + (g.effect.seed % 41) * .27
    if kind == 'SKIN':
        return g.noise(.25)*.63 + g.noise(4)*.37
    if kind == 'PORES':
        dx = (x + .52*g.noise(1.7))%1 - .5
        dy = (y + .44*g.noise(1.8, 41))%1 - .5
        return np.maximum(0, 1 - (dx*dx + dy*dy)*16)
    if kind == 'VEINS':
        meander = (g.noise(.29)-.5) * 2.
        branch = np.sin(2.4*y + .91*x + meander*2)
        return np.exp(-50*np.minimum(np.sin(1.6*x + meander)**2, branch**2 + (np.sin(x*1.6) * .3)**2))
    if kind == 'RIDGES':
        dx = (x + .5*(np.floor(y)%2))%1 - .5
        dy = y%1 - .5
        return np.exp(-100*(np.sqrt(dx*dx+dy*dy)-.435)**2)
    if kind == 'WOOD':
        return .5 + .5*np.sin(x*3.1 + 6*g.noise(.23) + .38*np.sin(y*.57))
    # Warp and weft alternate on every crossing, exposing only the upper thread.
    row = (np.floor(x)+np.floor(y)) % 2
    warp = np.sin(np.pi*(x%1))
    weft = np.sin(np.pi*(y%1))
    weave = np.where(row, warp, weft)
    if kind == 'SEAM':
        return weave * np.clip(.3 + 2.8*(_edge(g)-.5), 0, 1)
    return weave


for key, label in (('SKIN', "Skin Variation"), ('PORES', "Pores"), ('VEINS', "Veins"),
                   ('RIDGES', "Scale Ridges"), ('WEAVE', "Fabric Weave"), ('SEAM', "Thread Abrasion"),
                   ('WOOD', "Wood Grain")):
    GENERATORS[key] = Generator(label, ('CURVATURE',) if key == 'SEAM' else (),
                                lambda g, k=key: detail(g, k), width=.55 if key != 'SKIN' else .42)

GENERATORS['NOISE'] = Generator("Noise", (), lambda g: g.noise(1), width=1.)
GENERATORS['HIGHLIGHT'] = Generator("Painted Highlight", ('NORMAL',),
                                     lambda g: np.round(slope(g)*5)/5 + .15*(g.noise()-.5),
                                     threshold=.78, width=.14)
PRESETS.update({'offline-mask-005': 'SEAM', 'offline-mask-006': 'HIGHLIGHT'})
SMART.update({
    'offline-smart-003': ("Worn Satchel Leather", (
        ("Oiled hide", (.17, .044, .017), .49, 0., (), 0.),
        ("Pitted grain", (.11, .018, .009), .78, 0., ('PORES',), -.014),
        ("Faded seams", (.46, .22, .074), .71, 0., ('SEAM',), .028),
        ("Crease dye", (.05, .01, .004), .57, 0., ('DIRT',), -.02),
    )),
    'offline-smart-005': ("Glazed Pottery", (
        ("Fired clay", (.42, .105, .055), .81, 0., (), 0.),
        ("Celadon glaze", (.045, .28, .22), .18, 0., ('ELEVATION',), .04),
        ("Glaze drips", (.032, .153, .125), .15, 0., ('RUNOFF', 'ELEVATION'), .06),
        ("Glaze chips", (.59, .34, .2), .73, 0., ('CHIPS',), -.05),
    )),
    'offline-smart-006': ("Hand-Painted Wood", (
        ("Heartwood", (.19, .062, .022), .56, 0., (), 0.),
        ("Growth rings", (.36, .14, .037), .43, 0., ('WOOD',), .014),
        ("Cuts", (.074, .023, .008), .72, 0., ('SCRATCH',), -.03),
        ("Dry brush", (.54, .29, .084), .41, 0., ('HIGHLIGHT', 'WOOD'), .022),
    )),
})
