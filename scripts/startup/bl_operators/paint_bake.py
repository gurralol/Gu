# SPDX-License-Identifier: GPL-2.0-or-later
"""Bake mesh maps for a painted material, from its own mesh, its sculpted detail or a high-poly mesh.

The rays run in C++ (paint.native_bake). This file holds the settings, attaches the new images to
the layers and finds maps that no longer fit the mesh.
"""
import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty, PointerProperty, StringProperty

# Identifier, label, on by default and what it is for.
MAPS = (
    ('AO', "Ambient Occlusion", True, "Dark where the shape shelters itself. For dust, dirt and soft shading"),
    ('CURVATURE', "Edges", True, "Bright along outer edges. For worn paint and highlights"),
    ('CAVITY', "Crevices", True, "Bright inside folds and corners. For dirt and grime"),
    ('THICKNESS', "Thickness", True, "Dark where the mesh is thin. For ears, leaves and light that shines through"),
    ('POSITION', "Position", True, "Place on the object. For gradients from bottom to top"),
    ('NORMAL', "Direction", True, "Where the surface faces on the object. For dust on top or streaks below"),
    ('WORLD_NORMAL', "Direction in Scene", False, "Like Direction, for the way the object is turned in the scene"),
    ('BENT_NORMAL', "Open Direction", False, "The direction that is least sheltered"),
    ('HEIGHT', "Distance to Detail", False, "How far the detail lies above or below the painted mesh"),
    ('MATERIAL_ID', "Color by Material", False, "One color for each material of the detailed mesh, for the ID fill"),
    ('OBJECT_ID', "Color by Part", False, "One color for each object and each loose part, for the ID fill"),
    ('ATTRIBUTE', "Color Attribute", False, "A color attribute of the mesh, such as sculpted color"),
)
LABELS = {role: label for role, label, _, _ in MAPS}
DETAIL = 'TANGENT_NORMAL'
LAYER = "Baked Detail"


def mesh_only(_self, obj):
    return obj.type == 'MESH'


def setting_changed(_self, context):
    mat = getattr(context.object, 'active_material', None) if context.object else None
    if mat:
        _fresh.pop(mat.session_uid, None)


def switch(role):
    return 'use_' + role.lower()


class MaterialBakeSettings(bpy.types.PropertyGroup):
    source: EnumProperty(name="Detail From", default='SELF', update=setting_changed, items=[
        ('SELF', "This Mesh", "Find edges, crevices and shelter on the painted mesh as it is shown"),
        ('MULTIRES', "Sculpted Detail", "Bring the finest Multires level onto the level that is shown"),
        ('OBJECT', "High-Poly Object", "Bring the detail of another mesh in the same place onto this one"),
        ('COLLECTION', "High-Poly Collection", "Bring the detail of all meshes in a collection onto this one")])
    high: PointerProperty(name="High-Poly", type=bpy.types.Object, poll=mesh_only, update=setting_changed,
                          description="Detailed mesh in the same place. It can be hidden")
    collection: PointerProperty(name="High-Poly", type=bpy.types.Collection, update=setting_changed,
                                description="Detailed meshes in the same place. They can be hidden")
    match_names: BoolProperty(
        name="Match by Name", default=False, update=setting_changed,
        description="Each mesh only takes detail from meshes with its name, such as arm_low and arm_high")
    use_others: BoolProperty(
        name="All Objects With This Material", default=False, update=setting_changed,
        description="Also bake the other objects that share this paint. Their UVs must not overlap")
    cage: PointerProperty(
        name="Cage", type=bpy.types.Object, poll=mesh_only, update=setting_changed,
        description="Inflated copy of the painted mesh. Rays start on it, for shapes where Reach is not enough")
    use_reach: BoolProperty(
        name="Set Reach", default=False, update=setting_changed,
        description="Choose how far to look for detail. Otherwise it is measured")
    front: FloatProperty(name="Outward", subtype='DISTANCE', min=0, default=.05, update=setting_changed,
                         description="How far the detail can rise above the painted mesh")
    back: FloatProperty(name="Inward", subtype='DISTANCE', min=0, default=.05, update=setting_changed,
                        description="How far the detail can lie below the painted mesh")
    detail_layer: BoolProperty(
        name="Detail as a Layer", default=True,
        description="Add a layer that shows the fine detail on this mesh, without more faces")
    antialias: EnumProperty(name="Smoothing", default='2', update=setting_changed, items=[
        ('1', "Fast", "One point for each pixel, for tests"),
        ('2', "Normal", "Four points for each pixel"),
        ('4', "Best", "Sixteen points for each pixel")])
    samples: IntProperty(name="Ray Count", min=4, max=4096, soft_max=256, default=32, update=setting_changed,
                         description="Rays for each point. More rays remove grain")
    distance: FloatProperty(
        name="Shelter Distance", subtype='DISTANCE', min=0, default=0, update=setting_changed,
        description="How far away a surface can be and still cast shade. Also the largest thickness. "
                    "Zero uses a third of the object")
    edge_width: FloatProperty(name="Edge Width", subtype='PIXEL', min=.5, max=256, soft_min=1, soft_max=32, default=6,
                              update=setting_changed, description="Width of the edges and crevices")
    padding: IntProperty(name="Edge Padding", min=0, max=256, soft_max=64, default=8, subtype='PIXEL',
                         update=setting_changed,
                         description="Continue the maps past the UV islands, which prevents visible seams")
    occluders: PointerProperty(
        name="Shade From", type=bpy.types.Collection, update=setting_changed,
        description="Other meshes that shelter this one, such as a helmet on a head")
    attribute: StringProperty(name="Attribute", update=setting_changed,
                              description="Color attribute to bake. Empty for the active one")
    missed: FloatProperty(options={'HIDDEN'})


