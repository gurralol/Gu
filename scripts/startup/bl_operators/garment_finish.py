# SPDX-License-Identifier: GPL-2.0-or-later

"""Pattern UVs, post-simulation garment finishes and live fitting surfaces."""

import json
from math import ceil, sqrt

import bpy

from .material_workspace import standard_shader


def flat_uv(coords, pattern, index, count, preserve):
    """Use one padded cell per piece, before wrapping, dart contraction or cloth."""
    from .garment import topology
    key = [index, count, *topology(pattern.obj)]
    if preserve and pattern.uv_cache:
        previous, points = json.loads(pattern.uv_cache)
        if previous == key and len(points) == len(coords):
            return points
    cols = ceil(sqrt(count))
    rows = ceil(count / cols)
    x, y = zip(*((co.x * pattern.obj.scale.x, co.z * abs(pattern.obj.scale.z)) for co in coords))
    cx, cy = (max(x) + min(x)) / 2, (max(y) + min(y)) / 2
    scale = .94 / max(cols * (max(x) - min(x)), rows * (max(y) - min(y)), 1e-8)
    u = (index % cols + .5) / cols
    v = 1 - (index // cols + .5) / rows
    return [(u + (a - cx) * scale, v + (b - cy) * scale) for a, b in zip(x, y)]


def remember_uv(g, obj, uv):
    from .garment import topology
    starts = [*obj["_panel_offsets"], len(uv)]
    for i, pattern in enumerate(g.patterns):
        key = [i, len(g.patterns), *topology(pattern.obj)]
        pattern.uv_cache = json.dumps([key, uv[starts[i]:starts[i+1]]], separators=(',', ':'))


def apply_uv(result, info):
    mesh = result.data
    layer = mesh.uv_layers.new(name="Pattern")
    coords = info["uv"]
    for corner, uv in zip(mesh.loops, layer.uv):
        uv.vector = coords[corner.vertex_index]


def nodes_modifier(obj, name):
    tree = bpy.data.node_groups.new(name, 'GeometryNodeTree')
    tree.interface.new_socket(name="Geometry", in_out='INPUT', socket_type='NodeSocketGeometry')
    tree.interface.new_socket(name="Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')
    tree["_garment_generated"] = True
    mod = obj.modifiers.new(name, 'NODES')
    mod.node_group = tree
    return tree


def node(tree, kind, x, y, **properties):
    n = tree.nodes.new(kind)
    n.location = x, y
    for key, value in properties.items():
        setattr(n, key, value)
    return n


def live_form(proxy, body):
    """Read the evaluated skin without copying the character's modifier stack."""
    tree = nodes_modifier(proxy, "Deformed Fitting Surface")
    source = node(tree, 'GeometryNodeObjectInfo', 0, 0, transform_space='RELATIVE')
    source.inputs["Object"].default_value = body
    output = node(tree, 'NodeGroupOutput', 260, 0)
    tree.links.new(source.outputs["Geometry"], output.inputs["Geometry"])


def remove_tree(tree):
    if tree and not tree.users and tree.get("_garment_generated"):
        bpy.data.node_groups.remove(tree)


def mark_edges(g, result):
    from collections import Counter
    from .garment import check_seam, used_edges

    mesh = result.data
    offsets = {p.obj: offset for p, offset in zip(g.patterns, result["_panel_offsets"])}
    seams = set()
    for seam in g.seams:
        check_seam(seam)
        for obj, run in zip((seam.first, seam.second), json.loads(seam.runs)):
            seams.update(used_edges([offsets[obj] + i for i in run]))
    counts = Counter(pair for face in mesh.polygons for pair in face.edge_keys)
    for name in ("garment_seam", "garment_hem"):
        if not mesh.attributes.get(name):
            mesh.attributes.new(name, 'BOOLEAN', 'EDGE')
    if g.stitching:
        rest = mesh.attributes.get("garment_rest") or mesh.attributes.new("garment_rest", 'FLOAT_VECTOR', 'POINT')
        for v, point in zip(mesh.vertices, rest.data):
            point.vector = v.co
    stitch = mesh.attributes["garment_seam"].data
    hem = mesh.attributes["garment_hem"].data
    for e in mesh.edges:
        key = tuple(sorted(e.vertices))
        stitch[e.index].value = key in seams
        hem[e.index].value = counts[key] == 1 and key not in seams
    mesh.update()


def trim_graph(tree, g):
    source = node(tree, 'NodeGroupInput', -200, 320)
    join = node(tree, 'GeometryNodeJoinGeometry', 1380, 320)
    output = node(tree, 'NodeGroupOutput', 1600, 320)
    link = tree.links.new
    link(join.outputs[0], output.inputs[0])
    for hems, y in ((True, 0), (False, -500)):
        if not (g.hem if hems else g.stitching):
            continue
        attr = node(tree, 'GeometryNodeInputNamedAttribute', -200, y, data_type='BOOLEAN')
        attr.inputs["Name"].default_value = "garment_hem" if hems else "garment_seam"
        path = node(tree, 'GeometryNodeMeshToCurve', 20, y)
        link(source.outputs[0], path.inputs['Mesh'])
        link(attr.outputs['Attribute'], path.inputs['Selection'])
        if hems:
            profile = node(tree, 'GeometryNodeCurvePrimitiveCircle', 210, y - 120)
            profile.inputs['Resolution'].default_value = 8
            profile.inputs['Radius'].default_value = g.hem_size / 2
            tube = node(tree, 'GeometryNodeCurveToMesh', 450, y)
            link(path.outputs[0], tube.inputs['Curve'])
            link(profile.outputs[0], tube.inputs['Profile Curve'])
            tube.inputs['Fill Caps'].default_value = True
            geometry = tube.outputs[0]
        else:
            # Count in rest space so stretching a seam cannot add or drop stitches.
            rest = node(tree, 'GeometryNodeInputNamedAttribute', -970, y - 360, data_type='FLOAT_VECTOR')
            rest.inputs['Name'].default_value = "garment_rest"
            flat = node(tree, 'GeometryNodeSetPosition', -760, y - 360)
            link(path.outputs[0], flat.inputs['Geometry'])
            link(rest.outputs['Attribute'], flat.inputs['Position'])
            length = node(tree, 'GeometryNodeSplineLength', -760, y - 640)
            index = node(tree, 'GeometryNodeInputIndex', -760, y - 800)
            lookup = node(tree, 'GeometryNodeSampleIndex', -550, y - 360, domain='CURVE', data_type='FLOAT')
            link(flat.outputs[0], lookup.inputs['Geometry'])
            link(length.outputs['Length'], lookup.inputs['Value'])
            link(index.outputs['Index'], lookup.inputs['Index'])
            count = node(tree, 'ShaderNodeMath', -320, y - 360, operation='DIVIDE')
            link(lookup.outputs[0], count.inputs[0])
            count.inputs[1].default_value = g.pitch
            samples = node(tree, 'GeometryNodeCurveToPoints', 220, y, mode='COUNT')
            link(count.outputs[0], samples.inputs['Count'])
            link(path.outputs[0], samples.inputs['Curve'])
            thread = node(tree, 'GeometryNodeMeshCylinder', 430, y - 170)
            thread.inputs['Vertices'].default_value = 6
            thread.inputs['Radius'].default_value = g.thread_size * .5
            thread.inputs['Depth'].default_value = g.pitch * .64
            instances = node(tree, 'GeometryNodeInstanceOnPoints', 660, y)
            link(samples.outputs['Points'], instances.inputs['Points'])
            link(samples.outputs['Rotation'], instances.inputs['Rotation'])
            link(thread.outputs['Mesh'], instances.inputs['Instance'])
            realize = node(tree, 'GeometryNodeRealizeInstances', 880, y)
            link(instances.outputs[0], realize.inputs[0])
            geometry = realize.outputs[0]
        assign = node(tree, 'GeometryNodeSetMaterial', 1120, y)
        assign.inputs["Material"].default_value = g.trim_material
        link(geometry, assign.inputs['Geometry'])
        link(assign.outputs[0], join.inputs['Geometry'])
    # Multi-input links are prepended. Preserve cloth indices for picking.
    link(source.outputs[0], join.inputs['Geometry'])


def material(name, color):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*color, 1)
    mat.use_nodes = True
    shader = next(n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    shader.inputs['Base Color'].default_value = (*color, 1)
    shader.inputs['Roughness'].default_value = .78
    return mat


def apply_finish(g, obj):
    if not g.material and (g.hem or g.stitching or g.thickness):
        g.material = material(obj.name + " Fabric", g.color)
    if g.material:
        if not obj.data.materials:
            obj.data.materials.append(g.material)
        elif obj.data.materials[0] != g.material:
            obj.data.materials[0] = g.material
    for mod in list(obj.modifiers):
        if mod.type == 'NODES' and mod.node_group and mod.node_group.get('_garment_trim'):
            tree = mod.node_group
            obj.modifiers.remove(mod)
            remove_tree(tree)
        elif mod.type == 'SOLIDIFY' and obj.get('_finish_solidify') == mod.persistent_uid:
            obj.modifiers.remove(mod)
            del obj['_finish_solidify']
    if g.thickness:
        solid = obj.modifiers.new("Garment Thickness", 'SOLIDIFY')
        obj["_finish_solidify"] = solid.persistent_uid
        solid.thickness = g.thickness
        solid.offset = -1
    if g.hem or g.stitching:
        mark_edges(g, obj)
        if not g.trim_material:
            g.trim_material = material(obj.name + " Thread", (.8, .53, .2))
        tree = nodes_modifier(obj, "Hems and Stitches")
        tree["_garment_trim"] = True
        trim_graph(tree, g)


def setup_paint(context, g):
    obj = g.result
    if not obj.data.uv_layers.get("Pattern"):
        raise ValueError("Refit this garment to generate pattern UVs")
    if not g.material:
        g.material = obj.active_material or material(obj.name + " Fabric", g.color)
    mat = g.material
    if not obj.data.materials:
        obj.data.materials.append(mat)
    obj.active_material_index = 0
    if obj.active_material != mat:
        raise ValueError("Use the garment's Principled fabric material")
    obj.data.uv_layers.active = obj.data.uv_layers["Pattern"]
    if not mat.native_paint.version:
        if bpy.ops.paint.native_layer(action='START', resolution=g.resolution) != {'FINISHED'}:
            raise ValueError("Material painting setup failed")
        if standard_shader(mat):
            bpy.ops.paint.native_publish(live=True)
    context.tool_settings.image_paint.mode = 'MATERIAL'
    if mat.native_paint.active_uid:
        mat.native_paint.select(mat.native_paint.active_uid)


def strand_poll(_settings, obj):
    return obj.type == 'CURVES' and any(m.type == 'STRAND' for m in obj.modifiers)


def strand_inputs(scene, garments):
    """Only borrow guides from the default world. Removing the fit restores that membership."""
    guides = {g.hair for g in garments if g.hair}
    layers = [False] * 19 + [True]
    for obj in guides:
        if not strand_poll(None, obj) or obj.name not in scene.objects:
            raise ValueError("Select hair with a Strand modifier in this scene")
        if any(m.object == obj for group in list(scene.physics_groups)[1:] for m in group.members):
            raise ValueError("Choose hair in the default physics group")
        strand = next(m for m in obj.modifiers if m.type == 'STRAND')
        layers = [a or b for a, b in zip(layers, strand.collision_layers)]
    return guides, layers


def cache_locked(group):
    return any(cache.is_baked or cache.is_baking for cache in group.point_cache.point_caches)


def require_unbaked(group):
    if cache_locked(group):
        raise ValueError("Free the garment bake before changing the fit")
