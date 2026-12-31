# SPDX-License-Identifier: GPL-2.0-or-later
"""Project an editable image fill onto the material's paint UVs."""
import bpy
import numpy as np
from mathutils import Matrix, Vector

from . import paint_maps


def _address(index, length, mode):
    if mode == 'CLAMP':
        return np.clip(index, 0, length-1)
    if mode == 'MIRROR':
        index = index % (2 * length)
        return np.minimum(index, 2 * length - 1 - index)
    return index % length


def sample(data, uv, mode):
    """Bilinear interpolation with addressing applied to both neighbors at a seam."""
    height, width = data.shape[:2]
    p = uv * (width, height) - .5
    i = np.floor(p).astype(np.int64)
    fx, fy = (
        (p[..., k:k+1] - i[..., k:k+1]).astype(np.float32) for k in range(2))
    x0, x1 = (_address(i[..., 0]+dx, width, mode) for dx in (0, 1))
    y0, y1 = (_address(i[..., 1]+dy, height, mode) for dy in (0, 1))
    return ((1-fy) * ((1-fx)*data[y0, x0] + fx*data[y0, x1]) +
            fy * ((1-fx)*data[y1, x0] + fx*data[y1, x1]))


def texture(effect):
    image = effect.texture
    if not image:
        # A visible orientation check while positioning a new projection.
        return np.array([[[.08]*3, [.4]*3], [[.8]*3, [.08]*3]], np.float32)
    width, height = image.size
    if image.is_missing or not width or image.channels != 4 or image.source == 'TILED':
        raise ValueError(f"{effect.name}: select an available single image")
    data = np.empty((height, width, 4), np.float32)
    image.pixels.foreach_get(data.ravel())
    if not image.is_float and image.colorspace_settings.name == 'sRGB':
        rgb = data[..., :3]
        rgb[:] = np.where(rgb <= .04045, rgb / 12.92, ((rgb + .055) / 1.055) ** 2.4)
    return data[..., :3]


def project(inputs, effect, *, rgb=False):
    mesh, size = inputs.obj.data, inputs.size
    pixels = texture(effect)
    if not rgb:
        pixels = pixels @ np.array([[.2126], [.7152], [.0722]], np.float32)
    result = np.zeros((size, size, pixels.shape[-1]), np.float32)
    c, s = np.cos(effect.angle), np.sin(effect.angle)
    rotation = np.array(((c, -s), (s, c)), np.float32)
    tiling = np.array(effect.tiling, np.float32)
    offset = np.array(effect.offset, np.float32)
    uv_layer = mesh.uv_layers.get(effect.uv_map) if effect.uv_map else mesh.uv_layers.active

    def lookup(coords, center):
        return sample(pixels, (coords @ rotation) * tiling + center, effect.address)

    if effect.mapping == 'UV' and uv_layer and uv_layer.name == inputs.stack.uv_map:
        x = (np.arange(size, dtype=np.float32)+.5)/size
        for start in range(0, size, 128):
            y = x[start:start+128]
            uv = np.stack(np.broadcast_arrays(x[None, :], y[:, None]), axis=-1)
            result[start:start+128] = lookup(uv - offset[:2] - .5, .5)
        return result
    if effect.mapping == 'UV' and not uv_layer:
        raise ValueError(f"{effect.name}: select a UV map on {inputs.obj.name}")
    axes = np.linalg.norm(np.asarray(inputs.obj.matrix_world, np.float32)[:3, :3], axis=0)
    if effect.mapping != 'UV' and min(axes) < 1e-8:
        raise ValueError("Restore a nonzero object scale")
    slots = {i for i, slot in enumerate(inputs.obj.material_slots) if slot.material == inputs.stack.id_data}
    # Stacked UVs intentionally select the last triangle in mesh order.
    for y, x, tri, weights in paint_maps.fragments(mesh, slots, size, inputs.tile):
        if effect.mapping == 'UV':
            uv = np.array([uv_layer.uv[i].vector[:] for i in tri.loops])
            result[y, x] = lookup(weights @ uv - offset[:2] - .5, .5)
            continue
        coords = np.array([mesh.vertices[i].co[:] for i in tri.vertices])
        position = (weights @ coords * axes - offset) / effect.size
        if effect.mapping == 'OBJECT':
            result[y, x] = lookup(position[:, :2], .5)
        else:
            normals = np.array([mesh.corner_normals[i].vector[:] for i in tri.loops])
            blend = np.abs((weights @ normals) / axes)
            blend /= np.maximum(blend.max(axis=1, keepdims=True), 1e-16)
            blend **= effect.sharpness
            blend /= np.maximum(blend.sum(axis=1, keepdims=True), 1e-16)
            value = 0.
            for k, plane in enumerate(((1, 2), (0, 2), (0, 1))):
                value = value + lookup(position[:, plane], .5) * blend[:, k:k+1]
            result[y, x] = value
    return result