for _role, _label, _on, _text in MAPS:
    MaterialBakeSettings.__annotations__[switch(_role)] = BoolProperty(name=_label, default=_on, description=_text)


def multires(obj):
    """Modifier and the level that is not shown, if any."""
    mod = next((m for m in obj.modifiers if m.type == 'MULTIRES'), None)
    return mod, bool(mod and mod.total_levels > (mod.levels if mod.show_viewport else 0))


def targets(context, mat):
    settings, obj = mat.paint_bake, context.object
    result = [obj]
    if settings.use_others and settings.source != 'MULTIRES':
        result += [o for o in context.view_layer.objects if o != obj and o.type == 'MESH'
                   and any(slot.material == mat for slot in o.material_slots)]
    return result


def sources(context, mat):
    """Objects with the detail. Raises when the choice is incomplete."""
    settings, lows = mat.paint_bake, targets(context, mat)
    if settings.source == 'OBJECT':
        if not settings.high:
            raise ValueError("Choose the high-poly object first")
        if settings.high in lows:
            raise ValueError("Choose another object than the painted one")
        return [settings.high]
    if settings.source == 'COLLECTION':
        if not settings.collection:
            raise ValueError("Choose the high-poly collection first")
        found = [o for o in settings.collection.all_objects
                 if o.type == 'MESH' and o not in lows and o != settings.cage]
        if not found:
            raise ValueError(f"{settings.collection.name} has no other meshes")
        return found
    if settings.source == 'MULTIRES':
        mod, finer = multires(context.object)
        if not mod:
            raise ValueError("This mesh has no Multires modifier with sculpted detail")
        if not finer:
            raise ValueError("Lower Level Viewport in the Multires modifier first. "
                             "The bake brings back the detail that it hides")
    return []


def occluders(settings):
    return [o for o in settings.occluders.all_objects if o.type == 'MESH'] if settings.occluders else []


def world(obj):
    """Stored placement, which also works for hidden objects."""
    matrix = obj.matrix_basis.copy()
    if obj.parent:
        matrix = world(obj.parent) @ obj.matrix_parent_inverse @ matrix
    return matrix


def plain(value):
    if isinstance(value, float):
        return float(f"{value:.5g}")
    if isinstance(value, bpy.types.ID):
        return value.name_full
    if isinstance(value, (bool, int, str)) or value is None:
        return value
    try:
        return tuple(plain(v) for v in value)
    except TypeError:
        return None


