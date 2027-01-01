# SPDX-License-Identifier: GPL-2.0-or-later
"""Change the resolution of painted materials, or move their paint to other UVs or another mesh.

All work happens on a copy. The original material stays in the file.
"""
from contextlib import contextmanager

import bpy
from bpy.props import EnumProperty, FloatProperty, StringProperty

SIZES = (256, 512, 1024, 2048, 4096, 8192)


def painted(mat):
    return bool(mat and mat.native_paint.version)


def check(mat):
    """Refuse materials that cannot be replaced."""
    if not painted(mat):
        raise ValueError("Start painting on this material first")
    if not mat.is_editable or mat.override_library:
        raise ValueError(f"{mat.name} is linked. Make it local first")
    if mat.native_paint.locked:
        raise ValueError(f"{mat.name} is locked. Click the padlock in the material list first")


def unused_name(name):
    names = {mat.name for mat in bpy.data.materials}
    for i in range(1000):
        candidate = f"{name[:50]} {i}" if i else name[:54]
        if candidate not in names:
            return candidate
    raise ValueError("Rename the material first")


@contextmanager
def discard_on_error():
    """Remove the unfinished copies, and only those."""
    materials = {mat.session_uid for mat in bpy.data.materials}
    images = {image.session_uid for image in bpy.data.images}
    try:
        yield
    except Exception:
        bpy.data.batch_remove([item for items, known in ((bpy.data.materials, materials), (bpy.data.images, images))
                               for item in items if item.session_uid not in known])
        raise


def snapshot(obj, slot):
    """Independent copy of the painted material in a slot."""
    mat = obj.material_slots[slot].material
    active = obj.active_material_index
    obj.active_material_index = slot
    name = unused_name(mat.name + " Copy")
    try:
        bpy.ops.paint.native_layer('EXEC_DEFAULT', False, action='SNAPSHOT', name=name)
    finally:
        obj.active_material_index = active
    copy = bpy.data.materials[name]
    copy.use_fake_user = False
    return copy


def resample(mat, copy, **settings):
    bpy.ops.paint.native_resample('EXEC_DEFAULT', False, material=copy.name, original=mat.name, **settings)


def finish(operator, context, mat):
    """Everything that depends on the size or the surface: mesh maps, placed images and the shader."""
    from .material_native import refresh_maps
    from .material_workspace import publish_live
    from .paint_images import bindings
    by_hand = refresh_maps(context, mat)
    if by_hand:
        operator.report({'WARNING'}, "Bind these mesh maps again: " + ", ".join(by_hand))
    for uid, mapping in list(bindings(mat.native_paint)):
        bpy.ops.paint.native_layer('EXEC_DEFAULT', False, action='BIND_SURFACE', uid=uid, mapping=mapping)
    publish_live(operator, mat)


def keep_original(mat, copy, suffix):
    """The copy takes over the name, so that exports keep their file names."""
    name = mat.name
    mat.use_fake_user = True
    mat.name = unused_name(f"{name} {suffix}")
    copy.name = name
    return mat.name


def resize(operator, context, size):
    obj = context.object
    mat = obj.active_material
    check(mat)
    old = mat.native_paint
    if size == old.resolution:
        raise ValueError(f"The paint already has {size} × {size} px")
    with discard_on_error():
        copy = snapshot(obj, obj.active_material_index)
        resample(mat, copy, resolution=size)
        # Every object with this material gets the new size.
        mat.user_remap(copy)
        try:
            finish(operator, context, copy)
            if old.limit_kind != 'NONE' and old.limit_image:
                from .paint_limit import limit
                image, new = old.limit_image, copy.native_paint
                limit(context, copy, old.limit_kind, image if old.limit_kind == 'IMAGE' else None)
                new.limit_start, new.limit_end = old.limit_start, old.limit_end
                new.invert_limit, new.show_limit = old.invert_limit, old.show_limit
        except Exception:
            copy.user_remap(mat)
            raise
    return keep_original(mat, copy, f"{old.resolution} px")


def same_topology(a, b):
    import numpy as np
    if (len(a.vertices), len(a.loops), len(a.polygons)) != (len(b.vertices), len(b.loops), len(b.polygons)):
        return False
    for items, name in (('loops', 'vertex_index'), ('polygons', 'loop_start')):
        first, second = (np.empty(len(getattr(mesh, items)), np.int32) for _ in range(2))
        getattr(a, items).foreach_get(name, first)
        getattr(b, items).foreach_get(name, second)
        if (first != second).any():
            return False
    return True


def report_missed(operator, guides):
    """Tell how much of the surface stayed empty, and keep an image of it for the brush limit."""
    found = [image for image in guides if image]
    worst = max((image["missed"] for image in found), default=0)
    for image in found:
        if image["missed"] < .001:
            bpy.data.images.remove(image)
        else:
            image.use_fake_user = True
    if worst >= .001:
        operator.report({'WARNING'}, f"{max(1, round(worst*100))}% of the surface found no paint and is empty. "
                        "Limit Brush To lists these areas as Missed by Transfer")
    return worst


