# SPDX-License-Identifier: GPL-2.0-or-later
"""Surface picking and texture-set aware coverage painting."""

from collections import defaultdict
from contextlib import contextmanager

import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

from . import paint_maps, paint_stack


@contextmanager
def geometry(obj, depsgraph):
    # Evaluate deformation without losing the mesh's persistent indices.
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    try:
        if len(mesh.vertices) != len(obj.data.vertices) or len(mesh.polygons) != len(obj.data.polygons):
            raise ValueError("Apply topology-changing modifiers on a copy before painting")
        if not mesh.uv_layers.active:
            raise ValueError("Select the paint UV map")
        yield mesh
    finally:
        evaluated.to_mesh_clear()


def available(obj, mesh, sets):
    allowed = {i for i, slot in enumerate(obj.material_slots)
               if slot.material and (sets or slot.material == obj.active_material)}
    return {f.index for f in mesh.polygons if f.material_index in allowed and not obj.data.polygons[f.index].hide}


def target(obj, mat):
    stack = mat.paint_stack
    if not mat.is_editable or stack.version != 2 or not stack.active or obj != stack.source_object:
        raise ValueError(f"{mat.name} needs an editable paint stack on this mesh")
    if getattr(getattr(stack, 'delivery', None), 'locked', False) or stack.active.locked:
        raise ValueError(f"Unlock {mat.name} and its active layer")
    uv = obj.data.uv_layers.active
    if not uv or uv.name != stack.uv_map:
        raise ValueError(f"Select the {stack.uv_map} UV map")
    output = mat.node_tree.get_output_node('ALL') if mat.node_tree else None
    if not output or output.get("material_preview") or stack.inspection != 'MATERIAL':
        raise ValueError("Return to the live material to paint")
    return stack


def uv_points(mesh, tri):
    uv = mesh.uv_layers.active.uv
    return np.array([uv[i].vector[:] for i in tri.loops])


def components(mesh, visible, seed, mode):
    if seed not in visible:
        raise ValueError("Pick a visible face of the current texture set")
    if mode == 'FACE':
        return {seed}
    if mode == 'MATERIAL':
        slot = mesh.polygons[seed].material_index
        return {i for i in visible if mesh.polygons[i].material_index == slot}
    if mode == 'ID':
        return visible
    edges = defaultdict(list)
    keys = {}
    uv = mesh.uv_layers.active.uv
    for i in visible:
        poly = mesh.polygons[i]
        points = [(mesh.loops[j].vertex_index,
                   tuple(round(c, 6) for c in uv[j].vector) if mode == 'ISLAND' else ())
                  for j in poly.loop_indices]
        keys[i] = [tuple(sorted((points[j-1], point))) for j, point in enumerate(points)]
        for edge in keys[i]:
            edges[edge].append(i)
    seen, todo = {seed}, [seed]
    while todo:
        for edge in keys[todo.pop()]:
            for index in edges.pop(edge, ()):
                if index not in seen:
                    todo.append(index)
                    seen.add(index)
    return seen


def region_image(stack):
    layer = stack.active
    if layer.edit_effect:
        masks = (e for e in layer.effects if e.kind == 'PAINT')
        for index, effect in enumerate(masks):
            if effect.uid == layer.edit_effect and effect.frozen:
                return effect, 'frozen', f'stroke_image_{index}'
        raise ValueError("Select an available painted mask")
    if layer.edit_color and not layer.edit_mask:
        raise ValueError("Choose layer coverage or its paint mask")
    if layer.edit_mask and layer.mask:
        return layer, 'mask', 'mask'
    if layer.paint_rgb and layer.paint_target != 'color':
        return layer.canvases[layer.paint_target], 'image', 'channel_' + layer.paint_target
    if layer.get('gu_input'):
        raise ValueError("Paint a mask or freeze the linked input")
    if layer.fill or not layer.coverage:
        raise ValueError("Add a paint mask or select a coverage layer")
    return layer, 'coverage', 'canvas'


def pixels(image, number):
    tile = paint_stack.tile_buffer(image, number)
    w, h = tile.size
    if tile.channels != 4 or w < 1 or h < 1:
        raise ValueError(f"Restore {image.name} tile {number}")
    data = np.empty((h, w, 4), np.float32)
    tile.pixels.foreach_get(data.ravel())
    return data


def pick_id(stack, uv, role):
    u, v = np.floor(uv).astype(int)
    tile = 1001 + u + v*10
    if not 0 <= u < 10 or tile not in paint_stack.tile_numbers(stack):
        raise ValueError("Pick a texel on an available tile")
    data = paint_maps.map_values(stack, role, tile)
    x, y = ((np.asarray(uv) - (u, v)) * stack.resolution).astype(int)
    if not data[y, x, 3]:
        raise ValueError("Pick a covered texel of the ID map")
    return data[y, x, 0]


