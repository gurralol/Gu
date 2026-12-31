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
            'Pigment' if layer.edit_color or layer.paint_rgb else 'Coverage')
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
    tx['max_diameter'] = tx['diameter']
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
        tx['islands'] = []
        rv = context.space_data.region_3d
        inv = rv.view_matrix.inverted()
        normal_matrix = obj.matrix_world.to_3x3().inverted_safe().transposed()
        from mathutils import Vector
        front = inv.to_3x3() @ Vector((0, 0, 1))
        for tri in surface.triangles:
            ids = list(tri.vertices)
            p = screen[ids]
            mat = obj.material_slots[tri.material_index].material
            if tx["projection"]["seam_bleed"] and mat.paint_stack.uid == tx["target"]["set"]:
                tx['islands'].append(surf.uv_points(mesh, tri).tolist())
            if not visible[ids].all() or (p.max(0) < lo).any() or (p.min(0) > hi).any():
                continue
            poly = mesh.polygons[tri.polygon_index]
            view = (inv.translation-surface.coords[ids[0]]).normalized() if rv.is_perspective else front
            cosine = abs((normal_matrix @ tri.normal).normalized().dot(view))
            falloff = 1.
            if tx['projection']['use_normal_falloff']:
                max_angle = math.radians(tx['projection']['normal_angle'])
                angle = math.acos(min(1., cosine))
                falloff = max(0., min(1., (max_angle-angle)/max(.001, max_angle*.5)))
            selected = not obj.data.use_paint_mask or obj.data.polygons[tri.polygon_index].select
            a, b, c = p
            facing = (b[0]-a[0])*(c[1]-a[1])-(c[0]-a[0])*(b[1]-a[1])
            eligible = selected and (facing > 0 or not tx["projection"]["use_backface_culling"])
            tx['triangles'].append(dict(face=poly.index, slot=tri.material_index,
                                        target=mat.paint_stack.uid if eligible else "",
                                        uv=surf.uv_points(mesh, tri).tolist(),
                                        falloff=falloff, clip=clip[ids].tolist()))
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
                yield y[ok][keep], x[ok][keep], pos[keep], tri.get("falloff", 1.)


def dabs(tx):
    import random
    import numpy as np
    rng = random.Random(tx["seed"])
    events = np.array(tx['samples'])
    dynamic = tx["dynamics"]
    if not 0 < tx['diameter'] <= 10000:
        raise ValueError("Invalid diameter")
    step = max(.5, tx['diameter']*tx['spacing']*.01)
    remaining = 0.
    count = 0
    prev = events[0]
    for event in events:
        delta = event-prev
        length = math.hypot(*delta[:2])
        while remaining <= length:
            count += 1
            if count > 32768:
                raise ValueError("Split this stroke into shorter parts")
            x, y, pressure, tx1, ty1, angle, seconds = prev + delta*(remaining/max(length, 1.e-10))
            remaining += step
            size = tx['diameter']*.5*(pressure if tx['pressure_size'] else 1.)
            strength = tx["strength"]*(pressure if tx["pressure_strength"] else 1.)
            if size <= 0 or strength <= 0:
                continue
            flow = dynamic["flow"]*(pressure if dynamic["use_flow_pressure"] else 1.)
            opacity = dynamic["opacity"]*(pressure if dynamic["use_opacity_pressure"] else 1.)
            rotation = angle+tx["angle"]
            if abs(tx1)+abs(ty1) > 1e-5:
                rotation += math.atan2(ty1, tx1)
            for _ in range(min(32, 1+dynamic["extra_stamps"])):
                r = max(.1, size*(1-rng.random()*dynamic["size_jitter"]))
                a = strength*flow*opacity*(1-rng.random()*dynamic["flow_jitter"])
                along = rng.uniform(-1, 1)*r*(dynamic['scatter_along']+tx['jitter'])
                across = rng.uniform(-1, 1)*r*(dynamic['scatter_across']+tx['jitter'])
                factor = math.atan2(delta[1], delta[0])
                u = x+math.cos(factor)*along-math.sin(factor)*across
                v = y+math.sin(factor)*along+math.cos(factor)*across
                yield (u, v), r, min(a, 1.), rotation
        prev = event
        remaining -= length


def dab_weight(offset, radius, alpha, angle, flatten):
    import numpy as np
    u, v = offset.T/radius
    c, s = math.cos(angle), math.sin(angle)
    distance = np.hypot(u*c+v*s, (v*c-u*s)/max(.05, 1.-flatten))
    return np.clip((1.-distance)*min(12, max(1, radius)), 0, 1)*alpha


