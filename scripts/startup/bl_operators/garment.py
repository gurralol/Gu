# SPDX-License-Identifier: GPL-2.0-or-later

"""Editable flat panels and seam runs for the existing loose-edge Cloth solver."""

import json
from pathlib import Path
from zlib import crc32

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty, PointerProperty, StringProperty
from bpy.types import Operator, PropertyGroup
from mathutils import Matrix, Vector

from .fascia import make_active
from . import garment_finish, tailoring


class GarmentPattern(PropertyGroup):
    obj: PointerProperty(type=bpy.types.Object)
    elastic: IntProperty(name="Contraction", min=0, max=80, subtype='PERCENTAGE', options=set())
    band_width: FloatProperty(name="Band Width", subtype='DISTANCE', default=.05, min=.001, options=set())
    band: EnumProperty(name="Band", items=(
        ('TOP', "Top", "Waistband"), ('BOTTOM', "Bottom", "Hem"),
        ('LEFT', "Left", "Left edge"), ('RIGHT', "Right", "Right edge or sleeve cuff"),
    ), options=set())
    pin_waist: BoolProperty(name="Pin Waist", options=set(),
                            description="Hold the top center of the waistband on the character")
    wrap_legs: BoolProperty(name="Wrap Legs", options=set())
    rise: FloatProperty(default=.42, min=.05, max=.95, options=set())
    wrap_depth: FloatProperty(options={'HIDDEN'})
    uv_cache: StringProperty(options={'HIDDEN'})
    was_hidden_render: BoolProperty(options={'HIDDEN'})
    side: EnumProperty(name="Placement", items=(
        ('FRONT', "Front", "Place on the character's negative Y side", 0),
        ('BACK', "Back", "Place on the character's positive Y side", 1),
        ('SLEEVE', "Sleeve", "Wrap around the local X axis for fitting", 2),
    ), options=set())


class GarmentSeam(PropertyGroup):
    name: StringProperty(name="Seam", options=set())
    first: PointerProperty(type=bpy.types.Object)
    second: PointerProperty(type=bpy.types.Object)
    # Store vertex indices in edge order. Reject changed topology before using them.
    runs: StringProperty(options={'HIDDEN'})
    topology: StringProperty(options={'HIDDEN'})
    reverse: BoolProperty(name="Reverse", options=set())

    expanded: BoolProperty(options=set())
    style: EnumProperty(name="Stitching", items=(
        ('PLAIN', "Plain", "One row of stitches"),
        ('DOUBLE', "Double", "Also sew the next row inward on a straight quad strip"),
    ), options=set())
    allowance: FloatProperty(name="Allowance", subtype='DISTANCE', min=0, soft_max=.05, options=set())
    closure: EnumProperty(name="Closure", items=(
        ('SEWN', "Sewn", "Permanent seam"), ('ZIP', "Zipper", "Close progressively from the first end"),
        ('BUTTONS', "Buttons", "Spaced attachment points"), ('SNAPS', "Snaps", "Spaced press studs"),
    ), options=set())
    spacing: IntProperty(name="Every N Edges", min=1, default=4, options=set())
    closed: FloatProperty(name="Closed", subtype='FACTOR', default=1, min=0, max=1, options=set())

    def pairs(self):
        return tailoring.pairs(self)


def topology(obj):
    from array import array
    mesh = obj.data
    indices = array('i', [0]) * len(mesh.loops)
    mesh.loops.foreach_get("vertex_index", indices)
    return (len(mesh.vertices), len(mesh.edges), len(mesh.polygons), crc32(indices))


def seam_key(a, b):
    return repr((topology(a), topology(b)))


def check_seam(seam):
    if not seam.first or not seam.second or seam.topology != seam_key(seam.first, seam.second):
        raise ValueError(f"{seam.name}: pattern topology changed. Remove and pair this seam again")


def used_edges(run):
    return {tuple(sorted(pair)) for pair in zip(run, run[1:])}


def pair_edges(settings, name, a, b, first, second):
    if len(first) != len(second) and not settings.gather:
        raise ValueError(f"Match edge counts before sewing ({len(first)-1} and {len(second)-1})")
    for seam in settings.seams:
        runs = json.loads(seam.runs)
        for obj, run in zip((seam.first, seam.second), runs):
            new = first if obj == a else second if obj == b else ()
            if used_edges(run) & used_edges(new):
                raise ValueError(f"Edge already used by {seam.name}")
    seam = settings.seams.add()
    seam.name = name
    seam.first, seam.second = a, b
    seam.runs = json.dumps([first, second])
    seam.topology = seam_key(a, b)
    settings.show_stitches = True
    return seam