def fill(obj, mesh, seed, uv, *, mode='FACE', action='ADD', sets=False, role='MATERIAL_ID', strength=1.):
    """Prepare every target before switching any image pointers, including multi-set fills."""
    visible = available(obj, mesh, sets)
    selection = components(mesh, visible, seed, mode)
    groups = defaultdict(set)
    for index in selection:
        mat = obj.material_slots[mesh.polygons[index].material_index].material
        groups[mat].add(index)
    chosen = None
    if mode == 'ID':
        chosen = pick_id(obj.material_slots[mesh.polygons[seed].material_index].material.paint_stack, uv, role)
    import bpy
    pending = []
    try:
        count = 0
        for mat, faces in groups.items():
            stack = target(obj, mat)
            layer = stack.active
            owner, key, node_key = region_image(stack)
            image = getattr(owner, key)
            if image.get('_gu_history'):
                raise ValueError("Use a separate mask or an unrecorded paint layer")
            node = next((node for node in mat.node_tree.nodes if node.get("paint_uid") == layer.uid
                         and node.get("paint_role") == node_key and node.image == image), None)
            if not node:
                raise ValueError(f"{mat.name} has a missing canvas link")
            slots = {i for i, slot in enumerate(obj.material_slots) if slot.material == mat}
            painted = key in {'coverage', 'image'} and layer.paint_rgb
            if painted and action != 'SUBTRACT':
                paint = bpy.context.tool_settings.image_paint
                brush = paint.brush
                if not brush:
                    raise ValueError("Select a texture paint brush")
                color = np.asarray((paint.unified_paint_settings if brush.use_unified_color else brush).color)
            result = paint_stack.new_canvas(stack, image.name + " Fill", floating=image.is_float,
                                            color=painted and not image.colorspace_settings.is_data)
            pending.append((owner, key, node, result))
            for tile in paint_stack.tile_numbers(stack):
                rgba = pixels(image, tile)
                width = stack.resolution
                active = np.zeros((width, width), bool)
                scope = np.zeros_like(active)
                for y, x, tri, _weights in paint_maps.fragments(mesh, slots, width, tile):
                    if tri.polygon_index in visible:
                        scope[y, x] = True
                    if tri.polygon_index in faces:
                        active[y, x] = True
                if chosen is not None:
                    ids = paint_maps.map_values(stack, role, tile)
                    active &= (ids[..., 0] == chosen) & (ids[..., 3] > 0)
                count += int(active.sum())
                alpha = rgba[..., 3]
                if action == 'REPLACE':
                    alpha[scope] = 0
                if action == 'SUBTRACT':
                    alpha[active] *= 1-strength
                elif painted:
                    old = alpha[active, None] * (1-strength)
                    weight = old + strength
                    rgba[active, :3] = (rgba[active, :3]*old + color*strength) / np.maximum(weight, 1.e-12)
                    alpha[active] = weight[:, 0]
                else:
                    alpha[active] += (1-alpha[active])*strength
                    rgba[active, :3] = 1
                paint_stack.tile_buffer(result, tile).pixels.foreach_set(rgba.ravel())
            result.update()
            result.pack()
        if not count:
            raise ValueError("No visible texels matched on the available tiles")
    except Exception:
        for *_, result in pending:
            bpy.data.images.remove(result)
        raise
    for owner, key, node, result in pending:
        setattr(owner, key, result)
        node.image = result
        owner.id_data.update_tag()
        if key == 'frozen':
            from . import material_anchors
            material_anchors.queue(owner.id_data, effect_uid=owner.uid)
    return count


class Surface:
    """Visible triangles of the active texture set in world coordinates."""

    def __init__(self, obj, mesh, sets=False):
        self.mesh = mesh
        self.visible = available(obj, mesh, sets)
        self.triangles = [t for t in mesh.loop_triangles if t.polygon_index in self.visible]
        if not self.triangles:
            raise ValueError("Show a face in the active material")
        self.coords = [obj.matrix_world @ v.co for v in mesh.vertices]
        self.bvh = BVHTree.FromPolygons(self.coords, [t.vertices[:] for t in self.triangles], all_triangles=True)

    def anchor(self, hit):
        point, normal, index, _ = hit
        if point is None:
            raise ValueError("Pick the visible paint surface")
        tri = self.triangles[index]
        a, b, c = (self.coords[i] for i in tri.vertices)
        edge = np.array([b-a, c-a])
        v, w = np.linalg.lstsq(edge.T, np.array(point-a), rcond=None)[0]
        weights = np.array((1-v-w, v, w))
        uv = weights @ uv_points(self.mesh, tri)
        return dict(face=tri.polygon_index, vertices=list(tri.vertices), weights=weights.tolist(),
                    uv=uv.tolist(), point=list(point), normal=list(normal))

    def pick(self, context, region, mouse):
        if context.area.type == 'IMAGE_EDITOR':
            p = Vector(region.view2d.region_to_view(*mouse)).to_3d()
            for index, tri in enumerate(self.triangles):
                a, b, c = (Vector(co).to_3d() for co in uv_points(self.mesh, tri))
                from mathutils.geometry import intersect_point_tri_2d, barycentric_transform
                if intersect_point_tri_2d(p.xy, a.xy, b.xy, c.xy):
                    xyz = [self.coords[i] for i in tri.vertices]
                    point = barycentric_transform(p, a, b, c, *xyz)
                    normal = (xyz[1]-xyz[0]).cross(xyz[2]-xyz[0]).normalized()
                    return self.anchor((point, normal, index, 0.))
            raise ValueError("Pick inside a visible UV island")
        from bpy_extras import view3d_utils
        rv = context.space_data.region_3d
        origin = view3d_utils.region_2d_to_origin_3d(region, rv, mouse)
        ray = view3d_utils.region_2d_to_vector_3d(region, rv, mouse)
        return self.anchor(self.bvh.ray_cast(origin, ray))
