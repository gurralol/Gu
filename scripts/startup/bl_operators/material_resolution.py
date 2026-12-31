# SPDX-License-Identifier: GPL-2.0-or-later
"""Build a changed texture set on a copy, keeping all original image buffers untouched."""
from contextlib import contextmanager
import bpy
from bpy.props import IntProperty
from . import paint_stack as ps, material_stack_v2 as v2, material_history as history


def layers(stack):
    for layer in stack.layers:
        for key in ('coverage', 'mask', 'pigment', 'baked_mask', 'preview'):
            yield layer, key
        for item in layer.canvases:
            yield item, "image"
        for role in ps.CHANNELS:
            yield getattr(layer, role+'_settings'), "baked"
        for effect in layer.effects:
            if effect.kind in {'GRAPH', 'PAINT'}:
                yield effect, 'frozen'
        for node in stack.id_data.node_tree.nodes:
            if (node.get("paint_uid") == layer.uid and node.type == 'TEX_IMAGE'
                    and node.get("paint_role", "").startswith("raster_")):
                yield node, 'image'


def budget(stack, size):
    images = {image for owner, key in layers(stack) if (image := getattr(owner, key))}
    tiles = len(stack.tiles)
    count = len(images)*tiles+len(stack.maps)
    # Simple CPU planning estimate. EXR compression and projected bakes are scene-dependent.
    return dict(images=count, recorded=sum(history.KEY in i for i in images),
                mib=(count+6)*size**2*16/2**20, seconds=(count+len(stack.maps)*6)*size**2/10e6)


def explicit_maps(stack):
    # Ray diagnostics are produced automatically by a projection. They are never a selectable role.
    return {entry.name: entry.signature for entry in stack.maps
            if entry.signature.startswith("MB3/") and entry.name.partition('.')[0] != 'RAY_ERRORS'}


def check_bakes(context, stack):
    """Check original-resolution signatures before staging. Leave source flags and images intact."""
    from . import material_bake as bake
    from .material_bake_signatures import signatures
    from .material_bake_tiles import numbers

    recorded = explicit_maps(stack)
    if not recorded:
        return
    context.view_layer.update()
    options = bake.configuration(context)
    options.resolution = 0
    selected = bake.roles(options)
    if options.scope != 'ACTIVE' or set(selected) != {key.partition('.')[0] for key in recorded}:
        raise ValueError("Match the original map roles and Active Material in Bake first")
    target = next(bake.targets(context, options))
    expected = {}
    for tile in numbers(target, options):
        current = signatures(context, target, options, selected, tile=tile)
        expected.update((bake.map_key(role, tile), current[role]) for role in selected)
    if recorded != expected:
        raise ValueError("Restore the high mesh, UV tiles and bake settings or rebake at the original size first")


def preflight(context):
    mat = getattr(context.object, "active_material", None)
    if not mat or mat.paint_stack.version != 2 or not mat.is_editable:
        raise ValueError("Select an editable paint stack")
    stack = mat.paint_stack
    error = v2.binding_error(stack, context.object) or v2.conversion_error(mat) or next(ps.image_issues(stack), "")
    if error or stack.delivery.locked:
        raise ValueError(error or "Unlock the texture set to change resolution")
    check_bakes(context, stack)
    return stack


@contextmanager
def stage(context, obj, source, *, transfer=False):
    before = {im.session_uid for im in bpy.data.images}
    original = obj.active_material
    slots = [(slot, slot.link) for i, slot in enumerate(obj.material_slots)
             if (i == obj.active_material_index if transfer else slot.material == original)]
    shared = (obj.data.users > 1 or not obj.data.is_editable or
              (original and original.users-int(original.use_fake_user) > len(slots)))
    name = source.name
    changed = source.copy()
    try:
        # Keep stable IDs inside a resized texture set. When transferring to a separate mesh
        # allocate a new namespace as for a local copy.
        if transfer or shared:
            ids = v2.remap_copy(changed)
            v2.copy_surface_controls(changed, obj.data, ids)
        for slot, link in slots:
            if obj.data.users > 1 or not obj.data.is_editable:
                slot.link = 'OBJECT'
            slot.material = changed
        stack = changed.paint_stack
        stack.source_object = obj
        stack.uv_map = obj.data.uv_layers.active.name
        context.view_layer.update()
        yield stack
        context.view_layer.update()
        ps.select_canvas(changed)
        # Keep the exported {set} token stable without renaming a shared material.
        if not transfer and not source.users:
            source.name = "Previous " + name
            changed.name = name
    except Exception:
        for slot, link in slots:
            slot.link = link
            if slot.material != original:
                slot.material = original
        if original:
            ps.select_canvas(original)
        bpy.data.materials.remove(changed)
        context.view_layer.update()
        raise
    finally:
        for im in list(bpy.data.images):
            if not im.users and im.session_uid not in before:
                bpy.data.images.remove(im)


def checked(cancel):
    if cancel and cancel():
        raise ValueError("Cancelled. Original material retained")


