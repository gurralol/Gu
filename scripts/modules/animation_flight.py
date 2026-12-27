# SPDX-License-Identifier: GPL-2.0-or-later
"""Constant-acceleration flight in world units. Time is measured in seconds."""

from dataclasses import dataclass

from mathutils import Vector

from armature_balance import mass_center, segment_weights
from armature_ground import location_key


@dataclass(frozen=True)
class Arc:
    start: Vector
    end: Vector
    acceleration: Vector
    duration: float

    def __post_init__(self):
        if self.duration <= 0:
            raise ValueError("Landing must follow takeoff")

    def position(self, seconds):
        return (self.start.lerp(self.end, seconds / self.duration)
                + self.acceleration * (.5 * seconds * (seconds - self.duration)))

    def velocity(self, seconds):
        return (self.end - self.start) / self.duration + self.acceleration * (seconds - .5 * self.duration)

    def peak_time(self):
        if not self.acceleration.length_squared:
            return None
        time = -self.velocity(0).dot(self.acceleration) / self.acceleration.length_squared
        return min(self.duration, max(0., time))


def scene_units(scene):
    return scene.unit_settings.scale_length if scene.unit_settings.system != 'NONE' else 1.


def acceleration(scene):
    return scene.gravity / scene_units(scene) if scene.use_gravity else Vector((0, 0, 0))


def center(obj, bone_name, weights):
    if weights:
        return mass_center(obj, weights)
    if bone_name:
        return obj.matrix_world @ obj.pose.bones[bone_name].head
    return obj.matrix_world.translation.copy()


def translated_location(obj, bone_name, delta):
    if bone_name:
        return location_key(obj, obj.pose.bones[bone_name], delta)
    if obj.parent:
        if obj.parent_type != 'OBJECT':
            raise ValueError("Object flight requires an ordinary object parent")
        parent = (obj.parent.matrix_world @ obj.matrix_parent_inverse).to_3x3()
        delta = parent.inverted() @ delta
    for axis, locked in enumerate(obj.lock_location):
        if locked and abs(delta[axis]) > 1e-5:
            raise ValueError(f"Unlock {'XYZ'[axis]} Location on '{obj.name}' to reach the flight path")
    return obj.location + delta


def guide(obj):
    """Last built arc and the current evaluated mass center. Never move the playhead here."""
    settings = obj.armature_preview
    adt = obj.animation_data
    if not (settings.show_flight and settings.has_flight and adt and adt.action_slot and
            settings.result and settings.source and adt.action in (settings.source, settings.result) and
            adt.action_slot.identifier == settings.slot_id):
        return None
    arc = Arc(Vector(settings.arc_a), Vector(settings.arc_b), Vector(settings.arc_g), settings.arc_seconds)
    if settings.guide_mass:
        weights = segment_weights(obj)
    else:
        weights = None
    if settings.guide_bone and (not obj.pose or settings.guide_bone not in obj.pose.bones):
        raise ValueError("Flight control renamed. Rebuild the preview")
    return arc, center(obj, settings.guide_bone, weights)


def guide_target(scene, settings, arc):
    fraction = (scene.frame_current_final - settings.arc_start) / (settings.arc_end - settings.arc_start)
    return arc.position(arc.duration * fraction) if 0 <= fraction <= 1 else None


def draw_guide():
    import bpy
    context = bpy.context
    obj = context.object
    if (not obj or not context.space_data.overlay.show_overlays or
            not obj.armature_preview.show_flight or not obj.visible_get()):
        return
    try:
        result = guide(obj)
    except ValueError:
        return
    if not result:
        return

    import gpu
    from bpy_extras.view3d_utils import location_3d_to_region_2d
    from gpu_extras.batch import batch_for_shader
    from math import cos, sin, tau

    arc, measured = result
    target = guide_target(context.scene, obj.armature_preview, arc)
    shader = gpu.shader.from_builtin('UNIFORM_COLOR')

    def screen(point):
        return location_3d_to_region_2d(context.region, context.region_data, point)

    def lines(points, color):
        if not points:
            return
        batch = batch_for_shader(shader, 'LINES', {"pos": points})
        shader.bind()
        shader.uniform_float("color", (*color, 1))
        batch.draw(shader)

    def marker(position, radius, color):
        ring = [position + Vector((cos(i * tau / 24), sin(i * tau / 24))) * radius for i in range(24)]
        lines([p for i in range(24) for p in (ring[i - 1], ring[i])], color)

    mint, orange = (.08, 1., .68), (1., .45, .05)
    dots = [screen(arc.position(i * arc.duration / 64)) for i in range(65)]
    lines([p for a, b in zip(dots, dots[1:]) if a is not None and b is not None for p in (a, b)], mint)
    for dot in dots[::16]:
        if dot is not None:
            marker(dot, 3, mint)
    point = screen(measured)
    if point is None:
        return
    marker(point, 7, orange)
    marker(point, 8, orange)
    if target is not None:
        goal = screen(target)
        if goal is not None:
            lines([point, goal], orange)
            marker(goal, 4, mint)

    # A short gravity arrow. Only project to world Z=0 when that plane is a floor.
    down = arc.acceleration.normalized()
    tip = screen(measured + down)
    if tip is not None and (tip - point).length > .001:
        direction = (tip - point).normalized()
        end = point + 34 * direction
        wing = Vector((-direction.y, direction.x)) * 4
        base = end - 7 * direction
        lines([point + direction * 9, end, end, base + wing, end, base - wing], orange)
    if obj.armature_preview.project_floor and down.z < -.99999 and measured.z >= 0:
        foot = screen(Vector((measured.x, measured.y, 0)))
        if foot is not None:
            marker(foot, 5, orange)
