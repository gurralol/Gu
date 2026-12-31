# SPDX-License-Identifier: GPL-2.0-or-later
"""Preview a UV transfer on the destination. The source stays independently editable."""
import bpy
import numpy as np
from bpy.props import EnumProperty, FloatProperty
from . import material_history as h, material_resolution as res, paint_maps, paint_stack as ps
from .material_surface_mesh import Surface, uv_points
from .material_transforms import sample


def matching(old, new):
    return (len(old.vertices) == len(new.vertices) and len(old.polygons) == len(new.polygons)
            and all(a.vertices[:] == b.vertices[:] for a, b in zip(old.polygons, new.polygons)))


def mapping(source, dest, mode, limit, number):
    """Classify missing, contested and flipped samples before processing any channel."""
    size = source.active_material.paint_stack.resolution
    old, new = source.data, dest.data
    selected = {i for i, slot in enumerate(source.material_slots) if slot.material == source.active_material}
    slots = {dest.active_material_index}
    uv = np.zeros((size, size, 2), np.float32)
    state = np.zeros((size, size), np.uint8)
    if mode == 'TOPOLOGY':
        if not matching(old, new):
            raise ValueError("Vertex or face order changed. Choose Closest Surface")
        points = old.uv_layers.active.uv
    else:
        surface = Surface(source, old)
        transform = dest.matrix_world
        if not transform.to_3x3().determinant():
            raise ValueError("Restore a nonzero object scale")
        normal_matrix = transform.to_3x3().inverted().transposed()
        vertices = np.array([transform @ v.co for v in new.vertices])
    for y, x, tri, weights in paint_maps.fragments(new, slots, size, number):
        previous = state[y, x]
        old_uv = uv[y, x]
        if mode == 'TOPOLOGY':
            if old.polygons[tri.polygon_index].material_index not in selected:
                state[y, x] = 2
                continue
            uv[y, x] = weights @ np.array([points[i].vector[:] for i in tri.loops])
            state[y, x] = 1
        else:
            normal = (normal_matrix @ tri.normal).normalized()
            for row, col, pt in zip(y, x, weights @ vertices[list(tri.vertices)]):
                hit = surface.bvh.find_nearest(pt, limit)
                if hit[0] is None:
                    state[row, col] = 2
                    continue
                if hit[1].dot(normal) <= 0:
                    state[row, col] = 4
                    continue
                nearest = surface.anchor(hit)
                uv[row, col] = nearest['uv']
                state[row, col] = 1
                for other in surface.bvh.find_nearest_range(pt, hit[3]+max(1e-6, limit*.0001)):
                    if other[2] == hit[2] or other[1].dot(normal) <= 0:
                        continue
                    candidate = surface.anchor(other)
                    if np.linalg.norm(np.subtract(nearest['uv'], candidate['uv']))*size > 1:
                        state[row, col] = 3
                        break
        # Two triangles sharing an edge can describe precisely the same location.
        conflict = ((previous == 3) | ((previous != 0) & ((previous != state[y, x]) |
                    (np.linalg.norm(old_uv-uv[y, x], axis=1)*size > 1.e-3))))
        state[y[conflict], x[conflict]] = 3
    coords = np.floor(uv).astype(np.int32)
    ids = 1001+coords[..., 0]+10*coords[..., 1]
    valid = (coords[..., 0] >= 0) & (coords[..., 0] < 10) & np.isin(ids, list(
        ps.tile_numbers(source.active_material.paint_stack)))
    state[(state == 1) & ~valid] = 2
    if not state.any():
        raise ValueError(f"No target UVs on tile {number}. Check the material slot and UV map")
    return state, ids, uv-coords


def transfer_image(stack, maps, image):
    out = ps.new_canvas(stack, image.name, floating=image.is_float)
    out.colorspace_settings.name = image.colorspace_settings.name
    out.alpha_mode = image.alpha_mode
    for number, (state, ids, uv) in maps.items():
        rgba = np.zeros((*state.shape, 4), np.float32)
        for n in np.unique(ids[state == 1]):
            data = h.pixels(image, int(n))
            for row in range(0, len(state), 64):
                part = slice(row, row+64)
                valid = (ids[part] == n) & (state[part] == 1)
                if valid.any():
                    rgba[part][valid] = sample(data, uv[part][valid], wrap=False)
        ps.tile_buffer(out, number).pixels.foreach_set(rgba.ravel())
    out.update()
    out.pack()
    return out


def destination(context):
    other = [o for o in context.selected_objects if o.type == 'MESH' and o != context.object]
    if context.mode != 'OBJECT' or len(other) != 1:
        raise ValueError("In Object Mode select the destination, then Shift-select the painted source")
    dest = other[0]
    if not dest.is_editable or not dest.data.uv_layers.active:
        raise ValueError("Select an editable destination mesh with an active UV map")
    if not dest.material_slots:
        raise ValueError("Add a destination material slot")
    if not dest.active_material or dest.active_material.get("gu_transfer"):
        raise ValueError("Choose an occupied destination slot without a pending transfer")
    return dest


