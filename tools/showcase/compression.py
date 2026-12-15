# SPDX-License-Identifier: GPL-2.0-or-later
"""Run in background BlendPhys with -- OUTPUT_DIR simulate, then render, then encode.

For fast previews use workbench instead of render. Use an empty output directory.
To preview specific frames, pass indices after render or workbench.
Encoding requires FFmpeg with libx264.
"""
from pathlib import Path
import subprocess
import sys

import bpy
import numpy as np
from mathutils import Vector

args = sys.argv[sys.argv.index("--") + 1:]
out = Path(args[0])
out.mkdir(parents=True, exist_ok=True)
cache = out / "compression.npz"


def bevel(obj, width, segments):
    mod = obj.modifiers.new("Round", "BEVEL")
    mod.width = width
    mod.segments = segments
    bpy.ops.object.modifier_apply(modifier=mod.name)


def simulate():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.physics_device = 'CPU'
    scene.render.fps = 60
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, .03))
    pad = bpy.context.object
    pad.scale = (.06, .06, .06)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    bevel(pad, .009, 4)
    vol = pad.modifiers.new("Volume", 'TETRAHEDRALIZE')
    vol.allow_surface_modifications = True
    vol.use_remesh = True
    vol.target_size = .006
    bpy.ops.object.modifier_apply(modifier=vol.name)
    print("Volume", len(pad.data.vertices), len(pad.data.polygons), flush=True)
    assert ".blendphys_tet_ab" in pad.data.attributes
    faces = np.array([p.vertices[:] for p in pad.data.polygons])
    bottom = pad.vertex_groups.new(name="Base")
    bottom.add([v.index for v in pad.data.vertices if v.co.z < -.0299], 1, 'REPLACE')
    body = pad.modifiers.new("Tissue", 'TETRAHEDRAL_SOFT_BODY')
    body.distance_min = .003
    body.use_floor = True
    body.young_modulus = 3200
    body.poisson_ratio = .4999
    body.iterations = 20
    scene.physics_substeps = 24
    body.pin_groups.new().vertex_group = bottom.name
    bpy.ops.mesh.primitive_cylinder_add(vertices=48, radius=.033, depth=.05)
    press = bpy.context.object
    bevel(press, .012, 6)
    press.modifiers.new("Contact", 'COLLISION')
    press.collision.thickness_outer = .001
    press.collision.cloth_friction = 12
    for frame, height in [(1, .074), (24, .074), (68, .022), (88, .022), (108, .074)]:
        press.location.z = height + .025
        press.keyframe_insert("location", frame=frame)

    samples, heights = [], []
    for frame in range(1, 147):
        scene.frame_set(frame)
        mesh = pad.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
        points = np.empty((len(mesh.vertices), 3), dtype=np.float32)
        mesh.vertices.foreach_get("co", points.ravel())
        points[:, 2] += .03
        assert np.isfinite(points).all()
        # Skip startup motion as the pad settles under gravity. Render in centimeters.
        if frame >= 27:
            samples.append(points * 100)
            heights.append((press.location.z - .025) * 100)
    samples = np.asarray(samples)
    widths = np.ptp(samples[:, :, 0], axis=1)
    # Signed volume enclosed by the oriented boundary triangles, in cubic centimeters.
    a, b, c = samples[:, faces].transpose(2, 0, 1, 3)
    volumes = (np.cross(a, b) * c).sum(axis=(1, 2)) / 6
    print("Width (cm), start / widest / end:", widths[0], widths.max(), widths[-1], flush=True)
    print("Minimum volume retained:", volumes.min() / volumes[0], flush=True)
    assert volumes.min() > .95 * volumes[0]
    assert widths.max() > widths[0] * 1.35 and abs(widths[0] - widths[-1]) < .1
    np.savez(cache, samples=samples, heights=heights, faces=faces)


def material(name, color, metal=0, rough=.35, glow=0):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*color, 1)
    bs = mat.node_tree.nodes.get('Principled BSDF')
    bs.inputs['Base Color'].default_value = (*color, 1)
    bs.inputs['Metallic'].default_value = metal
    bs.inputs['Roughness'].default_value = rough
    bs.inputs['Emission Color'].default_value = (*color, 1)
    bs.inputs['Emission Strength'].default_value = glow
    return mat


def tissue():
    mat = material("Iris", (.12, .045, .48), .15, .34)
    nodes, link = mat.node_tree.nodes, mat.node_tree.links.new
    bs = nodes.get('Principled BSDF')
    uv = nodes.new("ShaderNodeTexCoord")
    split = nodes.new("ShaderNodeSeparateXYZ")
    link(uv.outputs["UV"], split.inputs[0])

    def math_node(op, a, b):
        node = nodes.new("ShaderNodeMath")
        node.operation = op
        for port, value in zip(node.inputs, (a, b)):
            if isinstance(value, float):
                port.default_value = value
            else:
                link(value, port)
        return node.outputs[0]

    # Each triangle gets barycentric coordinates, so the lines follow its edges.
    u, v = split.outputs[:2]
    w = math_node("SUBTRACT", 1., math_node("ADD", u, v))
    edge = math_node("MINIMUM", w, math_node("MINIMUM", u, v))
    line = math_node("LESS_THAN", edge, .021)
    bs.inputs["Emission Color"].default_value = (.085, .7, 1., 1.)
    link(line, bs.inputs["Emission Strength"])
    return mat


def aim(obj, point):
    obj.rotation_euler = (Vector(point) - obj.location).to_track_quat('-Z', 'Y').to_euler()


