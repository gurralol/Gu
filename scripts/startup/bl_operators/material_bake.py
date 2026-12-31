# SPDX-License-Identifier: GPL-2.0-or-later
"""Material Paint mesh baking. Keep the low mesh, selection and paint target intact."""
from contextlib import contextmanager
from typing import NamedTuple

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty, PointerProperty, StringProperty
from bpy.types import Operator, PropertyGroup

from . import paint_maps
from .material_bake_tiles import filter_tiles, numbers, resolve

classes = ()  # Registered explicitly, after paint_stack.
MAPS = {
    'TANGENT_NORMAL': "Tangent Normal",
    'NORMAL': "Object Normal", 'POSITION': "Position", 'COVERAGE': "UV Coverage",
    'WORLD_NORMAL': "World Normal", 'OBJECT_ID': "Object ID", 'MATERIAL_ID': "Material ID",
    'ATTRIBUTE': "Named Attribute",
    'BENT_NORMAL': "Bent Normal", 'THICKNESS': "Thickness",
    'HEIGHT': "Signed Height", 'DISPLACEMENT': "Displacement",
    'SCULPT_MASK': "Sculpt Layer Mask", 'SCULPT_RELIEF': "Sculpt Relief", 'SCULPT_COLOR': "Sculpt Color",
    'CURVATURE': "Curvature", 'CAVITY': "Cavity", 'AO': "Ambient Occlusion",
}
DEFAULTS = {'NORMAL', 'CURVATURE', 'AO'}


def mesh_only(_self, obj):
    return obj.type == 'MESH'


class MaterialBakeSettings(PropertyGroup):
    tiles: StringProperty(name="UV Tiles", description="Comma-separated UDIMs, empty for all bound tiles")
    supersample: EnumProperty(name="Supersampling", items=[
        ('1', "Off", "One sample per pixel"), ('2', "2 × 2", "Four samples per pixel"),
        ('4', "4 × 4", "Sixteen samples per pixel")])
    padding: IntProperty(name="Edge Padding", min=0, max=64, subtype='PIXEL', default=0,
                         description="Extend RGB into unused pixels while keeping the original coverage alpha")
    sculpt_layer: StringProperty(name="Sculpt Layer", description="Leave blank to use the active sculpt layer")
    color: StringProperty(name="Color Attribute", description="Leave blank to use the active paint color attribute")
    curvature_source: EnumProperty(name="Curvature From", items=[
        ('GEOMETRY', "Geometry", "Measure bends along connected edges, including UV seams"),
        ('NORMAL', "Object Normal Map", "Measure variation in the baked object-space normal map")])
    radius_space: EnumProperty(name="Radius In", items=[
        ('TEXEL', "Texels", "Width in texture pixels"),
        ('OBJECT', "Object Units", "Width in the low mesh's local coordinates")])
    radius: FloatProperty(name="Radius", min=.00001, default=3, soft_max=32)
    samples: IntProperty(name="AO Samples", min=1, max=512, default=8)
    distance: FloatProperty(name="Ray Limit", subtype='DISTANCE', min=.00001, default=1)
    self_occlusion: BoolProperty(name="Self Occlusion", default=True,
                                 description="Include matched surfaces in AO and bent-normal rays")
    attribute: StringProperty(name="Attribute", description="Name on the high mesh, or on the target if unpaired")
    page: EnumProperty(items=[('COMMON', "Texture Sets", ""), ('RAYS', "Projection", ""),
                              ('MAPS', "Maps", "")])
    scope: EnumProperty(name="Texture Sets", items=[
        ('ACTIVE', "Active Material", "Use the active object's active material"),
        ('OBJECT', "All on Object", "Use each paint material on the active object"),
        ('SELECTED', "Selected Objects", "Use each paint material on selected meshes")])
    high: PointerProperty(name="High Mesh", type=bpy.types.Object, poll=mesh_only)
    use_selected: BoolProperty(name="Selected to Active",
                               description="Use other selected meshes as high sources")
    sources: PointerProperty(name="High Collection", type=bpy.types.Collection)
    occluders: PointerProperty(name="AO Occluders", type=bpy.types.Collection,
                               description="Extra geometry used only for ambient and bent-normal rays")
    match: EnumProperty(name="Match", items=[
        ('ALL', "All Sources", "Project only against the specified mesh or collection"),
        ('NAME', "By Mesh Name", "Match each low mesh to one high mesh using suffixes")])
    low_suffix: StringProperty(name="Low Suffix", default="_low")
    high_suffix: StringProperty(name="High Suffix", default="_high")
    cage: PointerProperty(name="Cage", type=bpy.types.Object, poll=mesh_only)
    front: FloatProperty(name="Front", subtype='DISTANCE', min=0, default=.05)
    rear: FloatProperty(name="Rear", subtype='DISTANCE', min=0, default=.05)
    extrusion: FloatProperty(name="Cage Extrusion", subtype='DISTANCE', min=0)
    uv: StringProperty(name="UV Map", description="Leave empty to use each texture set's UV map")
    resolution: IntProperty(name="Resolution", min=0, max=8192, subtype='PIXEL',
                            description="Zero uses each texture set's resolution")
    overlap: BoolProperty(name="Allow Stacked UVs", description="The last triangle wins at overlaps")


