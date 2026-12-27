# SPDX-License-Identifier: GPL-2.0-or-later
"""Constant-acceleration flight in world units. Time is measured in seconds."""

from dataclasses import dataclass

from mathutils import Vector

from armature_balance import mass_center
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
