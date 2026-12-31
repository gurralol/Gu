# SPDX-License-Identifier: GPL-2.0-or-later
"""Versioned, self-contained Draw transactions. No references to the current brush on replay."""
import json
import math
from uuid import uuid4

VERSION = 1
BLOCK = 65536
MAX_BYTES = 16 << 20


def describe(context, stack, layer, *, seed, erase=False):
    import bpy
    paint = context.tool_settings.image_paint
    brush = paint.brush
    if not brush:
        raise ValueError("Select a paint brush")
    un = paint.unified_paint_settings
    props = brush.texture_paint_settings
    tips = []
    for texture, slot in ((brush.texture, brush.texture_slot), (brush.mask_texture, brush.mask_texture_slot)):
        image = getattr(texture, "image", None)
        if texture:
            tips.append(dict(name=texture.name_full, type=texture.type, mapping=slot.map_mode, rotation=slot.angle,
                             image=image.name_full if image else "", file=image.filepath if image else ""))
    role = ('Effect' if layer.edit_effect else 'Mask' if layer.edit_mask else
            'Pigment' if layer.edit_color else 'Coverage')
    return dict(v=VERSION, id=uuid4().hex, seed=int(seed), erase=bool(erase or brush.blend == 'ERASE_ALPHA'),
                tool=brush.image_brush_type, brush=brush.name_full, build=list(bpy.app.version),
                blend=brush.blend, tips=tips, color=list((un if brush.use_unified_color else brush).color),
                diameter=(un if brush.use_unified_size else brush).size,
                strength=(un if brush.use_unified_strength else brush).strength,
                pressure_size=brush.use_pressure_size, pressure_strength=brush.use_pressure_strength,
                spacing=brush.spacing, angle=brush.texture_slot.angle, jitter=brush.jitter,
                dynamics={k: getattr(props, k) for k in (
                    "flow", "opacity", "use_flow_pressure", "use_opacity_pressure", "size_jitter",
                    "flow_jitter", "tip_flattening", "scatter_across", "scatter_along", "extra_stamps")},
                mirror=[getattr(context.object, "use_mesh_mirror_"+x, False) for x in "xyz"],
                projection={k: getattr(paint, k) for k in (
                    'seam_bleed', 'use_normal_falloff', 'normal_angle', 'use_occlude', 'use_backface_culling',
                    'use_stencil_layer')}, target=dict(set=stack.uid, layer=layer.uid, role=role,
                                                      effect=layer.edit_effect, resolution=stack.resolution),
                channels={k: [getattr(layer, 'lock_'+k), getattr(layer, k+'_settings').strength,
                              list(layer.color) if k == 'color' else getattr(layer, k)]
                          for k in ('color', 'height', 'roughness', 'metallic')}, samples=[])


def sample(point, pressure=1., tilt=(0., 0.), angle=0., seconds=0.):
    values = [float(v) for v in (*point, pressure, *tilt, angle, seconds)]
    if len(values) != 7 or not all(math.isfinite(x) for x in values):
        raise ValueError("Invalid brush sample")
    values[2] = max(0., min(values[2], 1.))
    return values


def encode(transaction):
    if not transaction['samples']:
        raise ValueError("Empty stroke")
    data = json.dumps(transaction, separators=(',', ':'), allow_nan=False)
    if len(data) > MAX_BYTES:
        raise ValueError("Stroke too long. Use shorter strokes")
    # Keep chunks private until the complete record can be attached in a single assignment.
    return dict(version=VERSION, length=len(data), enabled=True, label=transaction['brush'],
                erase=transaction['erase'], count=len(transaction['samples']),
                chunks={str(i//BLOCK): data[i:i+BLOCK] for i in range(0, len(data), BLOCK)})


def decode(record):
    try:
        if record["version"] != VERSION or not 0 < record["length"] <= MAX_BYTES:
            raise ValueError("Unsupported stroke format")
        parts = record['chunks']
        n = math.ceil(record['length']/BLOCK)
        if len(parts) != n or any(len(parts[str(i)]) > BLOCK for i in range(n)):
            raise ValueError("Missing stroke chunk")
        data = ''.join(parts[str(i)] for i in range(n))
        tx = json.loads(data)
        if len(data) != record['length'] or tx["v"] != VERSION or len(tx["samples"]) != record["count"]:
            raise ValueError("Incomplete stroke")
        return tx
    except (KeyError, TypeError, json.JSONDecodeError):
        raise ValueError("Damaged stroke. Restore the last saved copy") from None