def transfer_uv(operator, context, uv_map):
    """Move the paint of all materials of the object to another UV map of the same mesh."""
    from .material_workspace import uv_tiles
    obj = context.object
    layers = obj.data.uv_layers
    old = layers.active
    if uv_map not in layers:
        raise ValueError("Choose a UV map")
    if uv_map == old.name:
        raise ValueError("The paint already uses this UV map")
    if not obj.data.is_editable:
        raise ValueError("Make the mesh local first")
    for other in bpy.data.objects:
        if other.data == obj.data and other != obj and any(
                slot.link == 'OBJECT' and painted(slot.material) for slot in other.material_slots):
            raise ValueError(f"{other.name} shares this mesh with its own painted material. Make the mesh single user")
    old_name = old.name
    render = next(layer.name for layer in layers if layer.active_render)
    slots = {}
    for index, slot in enumerate(obj.material_slots):
        if painted(slot.material):
            check(slot.material)
            slots.setdefault(slot.material, []).append(index)
    copies, guides = {}, []
    active = obj.active_material_index
    with discard_on_error():
        try:
            for mat, indices in slots.items():
                copies[mat] = snapshot(obj, indices[0])
                for index in indices:
                    obj.material_slots[index].material = copies[mat]
            layers[uv_map].active = layers[uv_map].active_render = True
            for mat, copy in copies.items():
                name = "Missed by Transfer" if len(copies) == 1 else f"Missed by Transfer {copy.name}"
                known = set(bpy.data.images)
                resample(mat, copy, resolution=mat.native_paint.resolution, source=obj.name, source_uv=old_name,
                         target_uv=uv_map, tiles=" ".join(map(str, uv_tiles(obj, copy))), guide=name)
                guides += [image for image in bpy.data.images if image not in known and "missed" in image]
                obj.active_material_index = slots[mat][0]
                finish(operator, context, copy)
            obj.active_material_index = active
        except Exception:
            for mat, indices in slots.items():
                for index in indices:
                    obj.material_slots[index].material = mat
            obj.active_material_index = active
            layers[old_name].active = layers[render].active_render = True
            raise
    for mat, copy in copies.items():
        keep_original(mat, copy, old_name)
    return report_missed(operator, guides)


def transfer_object(operator, context, dest, distance):
    """Copy the active painted material to another mesh."""
    from .material_workspace import uv_tiles
    source = context.object
    mat = source.active_material
    if not painted(mat):
        raise ValueError("Start painting on this material first")
    if not dest or dest.type != 'MESH' or dest == source:
        raise ValueError("Choose another mesh object")
    if not dest.is_editable or not dest.data.is_editable:
        raise ValueError(f"Make {dest.name} local first")
    if not dest.data.uv_layers.active:
        raise ValueError(f"Unwrap {dest.name} first")
    if dest.name not in context.view_layer.objects or not dest.visible_get():
        raise ValueError(f"Show {dest.name} first")
    uv_map = source.data.uv_layers.active.name
    painting = source.mode == 'TEXTURE_PAINT'
    previous = dest.active_material
    added = not dest.material_slots
    guides = []
    if source.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    selected = list(context.selected_objects)
    with discard_on_error():
        try:
            copy = snapshot(source, source.active_material_index)
            if added:
                dest.data.materials.append(copy)
            else:
                dest.active_material = copy
            for obj in selected:
                obj.select_set(False)
            dest.select_set(True)
            context.view_layer.objects.active = dest
            known = set(bpy.data.images)
            resample(mat, copy, resolution=mat.native_paint.resolution, source=source.name, source_uv=uv_map,
                     target_uv=dest.data.uv_layers.active.name, tiles=" ".join(map(str, uv_tiles(dest, copy))),
                     distance=distance, guide="Missed by Transfer")
            guides = [image for image in bpy.data.images if image not in known and "missed" in image]
            finish(operator, context, copy)
        except Exception:
            if added and dest.data.materials:
                dest.data.materials.pop(index=0)
            elif not added:
                dest.active_material = previous
            dest.select_set(False)
            for obj in selected:
                obj.select_set(True)
            context.view_layer.objects.active = source
            if painting:
                bpy.ops.paint.texture_paint_toggle()
            raise
    copy.name = unused_name(f"{mat.name} {dest.name}")
    if previous and not previous.users:
        previous.use_fake_user = True
    if painting:
        bpy.ops.paint.texture_paint_toggle()
    return report_missed(operator, guides)


