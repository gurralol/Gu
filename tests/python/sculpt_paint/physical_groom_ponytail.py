# SPDX-License-Identifier: GPL-2.0-or-later
"""Build a ponytail in a fresh background session, save it and check the reopened shot."""

from pathlib import Path
import sys
import tempfile

import bpy
import numpy as np


def build(path):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    ctx = bpy.context
    scene = ctx.scene
    scene.frame_end = 48
    scene.physics_device = 'CPU'
    scene.physics_substeps = 4
    bpy.ops.mesh.primitive_uv_sphere_add(radius=.1)
    head = ctx.object
    head.name = "Head"
    head.scale = (.95, .85, 1.1)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    bpy.ops.object.shade_smooth()
    head.select_set(False)
    data = bpy.data.hair_curves.new("Ponytail")
    data.add_curves([24] * 12)
    points = []
    for y in np.linspace(-.024, .024, 6):
        for z in (.025, .04):
            for t in np.linspace(0, 1, 24):
                spread = .22 + .78 * ((t-.35)/.65)**2 if t > .35 else 1 - .78*t/.35
                points.append((.087+.19*t, y*spread, .033+(z-.033)*spread-.11*max(0., t-.35)**2))
    data.points.foreach_set('position', np.array(points).ravel())
    radius = data.attributes.new("radius", 'FLOAT', 'POINT')
    radius.data.foreach_set("value", np.tile(np.linspace(.0028, .0007, 24), 12))
    pony = bpy.data.objects.new("Ponytail", data)
    scene.collection.objects.link(pony)
    pony.parent = head
    pony.select_set(True)
    ctx.view_layer.objects.active = pony
    strand = pony.modifiers.new("Strand", 'STRAND')
    strand.radius = .001
    strand.bending_compliance = 100000
    strand.damping = 6.
    strand.liquid_adhesion = .7
    ops = bpy.ops.sculpt_curves
    ops.groom_cylinder(length=.55, radius=.006, pitch=.07, retention=.55)
    ops.groom_wetness()
    bpy.ops.object.mode_set(mode='SCULPT_CURVES')
    ctx.view_layer.update()
    assert ops.physical_groom_toggle() == {'FINISHED'}
    ops.groom_tool(tool='PIN')
    ops.physical_groom_step(comb_start=(.153, -.007, .033), comb_end=(.153, .007, .033),
                            radius=.007, release=True)
    assert ops.groom_clip(target=head.name) == {'FINISHED'}
    ops.physical_groom_cancel()
    bpy.ops.object.mode_set(mode='OBJECT')
    link = strand.attachments[0]
    for frame, angle in ((1, 0), (18, .7), (40, -.25)):
        head.rotation_euler.z = angle
        head.keyframe_insert("rotation_euler", frame=frame)
    for frame, grip in ((19, 1.), (22, 0.)):
        link.strength = grip
        link.keyframe_insert("strength", frame=frame)
    for frame, amount in ((24, 0.), (36, 1.), (48, .2)):
        pony["Groom Wetness"] = amount
        pony.keyframe_insert('["Groom Wetness"]', frame=frame)
    for frame, label in ((1, "Turn"), (19, "Release"), (24, "Wet"), (36, "Dry")):
        scene.timeline_markers.new(label, frame=frame)
    scene.frame_set(1)
    for area in ctx.screen.areas:
        if area.type == 'VIEW_3D':
            view = area.spaces.active.region_3d
            view.view_location = (.08, 0, 0)
            view.view_distance = .65
            area.spaces.active.overlay.show_overlays = False
    bpy.ops.wm.save_as_mainfile(filepath=str(path))
    return np.array([tuple(p.position) for p in data.points])


def verify(path, style):
    bpy.ops.wm.open_mainfile(filepath=str(path))
    ctx = bpy.context
    pony = bpy.data.objects["Ponytail"]
    for frame in range(1, 49):
        ctx.scene.frame_set(frame)
        obj = pony.evaluated_get(ctx.evaluated_depsgraph_get())
        p = np.array([tuple(v.position) for v in obj.data.points])
        assert np.isfinite(p).all()
        np.testing.assert_allclose(p[::24], style[::24], atol=1e-5)
        if frame == 18:
            assert (obj.matrix_world @ obj.data.points[0].position).y > .02
            assert obj.modifiers[0].attachments[0].strength == 1
        if frame == 36:
            assert obj.modifiers[0].attachments[0].strength == 0
            assert obj.data.attributes["liquid_wetness"].data[-1].value > .99
            assert np.max(abs(p - style)) > .01
    np.testing.assert_array_equal([tuple(p.position) for p in pony.data.points], style)
    print("Ponytail playback passed")


if __name__ == "__main__":
    if not bpy.app.background:
        raise RuntimeError("Run in a new background Gu process")
    with tempfile.TemporaryDirectory() as directory:
        path = Path(sys.argv[-1] if "--" in sys.argv else Path(directory) / "Ponytail.blend").resolve()
        if path.exists():
            raise FileExistsError(path)
        verify(path, build(path))
