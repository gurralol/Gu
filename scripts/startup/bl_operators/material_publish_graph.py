# SPDX-License-Identifier: GPL-2.0-or-later
"""Portable Material Designer inputs, inspection and swatches for the local pack format."""
import json
import math
import re

import numpy as np

from . import material_shelf_preview as views

FEATURE = 'material-designer-v1'
TREE = 'MaterialDesignerTree'


def embedded(tree, images):
    """Describe the exact nested resources carried by the standalone blend payload."""
    from . import material_designer as md
    children = {}
    pending = [tree]
    while pending:
        for node in pending.pop().nodes:
            child = getattr(node, 'child', None)
            if child and child not in children:
                children[child] = dict(name=child.name, outputs=md.outputs(child))
                pending.append(child)
    return dict(graphs=list(children.values()), images=[dict(name=i['name'], sha256=i['sha256']) for i in images],
                required_maps=sorted(md.required_maps(tree)))


def clone(tree, image_copy, seen=None):
    """Own every nested graph and packed input. Published trees never point to a previous revision."""
    if seen is None:
        seen = {}
    if tree not in seen:
        if tree.bl_idname != TREE:
            raise ValueError(f"{tree.name}: choose a Material Designer graph")
        result = seen[tree] = tree.copy()
        result.asset_clear()
        for key in list(result.keys()):
            if key.startswith("publication_"):
                del result[key]
        for node in result.nodes:
            if getattr(node, 'image', None):
                node.image = image_copy(node.image)
            if getattr(node, 'child', None):
                node.child = clone(node.child, image_copy, seen)
    return seen[tree]


def inputs(tree):
    from . import material_designer as md
    fields = {}
    for i, p in enumerate(md.parameters(tree)):
        key = re.sub('[^a-z0-9]+', '_', p.name.lower()).strip('_')[:64]
        if not key or key in fields or key in {'con', 'prn', 'aux', 'nul'}:
            key = 'control_' + str(i+1)
            while key in fields:
                key += '_'
        fields[key] = dict(min=p.minimum, default=p.value, max=p.maximum, unit=p.unit or 'value')
    return fields


def metadata(tree, kind):
    from . import material_designer as md, material_graph
    if tree.bl_idname != TREE:
        raise ValueError("Choose a Material Designer graph")
    md.validate(tree)
    roles = md.outputs(tree)
    if not roles:
        raise ValueError("Connect at least one graph output")
    if kind == 'filter':
        def has_source(plan):
            return (any(getattr(n, 'op', '') == 'SOURCE' for n in plan.steps) or
                    any(has_source(child) for child in plan.groups.values()))
        if roles.get('color') != 'COLOR' or not has_source(material_graph.Plan(tree, ['color'])):
            raise ValueError("Connect a Source Image to the filter's color output")
    if kind == 'mask' and not ({'mask', 'height'} & roles.keys()):
        raise ValueError("A mask must provide mask or height")
    return dict(features=[FEATURE], required_maps=sorted(md.required_maps(tree)),
                inputs=inputs(tree), outputs=list(roles), dimensions_m=[float(tree.size)]*2,
                tiling='XY' if tree.wrap else 'NONE')


def configure(tree, controls, presets, seed, size):
    from . import material_designer as md
    if controls:
        md.set_overrides(tree, controls)
    if size is not None:
        if not math.isfinite(size) or size <= 0:
            raise ValueError("Use a positive tile width in meters")
        tree.size = size
    if seed is not None:
        if type(seed) is not int or not 0 <= seed <= 2147483647:
            raise ValueError("Choose a nonnegative 32-bit seed")
        tree.seed = seed
    for name, values in (presets or {}).items():
        if not name.strip() or tree.presets.get(name):
            raise ValueError("Use unique preset names")
        preset = tree.presets.add()
        preset.name = name
        preset.values_json = json.dumps(values, allow_nan=False)


def fixture(width, roles):
    """Portable reference maps for catalog previews only. Never bind these to a painted object."""
    y, x = (np.indices((width, width), dtype=np.float32)+.5)/width
    r = np.hypot(x-.5, y-.5)
    rim = np.exp(-((r-.365)*52)**2)
    groove = np.exp(-((r-.278)*32)**2)
    dome = np.sqrt(np.maximum(0., 1.-((r/.4)**2)))
    height = .55*dome + .17*rim - .2*groove
    dy, dx = np.gradient(height*width/3)
    ones = np.ones_like(x)
    normal = np.stack((-dx, -dy, ones), axis=2)
    normal /= np.linalg.norm(normal, axis=-1, keepdims=True)
    directions = .5 + .5*normal
    light = np.clip(normal @ np.array([-.52, .48, .7], np.float32), 0, 1)
    source = np.stack((.07+.8*x, .06+.6*y, .36-.25*x, ones), axis=2)
    data = dict(AO=1-.86*groove, CURVATURE=.5+.5*rim-.5*groove, CAVITY=groove,
                COVERAGE=np.float32(r < .4), POSITION=np.stack((x, y, height), axis=2),
                NORMAL=directions, WORLD_NORMAL=directions, BENT_NORMAL=directions,
                THICKNESS=dome, HEIGHT=height, DISPLACEMENT=height,
                MATERIAL_ID=np.float32(r < .35), OBJECT_ID=np.float32(r < .4),
                ATTRIBUTE=x, SCULPT_MASK=rim, SCULPT_RELIEF=height, SCULPT_COLOR=source, LIGHT=light)
    maps = {}
    for role in roles:
        if role not in data:
            raise ValueError(f"Unknown mesh input role {role}")
        values = data[role]
        result = np.ones((width, width, 4), np.float32)
        result[..., :3] = values[..., :3] if values.ndim == 3 else values[..., None]
        maps[role] = result
    return maps, source