def selected_run(obj):
    import bmesh

    mesh = bmesh.from_edit_mesh(obj.data)
    mesh.verts.index_update()
    neighbors = {}
    for edge in mesh.edges:
        if not edge.select or edge.hide:
            continue
        if not edge.is_boundary:
            raise ValueError("Select only outer boundary edges")
        a, b = (vert.index for vert in edge.verts)
        neighbors.setdefault(a, []).append(b)
        neighbors.setdefault(b, []).append(a)
    if not neighbors:
        return None
    ends = [i for i, adj in neighbors.items() if len(adj) == 1]
    if len(ends) != 2 or any(len(adj) > 2 for adj in neighbors.values()):
        raise ValueError("Select one continuous open edge run per panel")
    run = [min(ends)]
    while True:
        more = [i for i in neighbors[run[-1]] if len(run) == 1 or i != run[-2]]
        if not more:
            break
        run.append(more[0])
    if len(run) != len(neighbors):
        raise ValueError("Disconnected edge selection")
    return run


def patterns(context, settings):
    result = []
    for pattern in settings.patterns:
        obj = pattern.obj
        if not obj or obj.type != 'MESH' or obj.name not in context.view_layer.objects:
            raise ValueError("Restore missing pattern meshes in the view layer or remove their entries")
        result.append(obj)
    if not result:
        raise ValueError("Add a pattern first")
    return result


def target_body(settings):
    character = settings.character
    body = character.character.body if character else None
    if not body:
        raise ValueError("Assign a Character Setup with a Body Sculpt")
    rig = body.blendphys_setup
    if rig.generated and not rig.editing:
        if not rig.skin:
            raise ValueError("Restore the character's missing skin")
        return rig.skin
    return body


def new_mesh(context, name, vertices, edges, faces):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, edges, faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    context.scene.collection.objects.link(obj)
    return obj


def add_panel(context, tool, side, shirt=False):
    settings = tool.garment
    width, length = settings.width, settings.length
    nx, nz = settings.columns, settings.rows
    vertices, faces = [], []
    for j in range(nz + 1):
        v = j / nz
        for i in range(nx + 1):
            u = 2 * i / nx - 1
            x, z = u * width / 2, (v - .5) * length
            if shirt:
                # Pull the top side edges inward and scoop the neckline. The grid
                # stays connected and shoulder and side runs keep matching counts.
                arm = max(0, (v - .6) / .4)
                x *= 1 - .27 * (1 - (1 - arm) ** 3)
                neck = max(0, 1 - (u / .5) ** 2)
                drop = (.16 if side == 'FRONT' else .055) * neck + .045 * max(0, abs(u) - .5)
                z -= length * drop * v ** 3
            vertices.append((x, 0, z))
            if i and j:
                k = len(vertices) - 1
                face = (k - nx - 2, k - nx - 1, k, k - 1)
                faces.append(face if side == 'FRONT' else face[::-1])
    obj = new_mesh(context, tool.name + " " + side.title(), vertices, [], faces)
    index = len(settings.patterns)
    obj.location = context.scene.cursor.location + Vector(((index + 1) * width * 1.15, 0, 0))
    p = settings.patterns.add()
    p.side, p.obj = side, obj
    make_active(context, obj)
    return obj