def switch(role):
    return 'use_' + role.lower()


for _role, _label in MAPS.items():
    MaterialBakeSettings.__annotations__[switch(_role)] = BoolProperty(name=_label, default=_role in DEFAULTS)


class Target(NamedTuple):
    obj: object
    mat: object
    slots: frozenset
    uv: str
    size: int


class Source(NamedTuple):
    obj: object
    matrix: object
    label: str


def instances(collection, parent=None, prefix=""):
    """Include nested collection instances, respecting object and instance-offset transforms."""
    from mathutils import Matrix
    if collection is None:
        return
    parent = Matrix.Identity(4) if parent is None else parent
    for obj in sorted(collection.all_objects, key=lambda ob: ob.name):
        matrix = parent @ obj.matrix_world
        if obj.type == 'MESH':
            yield Source(obj, matrix, prefix + obj.name)
        if obj.instance_type == 'COLLECTION' and obj.instance_collection:
            sub = obj.instance_collection
            yield from instances(sub, matrix @ Matrix.Translation(-sub.instance_offset),
                                 prefix + obj.name + "/")


def match_key(name, suffix):
    import re
    # Blender adds .001 on duplication. Treat these names as ambiguous, never pick arbitrarily.
    name = re.sub(r'\.\d{3,}$', '', name)
    return name.removesuffix(suffix) if suffix and name.endswith(suffix) else None


def sources(target, options):
    if options.high and options.sources:
        raise ValueError("Choose either a high mesh or a high collection")
    if options.high:
        high = options.high
        items = [Source(high, high.matrix_world.copy(), high.name)]
    elif options.use_selected:
        if options.scope != 'ACTIVE' or options.sources:
            raise ValueError("Selected to Active requires Active Material without a source collection")
        items = [Source(o, o.matrix_world.copy(), o.name) for o in bpy.context.selected_objects
                 if o.type == 'MESH' and o not in (target.obj, options.cage)]
        if not items:
            raise ValueError("Select high meshes first, then the active paint mesh")
    elif options.sources:
        items = list(instances(options.sources))
    else:
        items = []
    if options.match == 'NAME':
        key = match_key(target.obj.name, options.low_suffix)
        if not key:
            raise ValueError(f"{target.obj.name}: expected low suffix {options.low_suffix}")
        items = [s for s in items if match_key(s.obj.name, options.high_suffix) == key]
        if len(items) != 1:
            reason = "multiple matches" if items else "no match"
            raise ValueError(f"{target.obj.name}: {reason} for {key}{options.high_suffix}")
    if options.sources and not items:
        raise ValueError("Choose a high collection containing meshes")
    if any(s.obj in (target.obj, options.cage) for s in items):
        raise ValueError("Exclude the target and cage from the high sources")
    return items


def targets(context, options):
    obj = context.object
    if not obj or obj.type != 'MESH':
        raise ValueError("Select a mesh to bake")
    objects = context.selected_objects if options.scope == 'SELECTED' else [obj]
    seen = set()
    for obj in sorted((o for o in objects if o.type == 'MESH'), key=lambda o: o.name):
        slots = {}
        for i, slot in enumerate(obj.material_slots):
            mat = slot.material
            if mat and mat.paint_stack.version in {1, 2}:
                slots.setdefault(mat, set()).add(i)
        for mat, indices in slots.items():
            if options.scope == 'ACTIVE' and mat != obj.active_material:
                continue
            stack = mat.paint_stack
            if not mat.is_editable or mat in seen or (stack.version == 2 and stack.source_object != obj):
                raise ValueError(f"{obj.name}: make a local paint copy of {mat.name} first")
            seen.add(mat)
            uv = obj.data.uv_layers.active
            name = options.uv or (stack.uv_map if stack.version == 2 else '') or (uv.name if uv else '')
            if not name or name not in obj.data.uv_layers:
                raise ValueError(f"{obj.name}: restore UV map {name or 'or unwrap the mesh'}")
            if stack.version == 2 and stack.uv_map != name:
                raise ValueError(f"{mat.name}: use the bound UV map {stack.uv_map}")
            if options.resolution and options.resolution != stack.resolution:
                raise ValueError(f"{mat.name}: match the texture set size ({stack.resolution} px) or use 0")
            yield Target(obj, mat, frozenset(indices), name, stack.resolution)
    if not seen:
        raise ValueError("Set up paint layers on the target material first")