def probes(tree):
    """Exercise all controls together so invalid combinations surface before the artist writes a file."""
    from . import material_designer as md
    params = md.parameters(tree)
    yield 'Current settings', {}
    if params:
        yield 'Default', {p.uid: p.default for p in params}
        yield 'Minimum', {p.uid: p.minimum for p in params}
        yield 'Maximum', {p.uid: p.maximum for p in params}
        rng = np.random.default_rng(1287)
        for sample in range(3):
            yield 'Random ' + str(sample+1), {
                p.uid: (float(rng.uniform(p.minimum, p.maximum)) if p.kind == 'FLOAT' else
                        int(rng.integers(math.ceil(p.minimum), math.floor(p.maximum)+1))) for p in params}
    for preset in tree.presets:
        values = json.loads(preset.values_json)
        if not isinstance(values, dict):
            raise ValueError(f"{preset.name}: expected parameter overrides")
        yield preset.name, values


def check_controls(tree):
    checked = []
    for label, overrides in probes(tree):
        try:
            evaluate(tree, 64, overrides=overrides)
        except (ValueError, KeyError, TypeError, ArithmeticError) as error:
            raise ValueError(f"{label} · {error}") from error
        checked.append(label)
    return checked


def flat_map(values):
    signal = np.asarray(values, np.float32)
    if signal.ndim == 2:
        signal = signal[:, :, None]
    if signal.shape[-1] == 1:
        return np.repeat(signal, 3, axis=2)
    return signal[..., :3]


def render(result):
    """Shade the actual tile with a low key and a soft specular response."""
    if len(result) == 1:
        field = next(iter(result.values()))
        if isinstance(field, dict):
            result = field
    image = result.get('color', next(iter(result.values())))
    rgb = np.maximum(0., flat_map(image))
    if 'normal' in result:
        nx, ny, nz = np.moveaxis(flat_map(result['normal'])*2-1, 2, 0)
    elif 'height' in result:
        height = flat_map(result['height'])[..., 0]
        nx, ny = [(np.roll(height, 1, axis)-np.roll(height, -1, axis))*4. for axis in (1, 0)]
        nz = np.ones_like(nx)
    else:
        return np.sqrt(np.clip(rgb, 0, 1))
    norm = np.maximum(.001, np.sqrt(nx*nx+ny*ny+nz*nz))
    light = np.clip((-.58*nx+.5*ny+.64*nz)/norm, 0, 1)[..., None]
    spec = np.clip((-.31*nx+.31*ny+.9*nz)/norm, 0, 1)[..., None]
    rough = flat_map(result['roughness']) if 'roughness' in result else .7
    metal = flat_map(result['metallic']) if 'metallic' in result else .0
    shaded = rgb*(.3+.78*light) + (.12+.43*metal)*spec**(5+32*(1.-np.clip(rough, 0, 1)))
    if 'ao' in result:
        shaded *= flat_map(result['ao'])
    return np.sqrt(np.clip(shaded, 0, 1))


def evaluate(tree, width, *, overrides=None):
    from . import material_designer as md
    maps, source = fixture(min(256, width), md.required_maps(tree))
    result = md.evaluate(tree, width=width, height=width, overrides=overrides,
                         seed=tree.seed, size=tree.size, wrap=tree.wrap, source=source, maps=maps)
    if result.keys() != md.outputs(tree).keys():
        raise ValueError("Graph evaluation returned an incomplete output set")
    for role, value in result.items():
        fields = value.values() if isinstance(value, dict) else (value,)
        for field in fields:
            if field.shape[:2] != (width, width) or not np.isfinite(field).all():
                raise ValueError(f"Fix the dimensions or non-finite pixels in {role}")
    return result


def preview(tree):
    from . import material_designer as md
    rgb = render(evaluate(tree, 1024))
    roles = md.required_maps(tree)
    example = None
    if roles:
        # A separate reference image explains what geometry was substituted.
        maps, _ = fixture(1024, ['LIGHT'])
        example = np.sqrt(maps['LIGHT'][..., :3])
        example[:, 512:] = rgb[:, 512:]
    return views.catalog_views(tree, rgb, 'Reference geometry' if roles else 'Evaluated tile',
                               seed=tree.seed, width=tree.size, transform='Studio approximation', example=example)
