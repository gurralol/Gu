# SPDX-License-Identifier: GPL-2.0-or-later
"""Fixed local asset review stages, run in a disposable factory Blender session."""
from math import cos, pi, sin
from pathlib import Path
import sys
import tempfile

import bpy
from mathutils import Vector

STAGES = ('surface', 'wear', 'textile', 'brush', 'mask', 'lighting')
SEED = 8173


def stroke_samples(samples=128):
    """Two one-second reference strokes from left to right with matching timestamps."""
    for row in (0, 1):
        for i in range(samples):
            t = i/(samples-1)
            pressure = .08 + .92*sin(pi*t)**1.5 if row else 1.
            yield row, t, (.12+.76*t, .67-.34*row), pressure


def material(name, rgb, rough=.35, metal=0.):
    mat = bpy.data.materials.new(name)
    shader = mat.node_tree.nodes['Principled BSDF']
    mat.diffuse_color = (*rgb, 1.)
    shader.inputs['Base Color'].default_value = mat.diffuse_color
    shader.inputs['Metallic'].default_value = metal
    shader.inputs['Roughness'].default_value = rough
    return mat


def assign(name, mat, *, smooth=False):
    obj = bpy.context.object
    obj.name = name
    obj.data.materials.append(mat)
    if smooth:
        bpy.ops.object.shade_smooth()
    return obj


def sphere(name, x, r, mat):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=r, segments=64, ring_count=32, location=(x, 0, 0))
    return assign(name, mat, smooth=True)


def sheet(name, mat, *, cloth=False, x=0., size=2.):
    count = 80 if cloth else 1
    verts, faces, uv = [], [], []
    for j in range(count+1):
        for i in range(count+1):
            u, v = i/count, j/count
            depth = 0.
            if cloth:
                phase = (u+.065*sin(v*4+u*3))*pi
                depth = .205*cos(5*phase)*(.9+.12*cos(3*v)) + .05*sin(11*phase)
            verts.append((x+(u-.5)*size, depth, (v-.5)*size))
            uv.append((u, v))
            if i and j:
                a = len(verts)-1
                faces.append((a-count-2, a-count-1, a, a-1))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    layer = mesh.uv_layers.new()
    for loop in mesh.loops:
        layer.data[loop.index].uv = uv[loop.vertex_index]
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    return assign(name, mat, smooth=cloth)


def hard_surface(mat, *, recess=False):
    bpy.ops.mesh.primitive_cube_add(size=1.5)
    obj = assign("Beveled block", mat)
    obj.scale = (1., .63, 1.)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    # A shallow blind bore adds a concave floor for recess-driven effects.
    bpy.ops.mesh.primitive_cylinder_add(vertices=48, radius=.36, depth=2.,
                                       location=(0., -1.14 if recess else 0., 0.), rotation=(pi/2, 0., 0.))
    hole = bpy.context.object
    bpy.context.view_layer.objects.active = obj
    cut = obj.modifiers.new("Bore", 'BOOLEAN')
    cut.operation = 'DIFFERENCE'
    cut.object = hole
    bpy.ops.object.modifier_apply(modifier=cut.name)
    bpy.data.objects.remove(hole, do_unlink=True)
    bevel = obj.modifiers.new("Edge radius", 'BEVEL')
    bevel.segments, bevel.width = 4, .08
    bpy.ops.object.modifier_apply(modifier=bevel.name)
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.uv.smart_project(island_margin=.025)
    bpy.ops.object.mode_set(mode='OBJECT')
    return obj


def traces(mat):
    samples = list(stroke_samples())
    obj = None
    for row, name in enumerate(("Steady pressure", "Pressure sweep")):
        path = bpy.data.curves.new(name, type='CURVE')
        path.dimensions = '3D'
        path.bevel_depth = .075
        spline = path.splines.new('POLY')
        values = [sample for sample in samples if sample[0] == row]
        spline.points.add(len(values)-1)
        for point, (_, _, (x, y), pressure) in zip(spline.points, values):
            point.co = (2*x-1, 0., 2*y-1, 1.)
            point.radius = pressure
        path.materials.append(mat)
        obj = bpy.data.objects.new(name, path)
        bpy.context.collection.objects.link(obj)
    return obj


