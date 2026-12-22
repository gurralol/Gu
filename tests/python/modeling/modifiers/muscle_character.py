# SPDX-License-Identifier: GPL-2.0-or-later
"""Build a Gu upper-body study, scrub and bake it. Pass -- DIRECTORY to keep files and renders."""
from pathlib import Path
import runpy
import sys
import tempfile

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

arm = runpy.run_path(str(Path(__file__).with_name("muscle_activation.py")))


def surface(obj, name, rgb):
    material = bpy.data.materials.new(name)
    material.diffuse_color = (*rgb, 1)
    material.node_tree.nodes.get("Principled BSDF").inputs["Base Color"].default_value = (*rgb, 1)
    obj.data.materials.clear()
    obj.data.materials.append(material)
    if obj.type == 'MESH':
        for poly in obj.data.polygons:
            poly.use_smooth = True
    return obj


def shape(name, position, radii, color):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=40, ring_count=24, location=position)
    obj = bpy.context.object
    obj.name = name
    obj.scale = radii
    return surface(obj, name, color)


def mannequin(rig):
    clay, cloth, hair = (.63, .28, .145), (.018, .22, .23), (.047, .017, .015)
    shape("Torso", (-.225, -.04, -.11), (.222, .124, .33), cloth)
    shape("Shoulder", (-.078, -.016, .116), (.132, .091, .105), cloth)
    shape("Shoulder seam", (0, 0, .119), (.068, .081, .085), cloth)
    shape("Neck", (-.205, -.027, .219), (.055, .061, .115), clay)
    shape("Head", (-.205, 0, .344), (.088, .102, .126), clay)
    shape("Hair cap", (-.205, -.036, .387), (.096, .105, .102), hair)
    shape("Tie", (-.205, -.135, .397), (.038, .034, .036), (.9, .4, .04))
    shape("Ear", (-.123, -.018, .334), (.017, .019, .031), clay)
    for side in (-1, 1):
        shape("Eye", (-.205+.042*side, .088, .354), (.006, .006, .01), hair)
    shape("Far sleeve", (-.395, -.035, .01), (.08, .08, .167), cloth)
    shape("Far arm", (-.414, -.016, -.19), (.047, .05, .167), clay)
    shape("Far glove", (-.414, -.016, -.358), (.045, .045, .07), cloth)
    shape("Nose", (-.205, .09, .332), (.016, .029, .019), clay)
    shape("Elbow", (0, -.014, -.11), (.052, .052, .053), clay)
    for name, pos, size in (("Forearm", (0, -.014, -.222), (.047, .05, .147)),
                            ("Glove", (0, -.014, -.361), (.045, .045, .07)),
                            ("Thumb", (.022, .02, -.348), (.019, .019, .046))):
        part = shape(name, pos, size, clay if name == "Forearm" else cloth)
        bpy.context.view_layer.update()
        matrix = part.matrix_world.copy()
        part.parent, part.parent_type, part.parent_bone = rig, 'BONE', "Forearm"
        bpy.context.view_layer.update()
        part.matrix_world = matrix

    curves = bpy.data.hair_curves.new("Groom")
    curves.add_curves([18] * 40)
    points = []
    for angle in np.linspace(0, 2*np.pi, 40, endpoint=False):
        for t in np.linspace(0, 1, 18):
            r = (.024 + .012*np.sin(4*t)) * (1 - .7*t*t)
            points.append((-.205 + r*np.cos(angle), -.14 - .13*t + r*np.sin(angle)*t,
                           .397 + .055*t - .28*t*t + r*np.sin(angle)*(1-t)))
    curves.points.foreach_set('position', np.array(points).ravel())
    curves.attributes.new("radius", 'FLOAT', 'POINT').data.foreach_set(
        "value", np.tile(np.linspace(.005, .001, 18), 40))
    pony = surface(bpy.data.objects.new("Groom", curves), "Hair", hair)
    bpy.context.collection.objects.link(pony)
    bpy.ops.object.select_all(action='DESELECT')
    bpy.context.view_layer.objects.active = pony
    pony.select_set(True)
    assert bpy.ops.sculpt_curves.groom_layer(action='CAPTURE', name="Sweep") == {'FINISHED'}