def modifiers(obj):
    skip = {'rna_type', 'name', 'is_active', 'show_expanded', 'show_render', 'execution_time', 'persistent_uid',
            'sculpt_levels', 'render_levels', 'show_in_editmode', 'show_on_cage', 'use_pin_to_last'}
    return [(m.type, [(p.identifier, plain(getattr(m, p.identifier))) for p in m.bl_rna.properties
                      if p.identifier not in skip and p.type != 'COLLECTION'])
            for m in obj.modifiers if m.show_viewport]


def bake_key(context, mat):
    """Everything that decides how the maps look, except which ones are chosen."""
    import hashlib
    settings, stack = mat.paint_bake, mat.native_paint
    lows, highs = targets(context, mat), sources(context, mat)
    uv = context.object.data.uv_layers.active
    name = uv.name if uv else ""
    place = world(context.object).inverted_safe()
    cage = [settings.cage] if settings.cage and highs else []
    color = settings.attribute if settings.use_attribute else ""
    parts = [stack.resolution, [t.number for t in next((e.image.tiles for e in stack.entries if e.image), ())],
             name, color, settings.source, settings.match_names, settings.antialias, settings.samples,
             plain(settings.distance), plain(settings.edge_width), settings.padding,
             (plain(settings.front), plain(settings.back)) if settings.use_reach and highs and not cage else None,
             plain(settings.back) if cage else None]
    for obj in (*lows, *highs, *cage, *occluders(settings)):
        attributes = ",".join(filter(None, (name if obj in lows else "", color)))
        parts.append((stack.surface_hash(obj, attributes=attributes), modifiers(obj),
                      plain([v for row in place @ world(obj) for v in row])))
    return hashlib.blake2b(repr(parts).encode(), digest_size=12).hexdigest()


def baked(stack):
    """Records of baked maps by role. The same image can also be used by masks."""
    groups = {e.uid for e in stack.entries if e.kind == 'GROUP' and e.role == 'GRAPH_MAPS'}
    return {e.role: e for e in stack.entries if e.parent_uid in groups and e.image and "gu_bake" in e.image}


def detail_entry(stack):
    return next((e for e in stack.entries if e.kind == 'TARGET' and e.image
                 and e.image.get("gu_bake_role") == DETAIL), None)


# Whether the baked maps of a material still fit, by session number. Filled by a timer.
_fresh = {}


def fits(mat):
    """False when the maps are out of date, None while this is not known yet."""
    state = _fresh.get(mat.session_uid)
    if state is None and not bpy.app.timers.is_registered(check_fresh):
        bpy.app.timers.register(check_fresh, first_interval=.5)
    return state


def check_fresh():
    context = bpy.context
    for window in context.window_manager.windows:
        with context.temp_override(window=window):
            obj = context.object
            mat = obj.active_material if obj and obj.type == 'MESH' else None
            if not mat or not mat.native_paint.version or mat.session_uid in _fresh:
                continue
            images = [e.image for e in baked(mat.native_paint).values()]
            detail = detail_entry(mat.native_paint)
            images += [detail.image] if detail else []
            try:
                key = bake_key(context, mat) if images else ""
            except ValueError:
                key = ""
            _fresh[mat.session_uid] = all(image["gu_bake"] == key for image in images)
            for area in window.screen.areas:
                if area.type == 'PROPERTIES':
                    area.tag_redraw()


@bpy.app.handlers.persistent
def shape_changed(_scene, graph):
    if _fresh and any((u.is_updated_geometry or u.is_updated_transform) and isinstance(u.id, (bpy.types.Object,
                      bpy.types.Mesh)) for u in graph.updates):
        _fresh.clear()


@bpy.app.handlers.persistent
def file_changed(*_args):
    _fresh.clear()


def sharpest_copy(context, obj):
    """Temporary object that shows the finest Multires level."""
    copy = obj.copy()
    mod, _ = multires(copy)
    mod.levels = mod.total_levels
    mod.show_viewport = True
    return copy


def numbers(objects):
    return ",".join(str(o.session_uid) for o in objects)


