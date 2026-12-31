# SPDX-License-Identifier: GPL-2.0-or-later
"""Build material painting fixtures in background Blender.

Run with --factory-startup -b --python-exit-code 1 -P scenes.py for a temporary
save/reopen test. Append -- <new directory> to keep the six .blend files.
The selected object is the paint target. Dimensions are in decimeters.
"""

from math import atan2, cos, exp, pi, sin
from pathlib import Path
from random import Random
import sys
import tempfile

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

SEED = 7834
STEEL = (.36, .42, .48), .8, .26
BRASS = (.82, .42, .1), .82, .24
COAL = (.022, .034, .042), .25, .48
ENAMEL = (.035, .23, .24), .32, .32
IVORY = (.92, .74, .44), 0, .45


def finish(obj, name, surface, smooth=False):
    obj.name = name
    color, metallic, roughness = surface
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*color, 1)
    mat.metallic = metallic
    mat.roughness = roughness
    inputs = mat.node_tree.nodes["Principled BSDF"].inputs
    inputs["Base Color"].default_value = mat.diffuse_color
    inputs["Metallic"].default_value = metallic
    inputs["Roughness"].default_value = roughness
    obj.data.materials.append(mat)
    if smooth:
        for face in obj.data.polygons:
            face.use_smooth = True
    return obj


def block(name, center, size, surface, bevel=0):
    bpy.ops.mesh.primitive_cube_add(size=1, location=center)
    obj = bpy.context.object
    obj.scale = size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if bevel:
        mod = obj.modifiers.new("Edge radius", 'BEVEL')
        mod.width = bevel
        mod.segments = 4
        bpy.ops.object.modifier_apply(modifier=mod.name)
        # Beveling a cube can collapse the UVs along its old island boundaries.
        bpy.ops.object.mode_set(mode='EDIT')
        bpy.ops.mesh.select_all(action='SELECT')
        bpy.ops.uv.smart_project(island_margin=.02)
        bpy.ops.object.mode_set(mode='OBJECT')
    return finish(obj, name, surface)


def oval(name, center, radii, surface, detailed=False):
    bpy.ops.mesh.primitive_uv_sphere_add(
        segments=96 if detailed else 32, ring_count=64 if detailed else 16, location=center)
    obj = bpy.context.object
    obj.scale = radii  # Deliberately retain nonuniform transforms for baking.
    return finish(obj, name, surface, smooth=True)


def box():
    target = block("Enclosure", (0, 0, 0), (3.4, 1.65, 2.15), ENAMEL, .14)
    block("Gasket", (0, -.825, 0), (3.17, .08, 1.95), COAL, .036)
    block("Lid", (0, -.89, 0), (3.12, .09, 1.9), STEEL, .04)
    for x in (-1.36, 0, 1.36):
        for z in (-.77, .77):
            bpy.ops.mesh.primitive_cylinder_add(vertices=6, radius=.1, depth=.09,
                                               location=(x, -.97, z), rotation=(pi/2, 0, 0))
            bolt = finish(bpy.context.object, "Hex bolt", BRASS)
            for edge in bolt.data.edges:
                edge.use_edge_sharp = True
    for i in range(-2, 3):
        block("Louver", (0, -.97, .21*i), (1.72, .11, .13), COAL, .05)
        block("Lip", (0, -1.02, .21*i+.04), (1.68, .06, .04), STEEL)
    return target


def helmet():
    # The crown tapers into a neck guard at the rear. A longitude seam runs
    # up the back. Keep the pole slightly open for the cap and a nonsingular UV.
    def shell(name, start, end, radius, surface):
        rings, sides = 26, 72
        points = []
        faces = []
        for j in range(rings+1):
            t = start+(end-start)*j/rings
            for i in range(sides):
                u = i*2*pi/sides
                v = t*(1.9+.38*cos(u))
                points.append((-sin(u)*sin(v)*radius, 1.12*cos(u)*sin(v)*radius,
                               1.15*cos(v)*radius))
                if j:
                    a, b = sides*(j-1)+i, sides*(j-1)+(i+1) % sides
                    faces.append((a, a+sides, b+sides, b))
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(points, [], faces)
        uv = mesh.uv_layers.new()
        for face in mesh.polygons:
            j, i = divmod(face.index, sides)
            for loop, (x, y) in zip(face.loop_indices, ((0, 0), (0, 1), (1, 1), (1, 0))):
                uv.data[loop].uv = ((i+x)/sides, 1-(j+y)/rings)
        for edge in mesh.edges:
            edge.use_seam = all(v % sides == 0 for v in edge.vertices)
        obj = bpy.data.objects.new(name, mesh)
        bpy.context.collection.objects.link(obj)
        return finish(obj, name, surface, smooth=True)

    target = shell("Crown", .01, 1, 1, ENAMEL)
    shell("Brass binding", .94, 1.01, 1.015, BRASS)
    shell("Padding", .01, 1.04, .974, COAL)
    oval("Top button", (0, 0, 1.15), (.1, .1, .04), BRASS)
    oval("Visor", (0, -.54, -.08), (.89, .78, .51), ((.014, .047, .084), .72, .15))
    for k in (-1, 1):
        oval("Ear guard", (.91*k, 0, -.22), (.16, .43, .52), COAL)
        oval("Pivot", (1.045*k, 0, -.18), (.045, .18, .18), BRASS)
    return target


