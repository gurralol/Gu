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


def locate(context, tx):
    """Freeze transforms and projected triangles, including adjacent islands and occluders."""
    import numpy as np
    from . import material_surface_mesh as surf
    points = [s[:2] for s in tx['samples']]
    region = context.region
    if context.area.type == 'IMAGE_EDITOR':
        tx['space'] = "UV"
        view = region.view2d
        tx['uv'] = [list(view.region_to_view(*p)) for p in points]
        tx['origin'] = list(view.region_to_view(0, 0))
        tx['scale'] = [v-o for v, o in zip(view.region_to_view(100, 100), tx['origin'])]
        return
    tx['space'] = "SURFACE"
    obj = context.object
    matrix = context.space_data.region_3d.perspective_matrix
    size = np.array([region.width, region.height])
    tx.update(transform=[list(row) for row in obj.matrix_world], matrix=[list(row) for row in matrix],
              viewport=size.tolist())
    with surf.geometry(obj, context.evaluated_depsgraph_get()) as mesh:
        surface = surf.Surface(obj, mesh, sets=True)
        tx['hits'] = []
        for point in points:
            try:
                anchor = surface.pick(context, region, point)
                anchor['slot'] = mesh.polygons[anchor['face']].material_index
                tx['hits'].append(anchor)
            except ValueError:
                tx['hits'].append(None)
        xyz = np.asarray(surface.coords)
        clip = np.column_stack((xyz, np.ones(len(xyz)))) @ np.asarray(matrix).T
        visible = clip[:, 3] > 1e-8
        screen = (clip[:, :2]/np.maximum(clip[:, 3:], 1e-8)+1)*size*.5
        margin = tx['diameter']*(1 + tx['jitter'] + tx['dynamics']['scatter_across']
                                 + tx['dynamics']['scatter_along'])
        lo, hi = np.min(points, axis=0)-margin, np.max(points, axis=0)+margin
        tx['triangles'] = []
        for tri in surface.triangles:
            ids = list(tri.vertices)
            p = screen[ids]
            if not visible[ids].all() or (p.max(0) < lo).any() or (p.min(0) > hi).any():
                continue
            poly = mesh.polygons[tri.polygon_index]
            mat = obj.material_slots[tri.material_index].material
            selected = not obj.data.use_paint_mask or obj.data.polygons[tri.polygon_index].select
            a, b, c = p
            facing = (b[0]-a[0])*(c[1]-a[1])-(c[0]-a[0])*(b[1]-a[1])
            eligible = selected and (facing > 0 or not tx["projection"]["use_backface_culling"])
            tx['triangles'].append(dict(face=poly.index, slot=tri.material_index,
                                        target=mat.paint_stack.uid if eligible else "",
                                        uv=surf.uv_points(mesh, tri).tolist(),
                                        clip=clip[ids].tolist()))
    if not tx['triangles']:
        raise ValueError("Stroke missed the model")


def weights(point, tri):
    a, b, c = tri
    u, v, p = b-a, c-a, point-a
    det = u[0]*v[1]-v[0]*u[1]
    if abs(det) < 1e-12:
        return None
    x = (p[..., 0]*v[1]-p[..., 1]*v[0])/det
    y = (u[0]*p[..., 1]-u[1]*p[..., 0])/det
    import numpy as np
    return np.stack((1-x-y, x, y), axis=-1)


def project(tx, size, number):
    """Deliver visible texels in captured brush pixels. Keep texel work in 64-row bands."""
    import numpy as np
    viewport = np.array(tx['viewport'])*.5
    origin = np.array([(number-1001) % 10, (number-1001)//10])
    screen = []
    for tri in tx['triangles']:
        c = np.array(tri['clip'])
        coords = c[:, :3]/c[:, 3:]
        screen.append(((coords[:, :2]+1)*viewport, coords[:, 2]))
    for index, tri in enumerate(tx['triangles']):
        if tri["target"] != tx["target"]["set"]:
            continue
        uv = (np.array(tri["uv"])-origin)*size-.5
        x0, y0 = np.clip(np.ceil(uv.min(0)), 0, size).astype(int)
        x1, y1 = np.clip(np.floor(uv.max(0))+1, 0, size).astype(int)
        if x1 <= x0:
            continue
        proj = np.array(tri["clip"])
        for row in range(y0, y1, 64):
            y, x = np.mgrid[row:min(row+64, y1), x0:x1]
            w = weights(np.stack((x, y), axis=-1), uv)
            if w is None:
                break
            ok = w.min(-1) >= -1e-8
            if not ok.any():
                continue
            q = w[ok] @ proj
            pos = (q[:, :2]/q[:, 3:]+1)*viewport
            z = q[:, 2]/q[:, 3]
            keep = np.abs(z) <= 1
            if tx["projection"]["use_occlude"]:
                low, high = pos.min(0), pos.max(0)
                for other, (t, depths) in enumerate(screen):
                    if other == index or (t.max(0) < low).any() or (t.min(0) > high).any():
                        continue
                    bary = weights(pos, t)
                    if bary is not None:
                        keep &= (bary.min(-1) < -1e-8) | (bary @ depths >= z-1e-7)
            if keep.any():
                yield y[ok][keep], x[ok][keep], pos[keep]