def arguments(context, mat, highs, chosen):
    settings = mat.paint_bake
    reach = settings.use_reach or settings.cage
    obj = context.object
    return dict(
        maps=chosen, targets=numbers(targets(context, mat)), sources=numbers(highs),
        occluders=numbers(occluders(settings)), cage=numbers([settings.cage] if settings.cage and highs else []),
        uv_map=obj.data.uv_layers.active.name, attribute=settings.attribute,
        match_names=settings.match_names and settings.source == 'COLLECTION', samples=settings.samples,
        antialias=int(settings.antialias), padding=settings.padding, distance=settings.distance,
        front=settings.front if reach else 0, back=settings.back if reach else 0, edge_width=settings.edge_width)


class MATERIAL_OT_bake_maps(bpy.types.Operator):
    """Measure the shape of the mesh, so that masks and materials can follow it. You can keep working meanwhile"""
    bl_idname = "material.bake_maps"
    bl_label = "Bake Mesh Maps"

    @classmethod
    def poll(cls, context):
        obj = context.object
        mat = getattr(obj, 'active_material', None)
        if not obj or obj.type != 'MESH' or not mat or not mat.is_editable or not mat.native_paint.version:
            return False
        if mat.native_paint.locked:
            cls.poll_message_set("This material is locked. Unlock it first")
            return False
        if not obj.data.uv_layers.active:
            cls.poll_message_set("Unwrap the mesh first")
            return False
        if bpy.app.is_job_running('OBJECT_BAKE'):
            cls.poll_message_set("Baking is still running")
            return False
        return True

    def start(self, context, mode):
        mat = context.object.active_material
        settings = mat.paint_bake
        temporary = None
        try:
            highs = sources(context, mat)
            if settings.source == 'MULTIRES':
                temporary = sharpest_copy(context, context.object)
                highs = [temporary]
            chosen = {role for role, *_ in MAPS if getattr(settings, switch(role))}
            if highs and settings.detail_layer:
                chosen.add(DETAIL)
            if not chosen:
                raise ValueError("Choose at least one map under Maps")
            key = bake_key(context, mat)
            result = bpy.ops.paint.native_bake(mode, **arguments(context, mat, highs, chosen))
            _started[mat.session_uid] = key
            return result
        except (RuntimeError, ValueError, MemoryError) as error:
            self.report({'WARNING'}, str(error).removeprefix("Error: ").strip() or "Not enough memory")
            return {'CANCELLED'}
        finally:
            if temporary:
                bpy.data.objects.remove(temporary)

    def invoke(self, context, event):
        result = self.start(context, 'INVOKE_DEFAULT')
        if result == {'RUNNING_MODAL'}:
            self.report({'INFO'}, "Baking. Progress is shown at the bottom of the window")
            return {'FINISHED'}
        return result

    def execute(self, context):
        result = self.start(context, 'EXEC_DEFAULT')
        if result != {'FINISHED'}:
            return {'CANCELLED'}
        return bpy.ops.material.bake_attach(material=context.object.active_material.session_uid)


# The key that belonged to the shape when a bake started, by session number of the material.
_started = {}


def staged_images():
    return {image["gu_bake_staged"]: image for image in bpy.data.images if "gu_bake_staged" in image}


def add_detail(mat, image):
    """Show the baked normals with a locked layer at the bottom. Returns a note for the artist."""
    stack = mat.native_paint
    edit = bpy.ops.paint.native_layer
    active, note = stack.active_uid, ""
    old = detail_entry(stack)
    layer = None
    if old:
        channel = stack.entries[old.parent_uid]
        layer = stack.entries[channel.parent_uid]
        if layer.locked:
            layer.locked = False
            previous, uid = old.image, channel.uid
            old.locked = False
            stack.remove(old)
            stack.add('TARGET', name=LAYER, parent_uid=uid, image=image)
            if not previous.users:
                bpy.data.images.remove(previous)
        else:
            # Unlocked by the artist, who may have painted on it.
            del old.image["gu_bake_role"]
            layer.hidden = True
            note = f"{layer.name} was unlocked, so it is kept and hidden"
            layer = None
    if not layer:
        known = {e.uid for e in stack.entries}
        edit('EXEC_DEFAULT', False, action='FILL', name=LAYER)
        uid = next(e.uid for e in stack.entries if e.uid not in known and e.kind == 'LAYER')
        edit('EXEC_DEFAULT', False, action='OUTPUT', uid=uid, channel='tangent_normal', name="Normal")
        for channel in (e for e in stack.entries if e.kind == 'CHANNEL' and e.parent_uid == uid):
            # Only the normals are its own. Everything else shows the layers below.
            channel.locked = channel.role != 'tangent_normal'
            if not channel.locked:
                owner = channel.uid
        stack.add('TARGET', name=LAYER, parent_uid=owner, image=image)
        edit('EXEC_DEFAULT', False, action='MOVE', uid=uid, location='BELOW')
        layer = stack.entries[uid]
    layer.locked = True
    if active in stack.entries:
        stack.select(active)
    return note


