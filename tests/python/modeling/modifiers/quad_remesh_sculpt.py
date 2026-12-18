# SPDX-FileCopyrightText: 2026 Blender Authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Quad Remesh input from Sculpt Layers and Multires, and destructive Apply safeguards."""

from math import dist

import bpy


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.ed.undo_push()


def evaluated(obj):
    return obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).data


def geometry(mesh):
    return tuple(tuple(v.co) for v in mesh.vertices), tuple(tuple(p.vertices) for p in mesh.polygons)


def remesher(obj):
    modifier = obj.modifiers.new("Quad Remesh", 'QUAD_REMESH')
    modifier.target_faces = 500
    modifier.symmetry = 'NONE'
    return modifier


def update(obj, modifier):
    original = geometry(obj.data)
    assert obj.mode == 'OBJECT'
    assert bpy.ops.object.quad_remesh_update('EXEC_DEFAULT', modifier=modifier.name) == {'FINISHED'}
    assert geometry(obj.data) == original
    result = evaluated(obj)
    assert len(result.polygons) == modifier.quad_count > 0
    assert all(len(p.vertices) == 4 for p in result.polygons)
    return geometry(result)


def reject_apply(obj, modifier, message, *, as_shape=False):
    apply = bpy.ops.object.modifier_apply_as_shapekey if as_shape else bpy.ops.object.modifier_apply
    name = modifier.name
    original = geometry(obj.data)
    cached = geometry(evaluated(obj))
    try:
        status = apply('EXEC_DEFAULT', modifier=name)
    except RuntimeError as error:
        assert message in str(error), error
    else:
        assert status == {'CANCELLED'}, status
    assert obj.modifiers.get(name) == modifier
    assert geometry(obj.data) == original and geometry(evaluated(obj)) == cached


def test_layers():
    reset()
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=4)
    obj = bpy.context.object
    mesh = obj.data
    modifier = remesher(obj)
    reject_apply(obj, modifier, "Update Quad Remesh")

    height = mesh.attributes.new("Height", 'FLOAT', 'POINT')
    height.data.foreach_set("value", [1.0] * len(mesh.vertices))
    bpy.ops.object.mode_set(mode='SCULPT')
    edit = bpy.ops.sculpt.layer_edit
    assert edit(action='HEIGHT', name="Form", attribute="Height", height_scale=.4) == {'FINISHED'}
    assert edit(action='EDIT', influence=.5) == {'FINISHED'}
    assert edit(action='HEIGHT', name="Hidden", attribute="Height", height_scale=.3) == {'FINISHED'}
    assert edit(action='VISIBILITY') == {'FINISHED'}
    bpy.ops.object.mode_set(mode='OBJECT')

    layers = mesh["_bp_sculpt_layers"].to_dict()
    original = geometry(mesh)
    cached = update(obj, modifier)
    radius = sum(v.co.length for v in evaluated(obj).vertices) / len(cached[0])
    assert abs(radius - 1.2) < .04, radius
    reject_apply(obj, modifier, "Sculpt Layers")
    assert mesh["_bp_sculpt_layers"].to_dict() == layers

    # The triangular sculpt source remains editable, even with a cached result in the stack.
    bpy.ops.object.mode_set(mode='SCULPT')
    assert geometry(evaluated(obj)) == original
    assert edit(action='VISIBILITY') == {'FINISHED'}
    assert min(v.co.length for v in mesh.vertices) > 1.45
    assert geometry(evaluated(obj)) == geometry(mesh)
    bpy.ops.object.mode_set(mode='OBJECT')
    assert geometry(evaluated(obj)) == cached, "A sculpt edit replaced the frozen result"

    # Discard the layer stack explicitly so its protection cannot mask the shape-key checks.
    bpy.ops.object.mode_set(mode='SCULPT')
    assert edit(action='BAKE') == {'FINISHED'}
    bpy.ops.object.mode_set(mode='OBJECT')
    assert "_bp_sculpt_layers" not in mesh
    reject_apply(obj, modifier, "shape key", as_shape=True)
    assert mesh.shape_keys is None
    obj.shape_key_add(name="Basis")
    obj.shape_key_add(name="Expression")
    reject_apply(obj, modifier, "shape keys")
    assert list(mesh.shape_keys.key_blocks.keys()) == ["Basis", "Expression"]
    print("PASS Quad Remesh layer mix, sculpt source and Apply protections", flush=True)


def test_multires():
    reset()
    bpy.ops.mesh.primitive_cube_add()
    obj = bpy.context.object
    multires = obj.modifiers.new("Multires", 'MULTIRES')
    for _ in range(3):
        assert bpy.ops.object.multires_subdivide(modifier=multires.name) == {'FINISHED'}
    multires.levels = 3

    # Reshape the top level independently of Sculpt Layers. A displaced sphere cannot be
    # mistaken for the eight-vertex base cube or an undisplaced subdivision of the cube.
    source = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    target = bpy.data.objects.new("Reshape", bpy.data.meshes.new_from_object(source))
    bpy.context.collection.objects.link(target)
    for vertex in target.data.vertices:
        vertex.co.normalize()
        vertex.co.z += 2.0
    target.data.update()
    bpy.context.view_layer.update()
    target.select_set(True)
    assert bpy.ops.object.multires_reshape(modifier=multires.name) == {'FINISHED'}
    bpy.data.objects.remove(target, do_unlink=True)
    multires.sculpt_levels = 0
    multires.render_levels = 1
    viewport = geometry(evaluated(obj))
    assert len(viewport[1]) == 6 * 4**3 and len(obj.data.vertices) == 8

    modifier = remesher(obj)
    cached = update(obj, modifier)
    z = [p[2] for p in cached[0]]
    assert .9 < min(z) < 1.1 and 2.9 < max(z) < 3.1, (min(z), max(z))
    radius = sum(dist(point, (0, 0, 2)) for point in cached[0]) / len(cached[0])
    assert abs(radius - 1.0) < .04, radius
    reject_apply(obj, modifier, "Multires")
    assert (multires.levels, multires.sculpt_levels, multires.render_levels) == (3, 0, 1)
    modifier.show_viewport = False
    assert geometry(evaluated(obj)) == viewport, "Update or Apply altered Multires displacement"
    print("PASS Quad Remesh displaced Multires viewport and Apply protection", flush=True)


if __name__ == "__main__":
    test_layers()
    test_multires()