def wall():
    # A single indexed mesh makes deliberate UV overlaps testable per material.
    rng = Random(SEED)
    points, faces = [], []
    for j in range(3):
        for i in range(4):
            x, z = i-1.5, j-1
            base = len(points)
            points.extend((x+u, -.1, z+v) for u, v in ((-.48, -.48), (.48, -.48), (.48, .48), (-.48, .48)))
            faces.append(tuple(range(base, base+4)))
    mesh = bpy.data.meshes.new("Tile faces")
    mesh.from_pydata(points, [], faces)
    obj = bpy.data.objects.new("Tiles", mesh)
    bpy.context.collection.objects.link(obj)
    uv = mesh.uv_layers.new()
    for face in mesh.polygons:
        # Stack the last tile on the first. Mirror the second across its own U center.
        j, i = divmod(face.index % 11, 4)
        for loop, (x, y) in zip(face.loop_indices, ((0, 0), (1, 0), (1, 1), (0, 1))):
            uv.data[loop].uv = ((i+(1-x if face.index == 1 else x))/4, (j+y)/3)
    block("Mortar", (0, 0, 0), (4.02, .16, 3.02), ((.31, .26, .21), 0, .9))
    return finish(obj, "Tiles", ((.12, .35, rng.uniform(.38, .48)), 0, .23))


def satchel():
    leather = (.24, .061, .019), 0, .49
    canvas = (.39, .24, .106), 0, .84
    block("Canvas pouch", (0, 0, -.09), (3.25, 1.02, 2.12), canvas, .26)
    target = block("Flap", (0, -.48, .48), (3.16, .28, 1.23), canvas, .135)
    block("Handle", (0, 0, 1.42), (1.54, .23, .21), leather, .1)
    for k in (-1, 1):
        block("Handle loop", (.66*k, 0, 1.14), (.22, .23, .57), leather, .1)
        x = .97*k
        block("Strap", (x, -.615, .09), (.32, .1, 1.93), leather, .048)
        block("Buckle", (x, -.68, -.36), (.43, .073, .33), BRASS, .035)
        block("Tongue", (x, -.719, -.36), (.3, .04, .21), leather)
        oval("Rivet", (x, -.67, .72), (.057, .025, .057), BRASS)
    for i in range(-12, 13):
        if abs(abs(i*.113)-.97) > .21:
            block("Stitch", (i*.113, -.621, .016), (.07, .018, .021), IVORY)
    return target


def creature():
    # Sculpt a newt's brow, muzzle and dorsal folds on a UV sphere. Rotate the
    # sphere's UV split to the rear, and mark edges at the actual discontinuity.
    skin = (.13, .43, .27), 0, .53
    head = oval("Newt", (0, 0, .08), (1.19, .94, .84), skin, True)
    mesh = head.data
    coords = {}
    for loop in mesh.loops:
        coords.setdefault(loop.vertex_index, set()).add(tuple(mesh.uv_layers.active.data[loop.index].uv))
    split = {v for v, uvs in coords.items() if len(uvs) > 1}
    for edge in mesh.edges:
        edge.use_seam = all(v in split for v in edge.vertices)
    direction = sum((mesh.vertices[v].co for v in split), Vector())
    angle = pi/2 - atan2(direction.y, direction.x)
    for vertex in mesh.vertices:
        x, y, z = vertex.co
        x, y = x*cos(angle)-y*sin(angle), x*sin(angle)+y*cos(angle)
        brow = exp(-12*((abs(x)-.53)**2+(z-.54)**2))
        muzzle = exp(-9*(z+.15)**2)*max(0, -y)
        folds = sin(27*x)**2*max(y, 0)**2
        vertex.co = (x*(1+.09*muzzle), y-.16*muzzle+.043*folds, z+.2*brow)
    mesh.update()
    oval("Chest", (0, .19, -.74), (.82, .69, .67), skin)
    oval("Throat", (0, -.16, -.72), (.68, .46, .52), IVORY)
    for k in (-1, 1):
        oval("Eye", (.69*k, -.69, .39), (.23, .17, .24), BRASS)
        oval("Pupil", (.69*k, -.828, .39), (.108, .055, .15), COAL)
        oval("Nostril", (.21*k, -1.043, .033), (.042, .023, .044), COAL)
        for i in range(3):
            oval("Gill", (k*(1.22-.05*i), .1, .34-.32*i), (.456, .16, .133),
                 ((.78, .19, .11), 0, .47)).rotation_euler.y = k*(i-1)*.52
    return head