class PaintChange:
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        obj = context.object
        return bool(obj and obj.type == 'MESH' and obj.mode in {'OBJECT', 'TEXTURE_PAINT'} and obj.data.uv_layers.active
                    and painted(obj.active_material))

    def execute(self, context):
        from .material_workspace import sync
        window = context.window
        if window:
            window.cursor_set('WAIT')
        try:
            self.change(context)
        except (ValueError, RuntimeError, MemoryError) as error:
            self.report({'WARNING'}, str(error).removeprefix("Error: ").strip() or "Not enough memory")
            return {'CANCELLED'}
        finally:
            if window:
                window.cursor_set('DEFAULT')
        sync()
        return {'FINISHED'}


class MATERIAL_OT_paint_resolution(PaintChange, bpy.types.Operator):
    """Make all paint of this material larger or smaller. The original is kept"""
    bl_idname = "material.paint_resolution"
    bl_label = "Change Resolution"

    size: EnumProperty(name="Resolution", items=[(str(s), f"{s} × {s} px", "") for s in SIZES], default='4096')

    def invoke(self, context, event):
        current = context.object.active_material.native_paint.resolution
        self.size = str(next((s for s in SIZES if s > current), SIZES[-2]))
        return context.window_manager.invoke_props_dialog(self, width=360, confirm_text="Change Resolution")

    def draw(self, context):
        mat = context.object.active_material
        stack = mat.native_paint
        size = int(self.size)
        col = self.layout.column()
        col.label(text=f"Now {stack.resolution} × {stack.resolution} px")
        col.prop(self, "size", text="New")
        images = {e.image for e in stack.entries if e.image}
        weight = sum(len(image.tiles) * (16 if image.is_float else 4) for image in images)
        col.label(text=f"Needs about {max(1, round(weight*size*size/2**20)):,} MB of memory")
        col.label(text="Larger paint does not get sharper" if size > stack.resolution
                  else "Smaller paint loses fine detail", icon='INFO')
        col.label(text=f"The original stays in the file as {mat.name} {stack.resolution} px", translate=False)

    def change(self, context):
        kept = resize(self, context, int(self.size))
        self.report({'INFO'}, f"Paint is now {self.size} px. The original is kept as {kept}")


class MATERIAL_OT_paint_transfer(PaintChange, bpy.types.Operator):
    """Move the paint to another UV map of this mesh, or copy it to another mesh such as a retopology"""
    bl_idname = "material.paint_transfer"
    bl_label = "Transfer Paint"

    mode: EnumProperty(name="To", items=[
        ('UV', "Another UV Map", "Keep the mesh and use another UV map"),
        ('OBJECT', "Another Object", "Copy the paint to a mesh in the same place")])
    uv_map: StringProperty(name="UV Map")
    target: StringProperty(name="Object")
    distance: FloatProperty(name="Max Distance", subtype='DISTANCE', min=1e-6, default=.05,
                            description="Largest gap between the two surfaces")

    def invoke(self, context, event):
        obj = context.object
        others = [o for o in context.selected_objects if o.type == 'MESH' and o != obj]
        maps = [layer.name for layer in obj.data.uv_layers if not layer.active]
        self.mode = 'OBJECT' if others or not maps else 'UV'
        self.target = others[0].name if others else ""
        self.uv_map = maps[0] if maps else ""
        self.distance = max(max(obj.dimensions)*.05, 1e-4)
        return context.window_manager.invoke_props_dialog(self, width=380, confirm_text="Transfer Paint")

    def draw(self, context):
        obj = context.object
        col = self.layout.column()
        col.row().prop(self, "mode", expand=True)
        col.separator()
        if self.mode == 'UV':
            if len(obj.data.uv_layers) < 2:
                col.label(text="This mesh has only one UV map", icon='INFO')
                col.label(text="Add a second one under Data, unwrap it, then come back")
                return
            col.label(text=f"Paint now uses {obj.data.uv_layers.active.name}", translate=False)
            col.prop_search(self, "uv_map", obj.data, "uv_layers")
            if sum(painted(slot.material) for slot in obj.material_slots) > 1:
                col.label(text="All painted materials of this object move together")
            col.label(text="The original stays in the file", icon='INFO')
            return
        col.prop_search(self, "target", context.view_layer, "objects")
        dest = context.view_layer.objects.get(self.target)
        if not dest or dest.type != 'MESH' or dest == obj:
            col.label(text="Choose the mesh that receives the paint", icon='INFO')
            return
        if same_topology(obj.data, dest.data):
            col.label(text="Both meshes have the same faces, so paint matches exactly")
        else:
            col.prop(self, "distance")
            col.label(text="Place both meshes on top of each other", icon='INFO')
        if dest.active_material:
            col.label(text=f"Replaces {dest.active_material.name} on {dest.name}", translate=False)

    def change(self, context):
        if self.mode == 'UV':
            missed = transfer_uv(self, context, self.uv_map)
        else:
            missed = transfer_object(self, context, context.view_layer.objects.get(self.target), self.distance)
        if missed < .001:
            self.report({'INFO'}, f"Paint moved to {self.uv_map if self.mode == 'UV' else self.target}")


classes = (MATERIAL_OT_paint_resolution, MATERIAL_OT_paint_transfer)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