@contextmanager
def evaluated(context, obj, uv=None):
    """Use a private evaluated mesh, including attributes, without changing the editable mesh."""
    graph = context.evaluated_depsgraph_get()
    source = obj.evaluated_get(graph)
    mesh = source.to_mesh(preserve_all_data_layers=True, depsgraph=graph)
    try:
        if not mesh or not mesh.loop_triangles:
            raise ValueError(f"{obj.name}: no triangles after modifiers")
        if uv:
            if uv not in mesh.uv_layers:
                raise ValueError(f"{obj.name}: modifiers removed UV map {uv}")
            mesh.uv_layers.active = mesh.uv_layers[uv]
        yield mesh
    finally:
        source.to_mesh_clear()


def overlaps(a, b):
    """Separating-axis test with open boundaries, so adjacent island edges are allowed."""
    for triangle in (a, b):
        for i, p in enumerate(triangle):
            q = triangle[i-1]
            axis = (p.y-q.y, q.x-p.x)
            pa = [v.x*axis[0] + v.y*axis[1] for v in a]
            pb = [v.x*axis[0] + v.y*axis[1] for v in b]
            if min(max(pa), max(pb)) - max(min(pa), min(pb)) <= 1e-10:
                return False
    return True


def check_mesh(mesh, name, *, slots=None, allow_overlap=False):
    """Reject collapsed geometry and contradictory face winding before allocating maps."""
    edges = set()
    boxes = []
    uv = mesh.uv_layers.active
    if slots and not uv:
        raise ValueError(f"{name}: unwrap the mesh first")
    count = 0
    for tri in mesh.loop_triangles:
        if slots and tri.material_index not in slots:
            continue
        count += 1
        if tri.area <= 1e-15:
            raise ValueError(f"{name}: degenerate triangle on face {tri.polygon_index + 1}")
        for i, index in enumerate(tri.vertices):
            pair = (tri.vertices[i-1], index)
            if pair in edges:
                raise ValueError(f"{name}: inconsistent normals or non-manifold edge, recalculate outside")
            edges.add(pair)
        if slots:
            points = [uv.uv[i].vector.copy() for i in tri.loops]
            a, b, c = points
            if abs((b-a).cross(c-a)) < 1e-12:
                raise ValueError(f"{name}: zero UV area on face {tri.polygon_index + 1}")
            if not allow_overlap:
                x, y = zip(*points)
                boxes.append((min(x), max(x), min(y), max(y), points))
    if not count:
        raise ValueError(f"{name}: no faces assigned to this material")
    active = []
    for left, right, bottom, top, triangle in sorted(boxes, key=lambda row: row[0]):
        active = [row for row in active if row[0] > left]
        for _, low, high, other in active:
            if bottom < high and top > low and overlaps(triangle, other):
                raise ValueError(f"{name}: overlapping UVs, unwrap or enable Allow Stacked UVs")
        active.append((right, bottom, top, triangle))


def check_target(context, target, options):
    pairs = sources(target, options)
    if options.cage and not pairs:
        raise ValueError("Choose high sources before using a cage")
    if pairs and not options.cage and options.front + options.extrusion + options.rear <= 0:
        raise ValueError("Increase the front or rear ray distance")
    for source in pairs:
        with evaluated(context, source.obj) as high:
            check_mesh(high, source.label)
    with evaluated(context, target.obj, target.uv) as mesh:
        check_mesh(mesh, target.obj.name, slots=target.slots, allow_overlap=options.overlap)
        if options.cage:
            if options.cage in (target.obj, options.high):
                raise ValueError("Choose a separate cage mesh")
            with evaluated(context, options.cage) as cage:
                if len(cage.vertices) != len(mesh.vertices) or len(cage.polygons) != len(mesh.polygons) or any(
                        a.vertices[:] != b.vertices[:] for a, b in zip(cage.polygons, mesh.polygons)):
                    raise ValueError("Match cage topology and vertex order to " + target.obj.name)


def roles(options):
    return [role for role in MAPS if getattr(options, switch(role))]