def missing_uv():
    obj = block("No UV", (0, 0, 0), (2, 2, 2), STEEL)
    obj.data.uv_layers.remove(obj.data.uv_layers.active)
    return obj


def check(scene, target, build):
    assert target.select_get() and target.active_material
    assert scene["seed"] == SEED
    assert bool(target.data.uv_layers.active) == (build != missing_uv)
    if build == wall:
        uv = target.data.uv_layers.active.data
        assert all(uv[i].uv == uv[i+44].uv for i in range(4))
        assert uv[4].uv.x > uv[5].uv.x and uv[0].uv.x < uv[1].uv.x
    elif build == box:
        bolts = [o for o in scene.objects if o.name.startswith("Hex bolt")]
        assert len(bolts) == 6 and all(e.use_edge_sharp for o in bolts for e in o.data.edges)
        assert len(target.data.vertices) > 8
    elif build in (creature, helmet):
        assert sum(e.use_seam for e in target.data.edges) > 20
        if build == creature:
            assert target.scale.x != target.scale.z
    if build != missing_uv:
        mesh = target.data
        uv = mesh.uv_layers.active.data
        for tri in mesh.loop_triangles:
            a, b, c = [uv[i].uv for i in tri.loops]
            assert abs((b-a).cross(c-a)) > 1e-10, (target.name, tri.index)
    for o in scene.objects:
        if o.type == 'MESH':
            for corner in o.bound_box:
                p = world_to_camera_view(scene, scene.camera, o.matrix_world @ Vector(corner))
                assert 0 < p.x < 1 and 0 < p.y < 1, (o.name, p)


def generate(folder, build, width):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene["seed"] = SEED
    scene.unit_settings.scale_length = .1
    scene.render.engine = 'CYCLES'
    scene.cycles.samples = 16
    scene.render.resolution_x = 960
    scene.render.resolution_y = 720
    scene.render.resolution_percentage = 100
    scene.world = bpy.data.worlds.new("Studio")
    scene.world.color = (.32, .32, .32)
    target = build()
    bpy.ops.object.camera_add(location=(4, -12, 3))
    camera = scene.camera = bpy.context.object
    camera.rotation_euler = (-camera.location).to_track_quat('-Z', 'Y').to_euler()
    camera.data.type = 'ORTHO'
    camera.data.ortho_scale = width
    for pos, power in [((-4, -5, 6), 750), ((4, -3, 1), 250), ((2, 3, 4), 550)]:
        bpy.ops.object.light_add(type='AREA', location=pos)
        light = bpy.context.object
        light.rotation_euler = (-Vector(pos)).to_track_quat('-Z', 'Y').to_euler()
        light.data.energy = power
        light.data.size = 4
    bpy.ops.object.select_all(action='DESELECT')
    target.select_set(True)
    bpy.context.view_layer.objects.active = target
    for area in bpy.context.screen.areas:
        if area.type == 'VIEW_3D':
            space = area.spaces.active
            space.region_3d.view_perspective = 'CAMERA'
            space.shading.color_type = 'MATERIAL'
            space.overlay.show_overlays = False
    path = str(folder / (build.__name__ + ".blend"))
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    check(bpy.context.scene, bpy.context.object, build)
    print("PASS", build.__name__)


def main(folder):
    for build, width in [(box, 5), (helmet, 4), (wall, 5.3), (satchel, 5.4), (creature, 5), (missing_uv, 4.5)]:
        generate(folder, build, width)


if __name__ == "__main__":
    if "--" in sys.argv:
        output = Path(sys.argv[sys.argv.index("--")+1]).resolve()
        output.mkdir(parents=True)
        main(output)
    else:
        with tempfile.TemporaryDirectory() as output:
            main(Path(output))