class MATERIAL_OT_bake_attach(bpy.types.Operator):
    """Use the finished maps in the layers of the material"""
    bl_idname = "material.bake_attach"
    bl_label = "Bake Mesh Maps"
    bl_options = {'UNDO', 'INTERNAL'}

    material: IntProperty(options={'HIDDEN', 'SKIP_SAVE'})

    def execute(self, context):
        from .material_workspace import publish_live
        staged = staged_images()
        mat = next((m for m in bpy.data.materials if m.session_uid == self.material), None)
        obj = context.object
        slot = next((i for i, s in enumerate(obj.material_slots) if s.material == mat), None) if mat and obj else None
        if slot is None:
            obj = next((o for o in context.view_layer.objects if o.type == 'MESH' and mat
                        and any(s.material == mat for s in o.material_slots)), None)
            slot = next(i for i, s in enumerate(obj.material_slots) if s.material == mat) if obj else None
        if not staged or slot is None:
            for image in staged.values():
                bpy.data.images.remove(image)
            self.report({'WARNING'}, "The painted material is no longer in the scene")
            return {'CANCELLED'}
        key, settings, stack = _started.pop(self.material, ""), mat.paint_bake, mat.native_paint
        missed = staged.pop('MISSED', None)
        settings.missed = missed["missed"] if missed else 0
        for old in [i for i in bpy.data.images if "gu_bake_missed" in i and i["gu_bake_missed"] == mat.name]:
            bpy.data.images.remove(old)
        if missed:
            del missed["gu_bake_staged"]
            if settings.missed < .01:
                bpy.data.images.remove(missed)
            else:
                missed["gu_bake_missed"] = mat.name
                missed.use_fake_user = True
        active = obj.active_material_index
        notes = []
        replaced = {e.image for e in stack.entries if e.image and e.role in staged
                    and ("gu_bake" in e.image or "gu_map_signature" in e.image)}
        try:
            obj.active_material_index = slot
            with context.temp_override(object=obj, active_object=obj):
                for role, image in staged.items():
                    del image["gu_bake_staged"]
                    image["gu_bake"], image["gu_bake_role"] = key, role
                    if role == DETAIL:
                        notes.append(add_detail(mat, image))
                    else:
                        bpy.ops.paint.native_layer('EXEC_DEFAULT', False, action='BIND_MAP', channel=role,
                                                   map_image_uid=image.session_uid)
                if stack.limit_kind not in {'NONE', 'IMAGE'}:
                    from .paint_limit import limit
                    limit(context, mat, stack.limit_kind, keep=True)
                publish_live(self, mat)
        except (RuntimeError, ValueError, MemoryError) as error:
            self.report({'WARNING'}, str(error).removeprefix("Error: ").strip())
            return {'CANCELLED'}
        finally:
            obj.active_material_index = active
            for image in (*staged.values(), *replaced):
                if not image.users:
                    bpy.data.images.remove(image)
        for role, image in staged.items():
            image.name = f"{mat.name} {LABELS.get(role, LAYER)}"
        _fresh.pop(mat.session_uid, None)
        count = len(staged)
        text = f"Baked {count} map{'s' if count != 1 else ''}"
        if settings.missed >= .01:
            self.report({'WARNING'}, f"{text}. {max(1, round(settings.missed*100))}% of the surface found no detail. "
                        "Set a larger Reach under Options")
        else:
            self.report({'INFO'}, ". ".join([text, *filter(None, notes)]))
        return {'FINISHED'}