def prepare(context, options):
    selected = roles(options)
    if not selected:
        raise ValueError("Select at least one mesh map")
    result = list(targets(context, options))
    for target in result:
        numbers(target, options)
        check_target(context, target, options)
    return result


def estimate(sets, selected, options=None):
    """Lower bound for the uncompressed output images."""
    return sum(t.size**2 * (len(numbers(t, options)) if options else 1) for t in sets) * len(selected) * 16


def configuration(context, requested=None):
    from types import SimpleNamespace
    settings = context.scene.material_bake
    props = MaterialBakeSettings.__annotations__
    params = {name: getattr(settings, name) for name in props}
    if requested is not None:
        unknown = set(requested) - MAPS.keys()
        if unknown:
            raise ValueError(f"Unknown map roles: {sorted(unknown)}")
        for name in props:
            params[name] = settings.bl_rna.properties[name].default if name not in {
                'high', 'cage', 'sources', 'occluders'} else None
        params.update({switch(key): key in requested for key in MAPS})
    return SimpleNamespace(**params)


def map_key(role, tile=1001):
    return role if tile == 1001 else f"{role}.{tile}"


def bake(context, *, cancel=None, progress=None, requested=None):
    """Run on Blender's main thread. Stage every image before updating paint bindings."""
    from .material_bake_surface import render
    from .material_bake_signatures import signatures
    context.view_layer.update()
    options = configuration(context, requested)
    selected = roles(options)
    sets = prepare(context, options)
    result = {'maps': 0, 'misses': 0, 'wrong': 0}
    staged = []
    try:
        for target in sets:
            stack = target.mat.paint_stack
            if requested is not None:
                paint_maps.validate_maps(context)
            batches = {}
            keys = {}
            for tile in numbers(target, options):
                todo = selected
                if requested is not None:
                    todo = [r for r in selected if not stack.maps.get(map_key(r, tile)) or
                            stack.maps[map_key(r, tile)].stale]
                if not todo:
                    continue
                keys[tile] = signatures(context, target, options, todo, automatic=requested is not None, tile=tile)
                images = render(context, target, options, todo, tile)
                for role in images:
                    images[role] = resolve(images[role], role, target.size)
                batches[tile] = images
            filter_tiles(batches, options)
            for tile, outputs in batches.items():
                for role, pixels in outputs.items():
                    name = map_key(role, tile)
                    image = paint_maps.packed_map(target.mat.name + " " + name.title(), pixels, channel_packed=True)
                    staged.append((stack, name, image, keys[tile][role]))
                    if role == 'RAY_ERRORS':
                        result['misses'] += int(pixels[..., 0].sum())
                        result['wrong'] += int(pixels[..., 1].sum())
                    else:
                        result['maps'] += 1
    except Exception:
        for _, _, image, _ in staged:
            bpy.data.images.remove(image)
        raise
    for stack, role, image, signature in staged:
        item = stack.maps.get(role) or stack.maps.add()
        previous = item.image
        item.name, item.image, item.signature, item.stale = role, image, signature, False
        image['material_bake'] = True
        if previous and previous.get('material_bake') and not previous.users:
            bpy.data.images.remove(previous)
    return result


def bake_roles(context, roles):
    """Fill missing generator inputs on the active set using independent defaults."""
    return bake(context, requested=tuple(roles))


class MATERIAL_OT_check_bake(Operator):
    """Check selected geometry, UV overlaps, normals and cage topology before baking"""
    bl_idname = "material.check_bake"
    bl_label = "Check Meshes"

    def execute(self, context):
        try:
            sets = prepare(context, context.scene.material_bake)
        except (ValueError, RuntimeError) as ex:
            self.report({'WARNING'}, str(ex))
            return {'CANCELLED'}
        self.report({'INFO'}, f"Ready to bake {len(sets)} texture set(s)")
        return {'FINISHED'}