def pad(tx, ink, number):
    """Extend touched edge pixels into UV gutters only. Never grow into another island."""
    import numpy as np
    radius = min(32, tx["projection"]["seam_bleed"])
    size = len(ink)
    columns, rows = (np.flatnonzero(ink.any(axis=axis)) for axis in (0, 1))
    x0, x1 = max(0, columns[0]-radius), min(size, columns[-1]+1+radius)
    y0, y1 = max(0, rows[0]-radius), min(size, rows[-1]+1+radius)
    roi = ink[y0:y1, x0:x1]
    occupied = np.zeros(roi.shape, bool)
    origin = np.array([(number-1001) % 10, (number-1001)//10])
    for tri in tx["islands"]:
        coords = (np.asarray(tri)-origin)*size-.5-[x0, y0]
        lo = np.maximum(0, np.ceil(coords.min(0))).astype(int)
        hi = np.minimum(roi.shape[::-1], np.floor(coords.max(0))+1).astype(int)
        if np.any(hi <= lo):
            continue
        for start in range(lo[1], hi[1], 64):
            ys = slice(start, min(start+64, hi[1]))
            xs = slice(lo[0], hi[0])
            y, x = np.mgrid[ys, xs]
            w = weights(np.stack((x, y), -1), coords)
            if w is not None:
                occupied[ys, xs] |= w.min(-1) >= -1.e-8
    for _ in range(radius):
        previous = np.pad(roi, 1)
        for dy in range(3):
            for dx in range(3):
                np.maximum(roi, previous[dy:dy+len(roi), dx:dx+roi.shape[1]], out=roi, where=~occupied)


def apply(tx, data, number, *, floating=False):
    """The live and replay passes use identical texel-center sampling and quantization."""
    import numpy as np
    size = len(data)
    ink = np.zeros((size, size), np.float32)
    stamps = list(dabs(tx))
    flat = tx["dynamics"]["tip_flattening"]
    if tx["space"] == 'UV':
        scale = np.array(tx['scale'])*.01*size
        origin = (np.array(tx['origin'])-[(number-1001) % 10, (number-1001)//10])*size-.5
        if not np.all(np.abs(scale) > 1e-9):
            raise ValueError("Frame the active image")
        for point, radius, alpha, angle in stamps:
            center = origin+scale*point
            half = abs(scale)*radius
            x0, y0 = np.clip(np.ceil(center-half), 0, size).astype(int)
            x1, y1 = np.clip(np.floor(center+half)+1, 0, size).astype(int)
            if x1 <= x0 or y1 <= y0:
                continue
            for start in range(y0, y1, 128):
                end = min(start+128, y1)
                y, x = np.mgrid[start:end, x0:x1]
                pos = (np.stack((x, y), -1).reshape(-1, 2)-center)/scale
                area = ink[start:end, x0:x1]
                area += (1-area)*dab_weight(pos, radius, alpha, angle, flat).reshape(area.shape)
    else:
        for y, x, pos, falloff in project(tx, size, number):
            low, high = pos.min(0), pos.max(0)
            amount = np.zeros(len(x), np.float32)
            for point, radius, alpha, angle in stamps:
                if (low-radius > point).any() or (high+radius < point).any():
                    continue
                mask = ((pos[:, 0] >= point[0]-radius) & (pos[:, 0] <= point[0]+radius) &
                        (pos[:, 1] >= point[1]-radius) & (pos[:, 1] <= point[1]+radius))
                amount[mask] += (1-amount[mask])*dab_weight(pos[mask]-point, radius, alpha, angle, flat)
            ink[y, x] = np.maximum(ink[y, x], amount*falloff)
        if tx.get("islands") and ink.any():
            pad(tx, ink, number)
    mask = ink > 0
    if not mask.any():
        return False
    color = data[mask]
    a = ink[mask, None]
    if tx['erase']:
        color[:, 3:] *= 1-a
        if floating:
            color[:, :3] *= 1-a
    else:
        source = tx["color"] if tx["target"]["role"] == "Pigment" else (1.,)*3
        old = color[:, 3:]
        result = a+(1-a)*old
        if floating:
            color[:, :3] = (1-a)*color[:, :3] + a*source
        else:
            color[:, :3] = ((1-a)*old*color[:, :3] + a*source)/np.maximum(result, 1.e-12)
        color[:, 3:] = result
    data[mask] = color if floating else np.rint(np.clip(color, 0, 1)*255)*np.float32(1/255)
    return True
