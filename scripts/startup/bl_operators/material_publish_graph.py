# SPDX-License-Identifier: GPL-2.0-or-later
"""Portable Material Designer inputs, inspection and swatches for the local pack format."""
import json
import re

import numpy as np

from . import material_shelf_preview as views

FEATURE = 'material-designer-v1'
TREE = 'MaterialDesignerTree'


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
    for i, p in enumerate(md.parameters(tree) if hasattr(md, 'parameters') else ()):
        key = re.sub('[^a-z0-9]+', '_', p.name.lower()).strip('_')[:64]
        if not key or key in fields:
            key = 'control_' + str(i+1)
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
                inputs=inputs(tree), outputs=list(roles), dimensions_m=[float(getattr(tree, 'size', 1.))]*2,
                tiling='XY' if getattr(tree, 'wrap', True) else 'NONE')


def configure(tree, controls, presets, seed, size):
    from . import material_designer as md
    if controls:
        md.set_overrides(tree, controls)
    if size is not None:
        tree.size = size
    if seed is not None:
        tree.seed = seed
    for name, values in (presets or {}).items():
        if not name.strip() or tree.presets.get(name):
            raise ValueError("Use unique preset names")
        preset = tree.presets.add()
        preset.name = name
        preset.values_json = json.dumps(values, allow_nan=False)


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
    y, x = np.indices((width, width), dtype=np.float32)/width
    source = np.stack((.07+.8*x, .06+.6*y, .36-.25*x, np.ones_like(x)), axis=2)
    result = md.evaluate(tree, width=width, height=width, overrides=overrides,
                         seed=getattr(tree, 'seed', 0), size=getattr(tree, 'size', 1.),
                         wrap=getattr(tree, 'wrap', True), source=source)
    if result.keys() != md.outputs(tree).keys():
        raise ValueError("Graph evaluation returned an incomplete output set")
    for role, value in result.items():
        fields = value.values() if isinstance(value, dict) else (value,)
        for field in fields:
            if field.shape[:2] != (width, width) or not np.isfinite(field).all():
                raise ValueError(f"Fix the dimensions or non-finite pixels in {role}")
    return result


def preview(tree):
    rgb = render(evaluate(tree, 1024))
    return views.catalog_views(tree, rgb, 'Evaluated tile', seed=getattr(tree, 'seed', 0), width=getattr(tree, 'size', 1.),
                               transform='Studio approximation')