def regenerate(context, stack, cancel):
    from . import material_graph_paint, material_recipe, material_surface_tools, material_bake, material_layers
    explicit = explicit_maps(stack)
    generated = {m.name.split('.')[0] for m in stack.maps if m.signature.startswith("GEN3/")}
    simple = {m.name for m in stack.maps if m.image and m.image.get("recipe_bake")}
    for item in (*stack.maps, *stack.sculpt_maps):
        item.stale = True
    if explicit:
        if context.scene.material_bake.resolution not in {0, stack.resolution}:
            raise ValueError("Set the bake resolution to automatic or match the new size")
        material_bake.bake(context, cancel=cancel)
    # A previous high-to-low diagnostic has no meaning after an intentional low-only rebake.
    for index in reversed(range(len(stack.maps))):
        item = stack.maps[index]
        if item.stale and item.name.partition('.')[0] == 'RAY_ERRORS':
            stack.maps.remove(index)
    if generated:
        material_bake.bake(context, requested=sorted(generated), cancel=cancel)
    if simple:
        material_recipe.bind_maps(context, stack, sorted(simple), force=True)
    for layer in stack.layers:
        checked(cancel)
        if layer.get('graph_source'):
            material_graph_paint.refresh(context, layer)
        if layer.get("gu_surface_tool"):
            material_surface_tools.rebuild(context.object, layer)
        if layer.get("gu_input"):
            from . import material_integrations
            material_integrations.refresh(layer, force=True)
        for effect in layer.effects:
            if effect.get('graph_source'):
                material_graph_paint.refresh(context, layer, effect)
        if layer.locked:
            material_layers.lock(layer, context)
    material_recipe.refresh(stack)
    error = next(ps.image_issues(stack), "")
    if error:
        raise ValueError(error)
    checked(cancel)


def resize_image(original, stack, image, cancel):
    from .material_channels import read_texture
    journal = history.verify(image) if history.KEY in image else None
    raster = image.get("_gu_raster_origin")
    if journal is None and (not raster or image.get("_gu_resampled") != history.signature(image)):
        raster = history.snapshot(original, image, image.name+" Original")
    result = ps.new_canvas(stack, image.name, floating=image.is_float)
    result.colorspace_settings.name = image.colorspace_settings.name
    result.alpha_mode = image.alpha_mode
    for n in ps.tile_numbers(stack):
        checked(cancel)
        data = (history.replay(journal, n, image.is_float, size=stack.resolution) if journal else
                read_texture(raster, stack.resolution, n))
        ps.tile_buffer(result, n).pixels.foreach_set(data.ravel())
    result.update()
    result.pack()
    if journal:
        journal['result'] = history.signature(result)
        history.attach(result, journal)
    else:
        result["_gu_raster_origin"] = raster
        result["_gu_resampled"] = history.signature(result)
    if result.source == 'TILED':
        result.tiles.active_index = image.tiles.active_index
    return result


def replace(stack, make):
    replacements = {}
    for owner, key in layers(stack):
        image = getattr(owner, key)
        if image and image not in replacements:
            replacements[image] = make(image)
        if image:
            if isinstance(owner, bpy.types.Node):
                owner.image = replacements[image]
            else:
                owner[key] = replacements[image]
    for node in stack.id_data.node_tree.nodes:
        if node.type == 'TEX_IMAGE' and node.image in replacements:
            node.image = replacements[node.image]


def resize(context, size, cancel=None):
    original = preflight(context)
    if not 32 <= size <= 8192 or size == original.resolution:
        raise ValueError("Choose a different size from 32 to 8192 px")
    checked(cancel)
    with stage(context, context.object, original.id_data) as stack:
        stack.resolution = size
        for tile in stack.tiles:
            tile.size = size
        replace(stack, lambda image: resize_image(original, stack, image, cancel))
        regenerate(context, stack, cancel)
    return stack


class MATERIAL_OT_paint_resolution(bpy.types.Operator):
    """Resize this texture set from its recorded strokes, source pixels and procedural controls"""
    bl_idname = "material.paint_resolution"
    bl_label = "Change Resolution"
    bl_options = {'UNDO'}

    size: IntProperty(name="Resolution", subtype='PIXEL', min=32, max=8192, default=2048)

    @classmethod
    def poll(cls, context):
        mat = getattr(context.object, 'active_material', None)
        return bool(mat and mat.paint_stack.version == 2 and mat.is_editable)

    def invoke(self, context, event):
        try:
            stack = preflight(context)
        except ValueError as ex:
            self.report({'WARNING'}, str(ex))
            return {'CANCELLED'}
        self.size = stack.resolution*2 if stack.resolution <= 4096 else 4096
        return context.window_manager.invoke_props_dialog(self, width=395, confirm_text="Resize Set")

    def draw(self, context):
        stack = context.object.active_material.paint_stack
        ui = self.layout
        ui.label(text=f"{stack.id_data.name} · {stack.resolution} px · {len(stack.tiles)} {'tile' if len(stack.tiles) == 1 else 'tiles'}", translate=False)
        ui.prop(self, "size")
        estimate = budget(stack, self.size)
        ui.label(text=f"{estimate['recorded']} recorded canvases · {len(stack.maps)} maps")
        ui.label(text="Raster pixels retain their original detail", icon='INFO')
        seconds = f"{estimate['seconds']:.1f} s" if estimate['seconds'] >= .1 else "< 0.1 s"
        ui.label(text=f"Estimate · {estimate['mib']:,.0f} MiB · {seconds} plus baking")

    def execute(self, context):
        try:
            resize(context, self.size)
        except (ValueError, KeyError, RuntimeError, MemoryError) as error:
            self.report({'WARNING'}, str(error) or "Reduce resolution or available tiles")
            return {'CANCELLED'}
        return {'FINISHED'}


classes = (MATERIAL_OT_paint_resolution,)