def active_effect(context):
    mat = getattr(context.object, "active_material", None)
    if not mat or not mat.is_editable or not mat.paint_stack.active:
        return None
    layer = mat.paint_stack.active
    if layer.locked:
        return None
    return next((e for e in reversed(list(layer.effects)) if e.kind == 'FILL' and e.enabled and e.gizmo
                 and e.mapping in {'OBJECT', 'TRIPLANAR'}), None)


class MATERIAL_GGT_projection(bpy.types.GizmoGroup):
    bl_idname = "MATERIAL_GGT_projection"
    bl_label = "Fill Projection"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'WINDOW'
    bl_options = {'3D', 'PERSISTENT', 'SHOW_MODAL_ALL'}

    @classmethod
    def poll(cls, context):
        return active_effect(context) is not None

    def setup(self, context):
        self.arrows = []
        for color in ((.9, .18, .2), (.35, .9, .2), (.15, .55, 1.)):
            arrow = self.gizmos.new("GIZMO_GT_arrow_3d")
            arrow.color = color
            arrow.alpha, arrow.alpha_highlight = .8, 1.
            arrow.scale_basis = .85
            self.arrows.append(arrow)
        self.dial = self.gizmos.new("GIZMO_GT_dial_3d")
        self.dial.color = (1., .75, .2)
        self.dial.alpha, self.dial.scale_basis = .9, .62
        self.refresh(context)

    def refresh(self, context):
        e = active_effect(context)
        if e:
            for i, arrow in enumerate(self.arrows):
                def read(axis=i):
                    current = active_effect(bpy.context)
                    return current.offset[axis] if current else 0.

                def write(value, axis=i):
                    current = active_effect(bpy.context)
                    if current:
                        current.offset[axis] = value

                arrow.target_set_handler("offset", get=read, set=write)
            self.dial.target_set_prop("offset", e, "angle")
            self.bound = e.uid

    def draw_prepare(self, context):
        e = active_effect(context)
        if not e:
            return
        if getattr(self, "bound", None) != e.uid:
            self.refresh(context)
        world = context.object.matrix_world
        axes = world.to_3x3().normalized()
        center = world.translation + axes @ Vector(e.offset)
        for i, arrow in enumerate(self.arrows):
            axis = axes.col[i]
            arrow.matrix_basis = Matrix.Translation(center - axis*e.offset[i]) @ axis.to_track_quat('Z', 'Y').to_matrix().to_4x4()
        self.dial.matrix_basis = Matrix.Translation(center) @ axes.to_4x4()


def draw(box, context, effect):
    box.prop(effect, "mapping", text="Space")
    if effect.mapping == 'NONE':
        return
    box.template_ID(effect, "texture", open="image.open")
    if not effect.texture:
        box.label(text="Choose an image", icon='INFO')
    if effect.mapping == 'UV':
        box.prop_search(effect, "uv_map", context.object.data, "uv_layers")
    else:
        box.prop(effect, "size", text="Physical Size")
        box.prop(effect, "gizmo", text="Show Gizmo", icon='GIZMO')
        if effect.mapping == 'TRIPLANAR':
            box.prop(effect, "sharpness")
    box.prop(effect, "address", text="Edges")
    box.label(text="Tiling")
    row = box.row(align=True)
    for i, axis in enumerate("UV"):
        row.prop(effect, "tiling", index=i, text=axis)
    box.prop(effect, "angle")
    box.label(text="Offset")
    row = box.row(align=True) if effect.mapping == 'UV' else box.column(align=True)
    for i, axis in enumerate("UV" if effect.mapping == 'UV' else "XYZ"):
        row.prop(effect, "offset", index=i, text=axis)