def create(stage, *, grazing=False, recess=False):
    if stage not in STAGES or not bpy.app.background:
        raise ValueError("Select a review stage in background Blender")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene['review_stage'] = stage
    scene['reference_width_m'] = .2
    scene.unit_settings.scale_length = .1
    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.samples = 8
    scene.cycles.seed = SEED
    scene.render.resolution_x = scene.render.resolution_y = 1024
    scene.render.resolution_percentage = 100
    scene.view_settings.view_transform = 'AgX'
    scene.view_settings.exposure = 0.
    scene.world = bpy.data.worlds.new("Neutral")
    scene.world.node_tree.nodes['Background'].inputs['Color'].default_value = (.085, .085, .085, 1.)
    mat = material("Review material", (.16, .37, .42))
    eye, width = (0, -6, 0), 2.4
    if stage == 'lighting':
        sphere("Chrome", -.54, .49, material("Chrome", (.85,)*3, .04, 1.))
        obj = sphere("18 percent gray", .54, .49, material("Gray", (.18,)*3, .65))
    elif stage == 'surface':
        sheet("Scale reference", mat, x=.54, size=.96)
        obj = sphere("Swatch", -.54, .49, mat)
    elif stage == 'wear':
        obj = hard_surface(mat, recess=recess)
        eye, width = (3.4, -7, 3.1), 2.45
    elif stage == 'textile':
        obj = sheet("Drape", mat, cloth=True)
    elif stage == 'brush':
        obj = traces(mat)
    else:
        obj = sheet("Mask", mat)
        tree = mat.node_tree
        gradient = tree.nodes.new('ShaderNodeTexGradient')
        gradient.gradient_type = 'LINEAR'
        emission = tree.nodes.new('ShaderNodeEmission')
        tree.links.new(gradient.outputs['Fac'], emission.inputs['Color'])
        tree.links.new(emission.outputs['Emission'], tree.get_output_node('ALL').inputs['Surface'])
        scene.view_settings.view_transform = 'Standard'
    bpy.ops.object.camera_add(location=eye)
    camera = scene.camera = bpy.context.object
    camera.rotation_euler = (-Vector(eye)).to_track_quat('-Z', 'Y').to_euler()
    camera.data.type = 'ORTHO'
    camera.data.ortho_scale = width
    for loc, power, size in (((-5, -.8, 1) if grazing else (-3, -4, 4), 450, 3.),
                             ((3, -2, .5), 35 if grazing else 100, 2.), ((1, 2, 3), 225, 2.)):
        bpy.ops.object.light_add(type='AREA', location=loc)
        light = bpy.context.object
        light.rotation_euler = (-Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
        light.data.energy = power
        light.data.size = size
    bpy.ops.object.select_all(action='DESELECT')
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    return obj


def validate(output):
    output.mkdir()
    for stage in STAGES:
        target = create(stage)
        name = target.name
        path = str(output / (stage + '.blend'))
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
        scene = bpy.context.scene
        assert scene.camera and scene['review_stage'] == stage and scene.cycles.seed == SEED
        assert scene['reference_width_m'] == .2 and bpy.context.object.name == name
        assert sum(o.type == 'LIGHT' for o in scene.objects) == 3
        if stage == 'brush':
            pressures = [p.radius for p in bpy.context.object.data.splines[0].points]
            assert min(pressures) < .1 and max(pressures) > .99
        else:
            assert bpy.context.object.data.uv_layers.active
        scene.render.resolution_percentage = 25
        scene.render.filepath = str(output / (stage + '.png'))
        assert bpy.ops.render.render(write_still=True) == {'FINISHED'}
    print("PASS six reusable catalog review scenes")


if __name__ == '__main__':
    if '--' in sys.argv:
        validate(Path(sys.argv[-1]).resolve())
    else:
        with tempfile.TemporaryDirectory() as work:
            validate(Path(work) / 'Scenes')