def draw_bake(layout, context, mat):
    """Where the detail comes from and one button. Everything else has a good default."""
    settings, stack = mat.paint_bake, mat.native_paint
    layout.use_property_split = True
    layout.use_property_decorate = False
    col = layout.column()
    col.prop(settings, "source")
    if settings.source == 'OBJECT':
        col.prop(settings, "high", text="Object")
    elif settings.source == 'COLLECTION':
        col.prop(settings, "collection", text="Collection")
        col.prop(settings, "match_names")
    problem = ""
    try:
        highs = sources(context, mat)
    except ValueError as error:
        highs, problem = [], str(error)
    detailed = settings.source != 'SELF'
    maps = baked(stack)
    row = layout.row()
    row.scale_y = 1.3
    row.enabled = not problem
    running = bpy.app.is_job_running('OBJECT_BAKE')
    row.operator("material.bake_maps", icon='RENDER_STILL',
                 text="Baking..." if running else "Bake Again" if maps else "Bake Mesh Maps")
    if problem:
        for line in problem.split(". "):
            layout.label(text=line, icon='INFO')
    elif maps and fits(mat) is False and not running:
        layout.label(text="The mesh or an option changed since the last bake", icon='ERROR')
    if maps and settings.missed >= .01:
        layout.label(text=f"{max(1, round(settings.missed*100))}% found no detail. Increase Reach", icon='ERROR')
    elif not maps and not problem:
        layout.label(text="Lets masks follow edges, crevices and shade", icon='INFO')

    head, body = layout.panel("gu_bake_maps", default_closed=True)
    chosen = sum(getattr(settings, switch(role)) for role, *_ in MAPS)
    head.label(text=f"Maps ({chosen})")
    if body:
        body.use_property_split = False
        if detailed:
            body.prop(settings, "detail_layer")
        flow = body.grid_flow(row_major=True, columns=2, even_columns=True, align=True)
        for role, *_ in MAPS:
            flow.prop(settings, switch(role))
        if settings.use_attribute:
            owner = settings.high if settings.source == 'OBJECT' and settings.high else context.object
            body.prop_search(settings, "attribute", owner.data, "color_attributes", text="Attribute")
        tiles = len(next((e.image.tiles for e in stack.entries if e.image), (None,)))
        size = (chosen + (detailed and settings.detail_layer)) * tiles * stack.resolution**2 * 16 / 2**20
        if size >= 1000:
            body.label(text=f"Needs about {size/1024:.1f} GB of memory", icon='INFO')
    head, body = layout.panel("gu_bake_options", default_closed=True)
    head.label(text="Options")
    if body:
        body.prop(settings, "antialias")
        body.prop(settings, "samples")
        body.prop(settings, "edge_width")
        body.prop(settings, "distance")
        body.prop(settings, "occluders")
        body.prop(settings, "padding")
        if settings.source != 'MULTIRES' and mat.users > 1:
            body.prop(settings, "use_others")
        if highs or detailed:
            body.separator()
            if settings.source != 'MULTIRES':
                body.prop(settings, "cage")
            if settings.cage and settings.source != 'MULTIRES':
                body.prop(settings, "back")
            else:
                body.prop(settings, "use_reach")
                if settings.use_reach:
                    sub = body.column(align=True)
                    sub.prop(settings, "front")
                    sub.prop(settings, "back")


classes = (MaterialBakeSettings, MATERIAL_OT_bake_maps, MATERIAL_OT_bake_attach)
_handlers = (('depsgraph_update_post', shape_changed), ('load_post', file_changed), ('undo_post', file_changed),
             ('redo_post', file_changed))


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Material.paint_bake = PointerProperty(type=MaterialBakeSettings)
    for name, handler in _handlers:
        getattr(bpy.app.handlers, name).append(handler)


def unregister():
    for name, handler in _handlers:
        getattr(bpy.app.handlers, name).remove(handler)
    if bpy.app.timers.is_registered(check_fresh):
        bpy.app.timers.unregister(check_fresh)
    del bpy.types.Material.paint_bake
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