def shirt_panels(context, tool):
    settings = tool.garment
    if settings.patterns:
        raise ValueError("Start a sleeveless shirt in an empty garment")
    front = add_panel(context, tool, 'FRONT', True)
    back = add_panel(context, tool, 'BACK', True)
    nx, nz = settings.columns, settings.rows
    top = nz * (nx + 1)
    for label, x, start in (("Left", 0, 0), ("Right", nx, nx - nx // 4)):
        side = [j * (nx + 1) + x for j in range(round(.6 * nz) + 1)]
        shoulder = list(range(top + start, top + start + nx // 4 + 1))
        pair_edges(settings, label + " side", front, back, side, side)
        pair_edges(settings, label + " shoulder", front, back, shoulder, shoulder)
    settings.show_stitches = False


def edit_patterns(context, settings, index):
    objects = patterns(context, settings)
    if index >= len(objects):
        raise ValueError("Pattern no longer exists")
    selected = objects if index < 0 else [objects[index]]
    for obj in selected:
        obj.hide_set(False)
        if not obj.visible_get() or obj.hide_select or not obj.is_editable:
            raise ValueError(f"Make {obj.name} visible, selectable and editable")
    make_active(context, selected[0])
    for obj in selected:
        obj.select_set(True)
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_mode(type='EDGE')
    bpy.ops.mesh.select_all(action='DESELECT')


def sew_selection(context, settings):
    selected = []
    for obj in patterns(context, settings):
        if obj.mode == 'EDIT':
            run = selected_run(obj)
            if run:
                selected.append((obj, run))
    if len(selected) != 2:
        raise ValueError("Select a boundary edge or chain on each of two panels")
    (a, first), (b, second) = selected
    if len(first) != len(second) and not settings.gather:
        raise ValueError(f"Match edge counts before sewing ({len(first)-1} and {len(second)-1})")
    bpy.ops.object.mode_set(mode='OBJECT')

    def distance(i, j):
        return (a.matrix_world @ a.data.vertices[i].co - b.matrix_world @ b.data.vertices[j].co).length

    if distance(first[0], second[-1]) + distance(first[-1], second[0]) < (
            distance(first[0], second[0]) + distance(first[-1], second[-1])):
        second.reverse()
    pair_edges(settings, f"Seam {len(settings.seams)+1}", a, b, first, second)
    settings.show_seams = True


def arrange(context, settings):
    objects = patterns(context, settings)
    body = target_body(settings).evaluated_get(context.evaluated_depsgraph_get())
    if not body.data.polygons or body.original in objects:
        raise ValueError("Use a separate body mesh with faces")
    if any(not obj.data.vertices or not obj.is_editable for obj in objects):
        raise ValueError("Use editable panels with vertices")
    # Use the body's local axes without inheriting non-uniform object scale.
    basis = body.matrix_world.to_quaternion().to_matrix().to_4x4()
    local = basis.inverted() @ body.matrix_world
    corners = [local @ Vector(co) for co in body.bound_box]
    lo, hi = (Vector(fn(axis) for axis in zip(*corners)) for fn in (min, max))
    center = (lo + hi) / 2
    for p, obj in zip(settings.patterns, objects):
        scale = (obj.scale.x, abs(obj.scale.y), abs(obj.scale.z))
        top = max(v.co.z * scale[2] for v in obj.data.vertices)
        y = lo.y - settings.clearance if p.side == 'FRONT' else hi.y + settings.clearance
        p.wrap_depth = abs(y - center.y) / max(scale[1], 1e-6)
        shoulder = lo.z + settings.shoulder_height * (hi.z - lo.z)
        position = (center.x, y, shoulder - top)
        if p.side == 'SLEEVE':
            from .pattern_design import dimensions
            from math import tau
            torso = next((panel.obj for panel in settings.patterns if panel.side == 'BACK'), None)
            offset = dimensions(torso)[0] * .365 if torso else (hi.x - lo.x) / 2
            position = (center.x + (offset if obj.scale.x > 0 else -offset),
                        center.y, shoulder - dimensions(obj)[1] / tau)
        obj.matrix_world = basis @ Matrix.Translation(position) @ Matrix.Diagonal((*scale, 1.0))
        obj.hide_set(False)
    settings.show_stitches = True
    make_active(context, objects[0])


def redraw_views(_settings, context):
    for window in context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == "VIEW_3D":
                area.tag_redraw()


def draw_fitted_piece(context, settings):
    from collections import Counter
    import gpu
    from gpu_extras.batch import batch_for_shader

    result = settings.result
    index = settings.preview_piece
    if index < 0 or result != context.view_layer.objects.active or not result.visible_get():
        return
    sizes = result.get("_pattern_faces", ())
    if index >= len(sizes) or sum(sizes) != len(result.data.polygons):
        return
    evaluated = result.evaluated_get(context.evaluated_depsgraph_get())
    mesh = evaluated.data
    if len(mesh.vertices) < len(result.data.vertices):
        return
    start = sum(sizes[:index])
    edges = Counter(edge for i in range(start, start + sizes[index])
                    for edge in result.data.polygons[i].edge_keys)
    points = [evaluated.matrix_world @ mesh.vertices[i].co
              for pair, n in edges.items() if n == 1 for i in pair]
    if points:
        shader = gpu.shader.from_builtin('UNIFORM_COLOR')
        batch = batch_for_shader(shader, 'LINES', {"pos": points})
        shader.bind()
        shader.uniform_float("color", (.15, .75, 1, 1))
        batch.draw(shader)


def draw_stitches():
    import gpu
    from gpu_extras.batch import batch_for_shader

    context = bpy.context
    if context.mode != 'OBJECT' or not context.space_data.overlay.show_overlays:
        return
    points = []
    for tool in context.scene.blendphys_tools:
        if tool.kind != 'GARMENT':
            continue
        if tool.garment.result:
            draw_fitted_piece(context, tool.garment)
            if any(s.closure != 'SEWN' for s in tool.garment.seams):
                tailoring.draw_closures(context, tool.garment)
            continue
        if not tool.garment.show_stitches:
            continue
        for seam in tool.garment.seams:
            a, b = seam.first, seam.second
            if not a or not b or not a.visible_get() or not b.visible_get():
                continue
            for i, j in seam.pairs():
                if 0 <= i < len(a.data.vertices) and 0 <= j < len(b.data.vertices):
                    points.extend((a.matrix_world @ a.data.vertices[i].co, b.matrix_world @ b.data.vertices[j].co))
    if points:
        shader = gpu.shader.from_builtin('UNIFORM_COLOR')
        batch = batch_for_shader(shader, 'LINES', {"pos": points})
        shader.bind()
        shader.uniform_float("color", (1.0, .45, .08, 1.0))
        batch.draw(shader)


def cloth_geometry(objects, settings, info=None):
    from .pattern_design import shape_panel, sleeve_position
    if len(objects) != len(settings.patterns):
        raise ValueError("Restore all pattern pieces first")
    if not settings.seams:
        raise ValueError("Sew at least one pair of edges before simulating")
    offsets, vertices, faces, stitches = {}, [], [], set()
    bands, sizes, pins, uv = {}, [], [], []
    for pattern, obj in zip(settings.patterns, objects):
        mesh = obj.data
        if not mesh.polygons or any(p.area < 1e-12 for p in mesh.polygons):
            raise ValueError(f"{obj.name}: remove empty or collapsed faces")
        if obj.modifiers or mesh.shape_keys:
            raise ValueError(f"{obj.name}: use an editable flat mesh without modifiers or shape keys")
        if any(abs(v.co.y) > 1e-5 for v in mesh.vertices):
            raise ValueError(f"{obj.name}: flatten the pattern along local Y")
        offset = len(vertices)
        offsets[obj] = offset
        coords, polygons, darts = shape_panel(obj)
        flat = [v.co.copy() for v in mesh.vertices]
        flat.extend(coords[len(flat):])
        tailoring.elastic(pattern, offset, bands)
        if pattern.pin_waist:
            high = max(v.co.z for v in mesh.vertices)
            top = [v for v in mesh.vertices if v.co.z > high - 1e-5]
            pins.extend(offset + v.index for v in sorted(top, key=lambda v: abs(v.co.x))[:3])
        tailoring.allowances(settings, obj, coords, polygons)
        flat.extend(coords[len(flat):])
        if info is not None:
            uv.extend(garment_finish.flat_uv(flat, pattern, len(sizes), len(objects), settings.preserve_uv))
        sizes.append(len(polygons))
        if pattern.side == 'SLEEVE':
            sleeve_position(obj, coords)
        elif pattern.wrap_legs:
            tailoring.wrap_trousers(pattern, coords)
        elif settings.wrap_torso and pattern.wrap_depth:
            from .pattern_design import bounds
            torso = next((p.obj for p in settings.patterns if p.side == 'BACK'), obj)
            xmin, _, xmax, _ = bounds(torso)
            tailoring.wrap_torso(pattern, coords, xmax - xmin)
        vertices.extend(obj.matrix_world @ co for co in coords)
        faces.extend(tuple(offset + i for i in poly) for poly in polygons)
        stitches.update((offset + min(i, j), offset + max(i, j)) for i, j in darts)
    if info is not None:
        info.update(uv=uv, pins=pins, offsets=offsets, bands=bands, sizes=sizes, darts=stitches.copy())
    stitches.update(tailoring.stitches(settings, offsets))
    return vertices, sorted(stitches), faces


def remove_mesh_object(obj):
    mesh = obj.data
    trees = [m.node_group for m in obj.modifiers if m.type == 'NODES' and m.node_group]
    bpy.data.objects.remove(obj, do_unlink=True)
    for tree in trees:
        garment_finish.remove_tree(tree)
    if not mesh.users:
        bpy.data.meshes.remove(mesh)


def simulate(context, tool, batch=None):
    scene = context.scene
    settings = tool.garment
    objects = patterns(context, settings)
    body = target_body(settings)
    if body in objects or body.name not in context.view_layer.objects:
        raise ValueError("Use a separate body mesh in this view layer")
    if garment_finish.cache_locked(scene.physics_groups[0]):
        raise ValueError("Free the default physics group bakes before fitting")
    start = scene.physics_groups[0].effective_frame_start
    if start >= scene.physics_groups[0].effective_frame_end:
        raise ValueError("Extend the physics frame range before fitting")
    if context.screen and context.screen.is_animation_playing:
        raise ValueError("Stop playback before starting a fitting")
    base = tailoring.FABRICS[settings.fabric][0] if settings.fabric in tailoring.FABRICS else settings.fabric.title()
    preset = Path(bpy.utils.system_resource('SCRIPTS')) / 'presets' / 'cloth' / (base + '.py')
    if not preset.is_file():
        raise ValueError("Cloth preset not installed")
    guides, layers = batch["strands"] if batch else garment_finish.strand_inputs(scene, [settings])
    previous = scene.frame_current
    result = group = colliders = proxy = None
    try:
        scene.frame_set(start)
        info = {}
        vertices, stitches, faces = cloth_geometry(objects, settings, info)
        graph = context.evaluated_depsgraph_get()
        evaluated = body.evaluated_get(graph)
        if not evaluated.data.polygons:
            raise ValueError("The fitting body needs faces")
        # Outfit pieces share one collision form and one physics group.
        if batch and "group" in batch:
            group, colliders, proxy = batch["group"], batch["colliders"], batch["form"]
        else:
            colliders = bpy.data.collections.new(tool.name + " Fit")
            scene.collection.children.link(colliders)
            mesh = bpy.data.meshes.new_from_object(evaluated, depsgraph=graph)
            proxy = bpy.data.objects.new(tool.name + " Form", mesh)
            proxy.matrix_world = evaluated.matrix_world
            colliders.objects.link(proxy)
            proxy.hide_render = True
            proxy.display_type = 'WIRE'
            proxy.hide_select = True
            if settings.follow_deformation or (batch and batch.get("live")):
                garment_finish.live_form(proxy, body)
            collision = proxy.modifiers.new("Fit", 'COLLISION')
            collision.collision_layers = layers
            proxy.hide_set(True)
            proxy.collision.thickness_outer = .002
            if batch is not None:
                follow = proxy.constraints.new('COPY_TRANSFORMS')
                follow.target = body
            group = scene.physics_groups.new(tool.name if batch is None else "Outfit")
            group.effective_colliders = colliders
            for guide in guides:
                group.assign(guide)
            for item in (proxy, colliders):
                item["_blendphys_fitting"] = tool.uid
        result = new_mesh(context, tool.name, vertices, stitches, faces)
        garment_finish.apply_uv(result, info)
        result["_fitting_topology"] = repr(topology(result))
        result["_panel_offsets"] = list(info["offsets"].values())
        result["_pattern_faces"] = info["sizes"]
        result["_blendphys_fitting"] = tool.uid
        if info["pins"] and (batch is not None or settings.follow_deformation):
            result.parent = body
            result.matrix_parent_inverse = body.matrix_world.inverted()
        group.assign(result)
        cloth = result.modifiers.new("Cloth", 'CLOTH')
        with context.temp_override(object=result, active_object=result, cloth=cloth):
            bpy.ops.script.execute_preset(filepath=str(preset), menu_idname="CLOTH_PT_presets")
        tailoring.configure(cloth, settings, info["bands"])
        if info["pins"]:
            anchor = result.vertex_groups.new(name="Waistband")
            anchor.add(info["pins"], 1.0, 'REPLACE')
            cloth.settings.vertex_group_mass = anchor.name
        cloth.collision_layers = next(m for m in proxy.modifiers if m.type == 'COLLISION').collision_layers[:]
        cloth.settings.use_sewing_springs = True
        cloth.settings.sewing_tightness = 1.0
        cloth.settings.sewing_force_max = settings.force
        cloth.collision_settings.use_collision = True
        cloth.collision_settings.distance_min = settings.contact_gap
        cloth.settings.air_damping = settings.air_damping
        cloth.collision_settings.collision_quality = 3
        result.color = (*settings.color, 1)
        for poly in result.data.polygons:
            poly.use_smooth = True
        garment_finish.apply_finish(settings, result)
        if batch is None:
            play_fit(context, start, min(start + settings.frames, group.effective_frame_end))
        else:
            batch.update(group=group, form=proxy, colliders=colliders)
    except Exception:
        if result:
            remove_mesh_object(result)
        if not batch or "group" not in batch:
            if group:
                scene.physics_groups.remove(group)
            if proxy:
                remove_mesh_object(proxy)
            if colliders:
                bpy.data.collections.remove(colliders)
        scene.frame_set(previous)
        raise
    garment_finish.remember_uv(settings, result, info["uv"])
    settings.preview_piece = -1
    settings.result = result
    settings.form = proxy
    settings.colliders = colliders
    for pattern, obj in zip(settings.patterns, objects):
        pattern.was_hidden_render = obj.hide_render
        obj.hide_render = True
        obj.hide_set(True)
    make_active(context, result)


def play_fit(context, start, end):
    for frame in range(start, end + 1):
        context.scene.frame_set(frame)
        context.evaluated_depsgraph_get()


def outfit(scene, settings):
    return sorted((t for t in scene.blendphys_tools if t.kind == 'GARMENT' and
                   t.garment.character_uid == settings.character_uid and t.garment.in_outfit),
                  key=lambda t: t.garment.layer)


def simulate_outfit(context, tool):
    settings = tool.garment
    target_body(settings)
    tools = outfit(context.scene, settings)
    if not settings.in_outfit or len(tools) < 2:
        raise ValueError("Include at least two garments on this character")
    for item in tools:
        g = item.garment
        if g.result or g.colliders or g.form:
            raise ValueError("Return all outfit pieces to patterns first")
        cloth_geometry(patterns(context, g), g)
    previous = context.scene.frame_current
    batch = {"live": any(item.garment.follow_deformation for item in tools),
             "strands": garment_finish.strand_inputs(context.scene, [item.garment for item in tools])}
    try:
        for item in tools:
            simulate(context, item, batch)
        group = batch["group"]
        start = group.effective_frame_start
        end = min(start + max(t.garment.frames for t in tools), group.effective_frame_end)
        play_fit(context, start, end)
    except Exception:
        if tools[0].garment.colliders:
            reset_fit(context, tools[0])
        context.scene.frame_set(previous)
        raise


def fitted_tools(scene, tool):
    collection = tool.garment.colliders
    if not collection:
        return [tool]
    return [t for t in scene.blendphys_tools if t.kind == 'GARMENT' and t.garment.colliders == collection]


def reset_fit(context, tool):
    scene = context.scene
    tools = fitted_tools(scene, tool)
    settings = tool.garment
    results = [t.garment.result for t in tools if t.garment.result]
    for t in tools:
        result = t.garment.result
        if result and result.get("_blendphys_fitting") != t.uid:
            raise ValueError("This fitting belongs to another garment")
    for item in (settings.form, settings.colliders):
        if item and item.get("_blendphys_fitting") not in {t.uid for t in tools}:
            raise ValueError("This fitting belongs to another garment")
    for obj in [*results, settings.form]:
        if obj and (obj.type != 'MESH' or tuple(obj.users_scene) != (scene,)):
            raise ValueError("The fitting mesh must belong only to this scene")
    group = next((g for g in scene.physics_groups if settings.colliders and
                  g.override_colliders and g.colliders == settings.colliders), None)
    if group:
        garment_finish.require_unbaked(group)
        if garment_finish.cache_locked(scene.physics_groups[0]):
            raise ValueError("Free the default physics group bakes before resetting")
        guides = {t.garment.hair for t in tools if t.garment.hair}
        if any(member.object and member.object not in results and member.object not in guides
               for member in group.members):
            raise ValueError("Move other objects out of the garment group before resetting")
        start = group.effective_frame_start
        scene.physics_groups.remove(group)
    for result in results:
        remove_mesh_object(result)
    if settings.form:
        remove_mesh_object(settings.form)
    if settings.colliders and not settings.colliders.objects and not settings.colliders.children:
        bpy.data.collections.remove(settings.colliders)
    if group is not None:
        scene.frame_set(start)
    for t in tools:
        g = t.garment
        g.result = g.form = g.colliders = None
        for pattern in g.patterns:
            if pattern.obj:
                pattern.obj.hide_render = pattern.was_hidden_render
            if pattern.obj and pattern.obj.name in context.view_layer.objects:
                pattern.obj.hide_set(False)
                make_active(context, pattern.obj)


def copy_garment(context, source, target):
    for key in ("character_uid", "fabric", "width", "length", "columns", "rows", "clearance",
                "shoulder_height", "force", "frames", "weight_scale", "stiffness", "bend", "color", "gather",
                "layer", "in_outfit", "wrap_torso", "air_damping", "contact_gap", "thickness",
                "hem", "hem_size", "stitching", "pitch", "thread_size", "follow_deformation", "resolution",
                "material", "trim_material", "preserve_uv", "hair"):
        setattr(target, key, getattr(source, key))
    copies, meshes = {}, {}
    for pattern in source.patterns:
        new = target.patterns.add()
        for key in ("side", "band", "band_width", "elastic", "wrap_legs", "wrap_depth", "pin_waist", "rise", "uv_cache"):
            setattr(new, key, getattr(pattern, key))
        if pattern.obj:
            obj = pattern.obj.copy()
            if pattern.obj.data not in meshes:
                meshes[pattern.obj.data] = pattern.obj.data.copy()
            obj.data = meshes[pattern.obj.data]
            if source.result or source.form or source.colliders:
                obj.hide_render = pattern.was_hidden_render
            context.scene.collection.objects.link(obj)
            obj.hide_set(False)
            copies[pattern.obj] = obj
            new.obj = obj
    for seam in source.seams:
        new = target.seams.add()
        new.first = copies.get(seam.first)
        new.second = copies.get(seam.second)
        for key in ("name", "runs", "topology", "reverse", "style", "allowance", "closure", "spacing", "closed"):
            setattr(new, key, getattr(seam, key))


ACTIONS = (
    ('ADD', "Add Rectangle", "Create a flat grid at the pattern dimensions"),
    ('JACKET', "Jacket", "Split front, linked sleeves and a zipper"),
    ('TROUSERS', "Trousers", "Two trouser panels with an elastic waistband"),
    ('SLEEVED', "Short Sleeve Shirt", "Create curved panels, linked sleeves and waist darts"),
    ('SHIRT', "Sleeveless Shirt", "Create shaped front and back panels with four editable seams"),
    ('EDIT', "Edit Pattern", "Use mesh editing tools in the local XZ plane"),
    ('FINISH', "Finish Editing", "Return to Object Mode"),
    ('UNLINK', "Remove Pattern", "Unlink this panel and its seams, keeping the mesh object"),
    ('SELECT', "Select Pattern", "Move or rotate the pattern in the viewport"),
    ('SEW', "Sew Selected Edges", "Pair boundary runs and preview stitches"),
    ('REVERSE', "Reverse Seam", "Reverse pairing direction and preview the stitches"),
    ('REMOVE', "Remove Seam", "Remove these stitches without changing the panels"),
    ('ARRANGE', "Arrange on Character", "Place panels on either side of the body, facing local negative Y"),
    ('FINISHING', "Update Finish", "Build thickness, hems and stitching after Cloth"),
    ('END_PAINT', "Finish Painting", "Return to Object Mode"),
    ('PAINT', "Material Painting", "Open the fabric paint stack on the fitted garment"),
    ('FASTEN', "Set Closure", "Change attachment points and replay the fitting"),
    ('OUTFIT', "Simulate Outfit", "Fit all included pieces on this character together"),
    ('SIMULATE', "Simulate Garment", "Sew and drape a separate mesh from the simulation start frame"),
    ('RESET', "Return to Patterns", "Discard this fitting and reveal the editable patterns"),
    ('RESULT', "Select Garment", "Select the simulated garment"),
)


class SCENE_OT_garment_edit(Operator):
    bl_idname = "scene.garment_edit"
    bl_label = "Edit Garment"
    bl_options = {'UNDO', 'INTERNAL'}

    tool_uid: StringProperty()
    action: EnumProperty(items=ACTIONS)
    index: IntProperty(default=-1)
    amount: FloatProperty(min=0, max=1)

    @classmethod
    def register(cls):
        if not bpy.app.background:
            cls._overlay = bpy.types.SpaceView3D.draw_handler_add(draw_stitches, (), 'WINDOW', 'POST_VIEW')

    @classmethod
    def unregister(cls):
        if hasattr(cls, "_overlay"):
            bpy.types.SpaceView3D.draw_handler_remove(cls._overlay, 'WINDOW')
            del cls._overlay

    @classmethod
    def description(cls, _context, properties):
        return properties.bl_rna.properties["action"].enum_items[properties.action].description

    def invoke(self, context, event):
        if self.action == 'RESET':
            return context.window_manager.invoke_confirm(
                self, event, title="Discard the fitting and all shared layers?", confirm_text="Return to Patterns",
                message="The generated cloth and its edits will be removed. Flat patterns and seams are kept.")
        return self.execute(context)

    def execute(self, context):
        tool = next((t for t in context.scene.blendphys_tools
                     if t.kind == 'GARMENT' and t.uid == self.tool_uid), None)
        if not tool or not context.scene.is_editable:
            return {'CANCELLED'}
        settings, action, index = tool.garment, self.action, self.index
        try:
            if action in {'UNLINK', 'SELECT', 'REMOVE', 'REVERSE'} and index < 0:
                return {'CANCELLED'}
            fitted = settings.result or settings.form or settings.colliders
            if fitted and action not in {'RESET', 'RESULT', 'FASTEN', 'FINISHING', 'PAINT', 'END_PAINT'}:
                raise ValueError("Return to patterns before editing this garment")
            if action in {'SEW', 'FINISH'}:
                if context.mode != 'EDIT_MESH':
                    return {'CANCELLED'}
                if action == 'SEW':
                    sew_selection(context, settings)
                else:
                    bpy.ops.object.mode_set(mode='OBJECT')
            elif action == 'END_PAINT' and context.mode == 'PAINT_TEXTURE' and context.object == settings.result:
                bpy.ops.object.mode_set(mode='OBJECT')
            elif context.mode != 'OBJECT':
                raise ValueError("Return to Object Mode")
            elif action == 'RESET':
                if not fitted:
                    return {'CANCELLED'}
                reset_fit(context, tool)
            elif action == 'END_PAINT':
                return {'CANCELLED'}
            elif action in {'FINISHING', 'PAINT'}:
                if not settings.result:
                    return {'CANCELLED'}
                if action == 'FINISHING':
                    garment_finish.apply_finish(settings, settings.result)
                else:
                    make_active(context, settings.result)
                    garment_finish.setup_paint(context, settings)
                    bpy.ops.object.mode_set(mode='TEXTURE_PAINT')
            elif action == 'FASTEN':
                if index < 0:
                    return {'CANCELLED'}
                tailoring.refasten(context, settings, index, self.amount)
            elif action == 'RESULT':
                if not settings.result:
                    return {'CANCELLED'}
                make_active(context, settings.result)
            elif action == 'ADD':
                add_panel(context, tool, 'BACK' if len(settings.patterns) % 2 else 'FRONT')
            elif action == 'JACKET':
                tailoring.jacket(context, tool)
            elif action == 'TROUSERS':
                tailoring.trousers(context, tool)
            elif action == 'SLEEVED':
                from .pattern_design import add_sleeves
                add_sleeves(context, tool)
            elif action == 'SHIRT':
                shirt_panels(context, tool)
            elif action == 'EDIT':
                edit_patterns(context, settings, index)
            elif action == 'SELECT':
                make_active(context, patterns(context, settings)[index])
            elif action == 'UNLINK':
                obj = settings.patterns[index].obj
                for i in reversed(range(len(settings.seams))):
                    seam = settings.seams[i]
                    if obj in (seam.first, seam.second):
                        settings.seams.remove(i)
                settings.patterns.remove(index)
            elif action == 'REVERSE':
                seam = settings.seams[index]
                seam.reverse = not seam.reverse
                settings.show_stitches = True
            elif action == 'REMOVE':
                settings.seams.remove(index)
            elif action == 'ARRANGE':
                arrange(context, settings)
            elif action == 'OUTFIT':
                simulate_outfit(context, tool)
            elif action == 'SIMULATE':
                simulate(context, tool)
        except (ValueError, RuntimeError, IndexError) as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        for area in context.screen.areas:
            if area.type in {'VIEW_3D', 'TOOLS', 'PATTERN'}:
                area.tag_redraw()
        return {'FINISHED'}


classes = (GarmentPattern, GarmentSeam, SCENE_OT_garment_edit)