def draw_settings(layout, context):
    options = context.scene.material_bake
    obj = context.object
    layout.use_property_decorate = False
    layout.prop(options, "page", expand=True)
    layout.use_property_split = True
    try:
        sets = list(targets(context, options))
    except ValueError as ex:
        layout.label(text=str(ex), icon='ERROR', translate=False)
        sets = []
    if options.page == 'COMMON':
        layout.prop(options, "scope")
        if obj and obj.type == 'MESH':
            layout.prop_search(options, "uv", obj.data, "uv_layers", text="UV Map")
        if len(sets) == 1:
            row = layout.row()
            row.enabled = False
            row.prop(sets[0].mat.paint_stack, "resolution", text="Set Resolution")
        else:
            layout.label(text="Resolution follows each texture set", icon='INFO')
        layout.prop(options, "tiles")
        layout.label(text="Leave UV Tiles empty to bake all bound tiles", icon='INFO')
        layout.prop(options, "supersample")
        layout.prop(options, "padding")
        for t in sets:
            layout.label(text=f"{t.obj.name} · {t.mat.name} · {t.uv} · {t.size}px", translate=False)
        layout.prop(options, "overlap")
    elif options.page == 'RAYS':
        draw_projection(layout, options, sets)
    else:
        grid = layout.grid_flow(row_major=True, columns=2, even_columns=True)
        grid.use_property_split = False
        for role in MAPS:
            grid.prop(options, switch(role))
        if options.use_attribute:
            layout.prop(options, "attribute")
        if options.use_sculpt_mask:
            layout.prop(options, "sculpt_layer")
        if options.use_sculpt_color:
            layout.prop(options, "color")
        if options.use_object_id or options.use_material_id:
            layout.label(text="IDs use the object's or material's Pass Index", icon='INFO')
        if options.use_ao or options.use_bent_normal:
            layout.prop(options, "samples")
            layout.prop(options, "self_occlusion")
        if options.use_ao or options.use_thickness or options.use_bent_normal:
            layout.prop(options, "distance")
        if options.use_thickness:
            layout.label(text="Open surfaces have zero thickness and alpha")
        if options.use_curvature or options.use_cavity:
            layout.prop(options, "curvature_source")
            layout.prop(options, "radius_space")
            layout.prop(options, "radius")
    count = len(roles(options))
    try:
        size = estimate(sets, roles(options), options) / 1024**2
    except ValueError as ex:
        layout.label(text=str(ex), icon='ERROR', translate=False)
        return
    layout.label(text=f"Texture sets: {len(sets)} · Maps: {count} · {size:.1f} MiB output", translate=False)
    if options.supersample != '1':
        largest = max((t.size for t in sets), default=0)
        samples_mib = (largest * int(options.supersample))**2 * count * 16 / 1024**2
        layout.label(text=f"Largest supersampled tile: {samples_mib:.1f} MiB", translate=False)
    layout.operator("material.check_bake", icon='CHECKMARK')


def draw_projection(layout, options, sets):
    if not options.sources and not options.high:
        layout.prop(options, "use_selected")
    if not options.sources and not options.use_selected:
        layout.prop(options, "high")
    if not options.high and not options.use_selected:
        layout.prop(options, "sources")
    if options.sources or options.high or options.use_selected or options.match == 'NAME':
        layout.prop(options, "match")
        if options.match == 'NAME':
            layout.prop(options, "low_suffix")
            layout.prop(options, "high_suffix")
        for t in sets:
            try:
                names = [s.label for s in sources(t, options)]
                layout.label(text=f"{t.obj.name} → {', '.join(names)}", icon='LINKED', translate=False)
            except ValueError as ex:
                layout.label(text=str(ex), icon='ERROR', translate=False)
        layout.prop(options, "cage")
        if not options.cage:
            layout.prop(options, "extrusion")
            layout.prop(options, "front")
        layout.prop(options, "rear")
        layout.label(text="Ray errors: red misses, green backfaces")
    if options.use_ao or options.use_bent_normal:
        layout.prop(options, "occluders")


class MATERIAL_OT_bake_setup(Operator):
    """Configure and validate mesh maps without leaving the paint workspace"""
    bl_idname = "material.bake_setup"
    bl_label = "Bake Mesh Maps"
    bl_options = {'UNDO'}

    def invoke(self, context, _event):
        return context.window_manager.invoke_props_dialog(self, width=440, confirm_text="Bake Mesh Maps")

    def draw(self, context):
        draw_settings(self.layout, context)

    def execute(self, context):
        try:
            result = bake(context)
        except (ValueError, RuntimeError, MemoryError) as ex:
            self.report({'WARNING'}, str(ex))
            return {'CANCELLED'}
        self.report({'INFO'}, f"Baked {result['maps']} maps, {result['misses']} misses, {result['wrong']} backfaces")
        return {'FINISHED'}


def draw_bake(layout, context):
    layout.operator("material.bake_setup", icon='RENDER_STILL')


_registered = (MaterialBakeSettings, MATERIAL_OT_check_bake, MATERIAL_OT_bake_setup)


def register():
    for cls in _registered:
        bpy.utils.register_class(cls)
    bpy.types.Scene.material_bake = PointerProperty(type=MaterialBakeSettings)


def unregister():
    del bpy.types.Scene.material_bake
    for cls in reversed(_registered):
        bpy.utils.unregister_class(cls)