def lighting(scene):
    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.samples = 8
    scene.cycles.use_denoising = True
    scene.render.resolution_x = 640
    scene.render.resolution_y = 800
    scene.render.resolution_percentage = 100
    scene.world = bpy.data.worlds.new("Slate")
    scene.world.color = (.13, .17, .24)
    scene.world.node_tree.nodes.get("Background").inputs["Color"].default_value = (.085, .108, .17, 1)
    target = Vector((-.095, -.025, .04))
    bpy.ops.object.camera_add(location=(1.68, 1.17, .39))
    camera = bpy.context.object
    camera.rotation_euler = (target - camera.location).to_track_quat('-Z', 'Y').to_euler()
    camera.data.type = 'ORTHO'
    camera.data.ortho_scale = 1.05
    scene.camera = camera
    for pos, power, size in (((.7, .85, 1.2), 34, 1.), ((-.6, -.85, .65), 48, .55)):
        bpy.ops.object.light_add(type='AREA', location=pos)
        light = bpy.context.object
        light.rotation_euler = (target - light.location).to_track_quat('-Z', 'Y').to_euler()
        light.data.energy = power
        light.data.shape = 'DISK'
        light.data.size = size
    for area in bpy.context.screen.areas:
        if area.type == 'VIEW_3D':
            space = area.spaces.active
            space.region_3d.view_perspective = 'CAMERA'
            space.shading.color_type = 'MATERIAL'
            space.overlay.show_overlays = False


def build():
    scene_body, bone, skin = arm["build"]()
    scene = bpy.context.scene
    rig = bpy.data.objects["Elbow"]
    sleeve = arm["add_sleeve"](skin)
    surface(sleeve, "Sleeve", (.024, .28, .31))
    sleeve.modifiers.new("Cuffs", 'SUBSURF').render_levels = 2
    sleeve.modifiers.new("Knit", 'SOLIDIFY').thickness = -.002
    surface(skin, "Skin", (.63, .28, .145))
    skin.modifiers.new("Finish", 'SUBSURF').render_levels = 2
    bone.hide_render = scene_body.hide_render = True
    mannequin(rig)
    lighting(scene)
    bpy.ops.object.select_all(action='DESELECT')
    bpy.context.view_layer.objects.active = scene_body
    scene_body.select_set(True)
    scene_body.animation_data_clear()
    mod = scene_body.modifiers["Muscle"]
    mod.use_activation = True
    mod.activation_rise = .018
    mod.activation_release = .035
    mod.fiber_contraction = .15
    region = mod.activation_regions.new(name="Belly")
    weights = scene_body.vertex_groups.new(name=region.name)
    region.vertex_group = weights.name
    for v in scene_body.data.vertices:
        weights.add([v.index], max(0, 1 - abs(v.co.z)/.135), 'REPLACE')
    for frame, value in ((1, 0), (12, 0), (30, .65), (36, .65)):
        mod.activation = value
        mod.keyframe_insert("activation", frame=frame)
    assert bpy.ops.object.muscle_pulse(start=16, duration=20, strength=1) == {'FINISHED'}
    scene.timeline_markers.new("Flex", frame=26)
    scene.frame_set(1)
    return scene_body


def verify(directory, render):
    build()
    path = str(directory / "Activation.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    scene = bpy.context.scene
    assert bpy.data.objects["Groom"].data.get("_gu_groom")
    muscle = bpy.data.objects["Biceps"]
    assert muscle.animation_data.action.layers[-1].name == "Muscle Activation"
    assert muscle.modifiers["Muscle"].activation_regions[0].vertex_group == "Belly"

    def snapshot(frame):
        scene.frame_set(frame)
        return np.concatenate([arm["positions"](bpy.data.objects[name])
                               for name in ("Biceps", "Bound skin", "Sleeve")])

    samples = [snapshot(i) for i in range(1, 37)]
    assert np.isfinite(samples).all()
    for frame in (26, 12, 36, 1):
        np.testing.assert_allclose(snapshot(frame), samples[frame-1], atol=2e-5)
    for group in scene.physics_groups:
        with bpy.context.temp_override(point_cache=group.point_cache):
            assert bpy.ops.ptcache.bake(bake=True) == {'FINISHED'}
            assert group.point_cache.is_baked
    for frame in (1, 26, 36):
        np.testing.assert_allclose(snapshot(frame), samples[frame-1], atol=2e-5)
        if render:
            scene.render.filepath = str(directory / ("Arm-%02d.png" % frame))
            bpy.ops.render.render(write_still=True)
    scene.frame_set(26)
    bpy.ops.wm.save_as_mainfile(filepath=str(directory / "Activation-Baked.blend"))
    bpy.ops.wm.open_mainfile(filepath=str(directory / "Activation-Baked.blend"))
    scene = bpy.context.scene
    assert all(group.point_cache.is_baked for group in scene.physics_groups)
    for frame in (26, 1, 36):
        np.testing.assert_allclose(snapshot(frame), samples[frame-1], atol=2e-5)
    print("Character playback and bake passed")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        export = "--" in sys.argv
        directory = Path(sys.argv[sys.argv.index("--") + 1]) if export else Path(temp)
        directory.mkdir(parents=True, exist_ok=True)
        verify(directory, export)