def transfer(context, mode, limit):
    orig = res.preflight(context)
    source = context.object
    dest = destination(context)
    material = source.active_material
    previous = dest.active_material
    link = dest.material_slots[dest.active_material_index].link
    numbers = tuple(ps.tile_numbers(orig))
    maps = {n: mapping(source, dest, mode, limit, n) for n in numbers}
    tally = np.sum([np.bincount(state.ravel(), minlength=5) for state, _, _ in maps.values()], axis=0)
    context.view_layer.objects.active = dest
    try:
        with res.stage(context, dest, material) as stack:
            if previous == material:
                from .material_stack_v2 import remap_copy
                remap_copy(stack.id_data)
            # Never reinterpret old surface handles as vertex IDs on a new mesh.
            for layer in stack.layers:
                if mode != 'TOPOLOGY' and layer.get("gu_surface_tool"):
                    del layer['gu_surface_tool']
                    if 'gu_surface_data' in layer:
                        del layer['gu_surface_data']
            res.replace(stack, lambda image: transfer_image(stack, maps, image))
            guide = ps.new_canvas(stack, "Transfer · Miss / Ambiguous / Backface")
            colors = np.array([(0, 0, 0, 0), (.17, .45, .32, 1), (.95, .15, .12, 1),
                               (1, .7, .08, 1), (.22, .45, 1., 1)], np.float32)
            for n, (state, _, _) in maps.items():
                ps.tile_buffer(guide, n).pixels.foreach_set(colors[state].ravel())
            guide.update()
            guide.pack()
            guide["_gu_paint_lock"] = 1
            stack.id_data["gu_transfer"] = dict(guide=guide, previous=previous, link=link,
                                                source=material, counts=tally.tolist())
            res.regenerate(context, stack, None)
        return stack
    except Exception:
        context.view_layer.objects.active = source
        raise


class MATERIAL_OT_transfer(bpy.types.Operator):
    """Select the destination mesh first, then the painted mesh. Preview on the destination active slot"""
    bl_idname = "material.paint_transfer"
    bl_label = "Transfer Paint"
    bl_options = {'UNDO'}

    mode: EnumProperty(name="Match", items=[('TOPOLOGY', "Same Topology", "Match face and vertex order"),
                                           ('NEAREST', "Closest Surface", "Match the nearest world-space point")])
    limit: FloatProperty(name="Max Distance", min=1.e-6, default=.05, subtype='DISTANCE')

    def invoke(self, context, event):
        try:
            dest = destination(context)
        except ValueError as ex:
            self.report({'WARNING'}, str(ex))
            return {'CANCELLED'}
        self.mode = 'TOPOLOGY' if matching(context.object.data, dest.data) else 'NEAREST'
        return context.window_manager.invoke_props_dialog(self, width=380, confirm_text="Preview Transfer")

    def draw(self, context):
        dest = destination(context)
        ui = self.layout
        ui.label(text=f"{context.object.name} → {dest.name} · {dest.active_material.name}", translate=False)
        ui.prop(self, "mode")
        if self.mode == 'NEAREST':
            ui.prop(self, "limit")
        ui.label(text="Strokes transfer as pixels. Source stays editable.", icon='INFO')

    def execute(self, context):
        try:
            transfer(context, self.mode, self.limit)
        except (RuntimeError, ValueError, KeyError) as error:
            self.report({'WARNING'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}


class MATERIAL_OT_transfer_review(bpy.types.Operator):
    """Inspect missed texels in the Image Editor, accept local edits or restore the original material"""
    bl_idname = "material.transfer_review"
    bl_label = "Review Transfer"
    bl_options = {'UNDO'}
    action: EnumProperty(items=[('ACCEPT', "Accept", ""), ('REVERT', "Discard", ""), ('SHOW', "Inspect", "")])

    def invoke(self, context, event):
        if self.action == 'REVERT':
            return context.window_manager.invoke_confirm(self, event, title="Discard transfer and local repairs?")
        return self.execute(context)

    def execute(self, context):
        obj = context.object
        mat = getattr(obj, 'active_material', None)
        if not mat or not (info := mat.get("gu_transfer")) or obj != mat.paint_stack.source_object:
            return {'CANCELLED'}
        if self.action == 'SHOW':
            editor = next((a for a in context.screen.areas if a.type == 'IMAGE_EDITOR'), None)
            if not editor or not info.get("guide"):
                self.report({'WARNING'}, "Open an Image Editor beside the viewport")
                return {'CANCELLED'}
            editor.spaces.active.image = info['guide']
            return {'FINISHED'}
        if self.action == 'REVERT':
            if not info.get("previous"):
                self.report({'WARNING'}, "Restore the previous material")
                return {'CANCELLED'}
            slot = obj.material_slots[obj.active_material_index]
            slot.link = info['link']
            slot.material = info['previous']
        else:
            del mat["gu_transfer"]
            ps.select_canvas(mat)
        return {'FINISHED'}


def draw(layout, material):
    review = material.get("gu_transfer")
    if not review:
        if bpy.context.mode == 'OBJECT':
            layout.operator("material.paint_transfer", text="Transfer to Selected Mesh", icon='MOD_DATA_TRANSFER')
        return
    box = layout.box()
    box.label(text="Transfer Preview · Repair or Accept")
    for count, label in zip(review["counts"][2:], ("Missed · red", "Ambiguous · gold", "Back-facing · blue")):
        box.label(text=f"{label}   {count:,}")
    box.operator("material.transfer_review", text="Inspect Hits", icon='IMAGE_DATA').action = 'SHOW'
    row = box.row(align=True)
    row.operator("material.transfer_review", text="Discard").action = 'REVERT'
    row.operator("material.transfer_review", text="Accept", icon='CHECKMARK').action = 'ACCEPT'


classes = (MATERIAL_OT_transfer, MATERIAL_OT_transfer_review)