def softbox(pos, size, width, power, color):
    bpy.ops.object.light_add(type='AREA', location=pos)
    lamp = bpy.context.object
    lamp.data.shape = 'RECTANGLE'
    lamp.data.size = size
    lamp.data.size_y = width
    lamp.data.energy = power
    lamp.data.color = color
    aim(lamp, (0, 0, 3))


def render():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    data = np.load(cache)
    idx, inverse = np.unique(data['faces'], return_inverse=True)
    mesh = bpy.data.meshes.new("Surface")
    mesh.from_pydata(data['samples'][0, idx].tolist(), [], inverse.reshape(-1, 3).tolist())
    obj = bpy.data.objects.new("Tissue", mesh)
    bpy.context.collection.objects.link(obj)
    uv = mesh.uv_layers.new()
    uv.data.foreach_set("uv", np.tile(np.float32([0, 0, 1, 0, 0, 1]), len(mesh.polygons)))
    mesh.materials.append(tissue())
    for poly in mesh.polygons:
        poly.use_smooth = True
    sub = obj.modifiers.new("Finish", 'SUBSURF')
    sub.render_levels = 2
    sub.uv_smooth = 'NONE'

    steel = material("Titanium", (.23, .3, .46), .9, .21)
    dark = material("Obsidian", (.019, .025, .055), .72, .25)
    mint = material("Mint", (.13, 1., .68), .2, .24, 2)
    parts = []

    def cylinder(r, depth, z, rounding, mat):
        bpy.ops.mesh.primitive_cylinder_add(vertices=128, radius=r, depth=depth)
        part = bpy.context.object
        bevel(part, rounding, 12)
        part.data.materials.append(mat)
        for p in part.data.polygons:
            p.use_smooth = True
        part.modifiers.new("Normals", "WEIGHTED_NORMAL")
        parts.append((part, z))

    cylinder(3.3, 3.2, 1.6, 1.2, steel)
    cylinder(3.27, .73, 2.71, .12, dark)
    cylinder(3.28, .075, 2.58, .025, mint)
    cylinder(3.26, .55, 3.25, .16, steel)
    cylinder(2.15, .55, 3.7, .09, dark)
    cylinder(1.82, 13, 10, .09, steel)
    bpy.ops.mesh.primitive_plane_add(size=300)
    bpy.context.object.data.materials.append(material("Midnight", (.009, .015, .048), .18, .48, .3))
    softbox((-8, -9, 14), 5, 12, 2250, (.75, .88, 1))
    softbox((5, 7, 10), 4, 10, 2900, (.17, .75, 1))
    softbox((-9, 4, 6), 4, 6, 1400, (.36, .12, 1))
    softbox((10, -5, 7), 2, 9, 750, (.46, .42, 1))
    bpy.ops.object.camera_add(location=(12, -30, 12))
    scene = bpy.context.scene
    scene.camera = cam = bpy.context.object
    aim(cam, (0, 0, 4.22))
    cam.data.type = 'ORTHO'
    cam.data.ortho_scale = 15.65
    scene.render.engine = 'CYCLES'
    scene.cycles.samples = 12
    scene.cycles.max_bounces = 2
    scene.cycles.use_denoising = True
    scene.render.resolution_x = 560
    scene.render.resolution_y = 420
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGB'
    scene.view_settings.view_transform = 'AgX'
    scene.view_settings.look = 'AgX - Medium High Contrast'
    if args[1] == "workbench":
        scene.render.engine = 'BLENDER_WORKBENCH'
        shading = scene.display.shading
        shading.light = 'STUDIO'
        shading.studio_light = 'studio.sl'
        shading.color_type = 'MATERIAL'
        shading.show_shadows = False
        scene.view_settings.exposure = .65
        shading.show_cavity = True
        shading.cavity_type = 'WORLD'
        scene.display.render_aa = '5'
        wire = obj.copy()
        bpy.context.collection.objects.link(wire)
        wire.modifiers.clear()
        mesh.materials.append(material("Cyan", (.12, .76, 1)))
        edges = wire.modifiers.new("Surface triangles", 'WIREFRAME')
        edges.thickness = .048
        edges.material_offset = 1
        edges.use_even_offset = False
        sub.show_render = False
    samples = data['samples']
    for i in (list(map(int, args[2:])) or range(len(samples))):
        mesh.vertices.foreach_set('co', samples[i, idx].ravel())
        mesh.update()
        for part, z in parts:
            # Account for the solver's contact clearance on the rounded head.
            part.location.z = z + data['heights'][i] - .12
        scene.render.filepath = str(out / f"pad-{i:03}.png")
        bpy.ops.render.render(write_still=True)


def encode():
    # Show the 60 Hz simulation at one third speed.
    for i in range(120):
        if not (out / f"pad-{i:03}.png").is_file():
            raise FileNotFoundError(f"Missing render {i}")
    base = ["ffmpeg", "-v", "error", "-y", "-framerate", "20", "-i", "pad-%03d.png", "-t", "6"]
    subprocess.run(base + ["-c:v", "libx264", "-crf", "14", "-pix_fmt", "yuv420p",
                           "-movflags", "+faststart", "compression.mp4"], cwd=out, check=True)
    for name, filters, colors in [("compression", "fps=15", 256),
                                  ("readme", "fps=12,scale=416:312:flags=lanczos", 128)]:
        palette = (f"{filters},split[a][b];[a]palettegen=max_colors={colors}[p];"
                   "[b][p]paletteuse=dither=bayer:bayer_scale=4")
        subprocess.run(base + ["-filter_complex", palette, "-loop", "0", name + ".gif"],
                       cwd=out, check=True)


{"simulate": simulate, "render": render, "workbench": render, "encode": encode}[args[1]]()
