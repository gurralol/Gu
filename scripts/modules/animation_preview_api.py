# SPDX-License-Identifier: GPL-2.0-or-later
"""Gu flight preview API. See docs/ANIMATION_PREVIEW_API.md for units and lifecycle."""

from dataclasses import dataclass
import math

import bpy
import animation_flight as _flight
import armature_preview as _preview
from armature_balance import segment_weights as _weights
from armature_ground import set_frame as _set_frame

API_VERSION = (1, 0)
__all__ = ("API_VERSION", "Sample", "Flight", "sample_flight", "preview_flight", "bake", "cancel")


@dataclass(frozen=True)
class Sample:
    frame: float
    seconds: float
    measured: tuple
    target: tuple
    velocity: tuple
    residual: float


@dataclass(frozen=True)
class Flight:
    takeoff: float
    landing: float
    gravity: tuple
    samples: tuple


def _check(obj, takeoff, landing, control, whole_body):
    if not obj or bpy.context.view_layer.objects.get(obj.name) != obj:
        raise ValueError("Choose an object in the current view layer")
    if not -1048574 <= takeoff < landing <= 1048574:
        raise ValueError("Takeoff and landing must be increasing scene frames")
    if (control or whole_body) and obj.type != 'ARMATURE':
        raise ValueError("A control or whole-body target requires an armature")
    if control and control not in obj.pose.bones:
        raise ValueError(f"No control named '{control}'")


def sample_flight(obj, takeoff, landing, *, control=None, whole_body=False, frames=None, cancelled=None):
    """Measure the displayed action in world metres. Return None if cancelled."""
    _check(obj, takeoff, landing, control, whole_body)
    scene = bpy.context.scene
    fps = scene.render.fps / scene.render.fps_base
    units = _flight.scene_units(scene)
    weights = _weights(obj) if whole_body else None
    if frames is None:
        count = math.ceil(landing - takeoff)
        frames = [takeoff + i * (landing - takeoff) / count for i in range(count)] + [landing]
    current, subframe = scene.frame_current, scene.frame_subframe
    graph = bpy.context.evaluated_depsgraph_get()

    def measure(frame):
        _set_frame(scene, frame)
        return _flight.center(obj.evaluated_get(graph), control, weights) * units

    try:
        acceleration = _flight.acceleration(scene) * units
        arc = _flight.Arc(measure(takeoff), measure(landing), acceleration, (landing - takeoff) / fps)
        samples = []
        for frame in frames:
            if cancelled and cancelled():
                return None
            if not takeoff <= frame <= landing:
                raise ValueError("Sample outside flight interval")
            seconds = (frame - takeoff) / fps
            actual, target = measure(frame), arc.position(seconds)
            samples.append(Sample(frame, seconds, tuple(actual), tuple(target), tuple(arc.velocity(seconds)),
                                  (actual - target).length))
        return Flight(takeoff, landing, tuple(acceleration), tuple(samples))
    finally:
        scene.frame_set(current, subframe=subframe)


def preview_flight(obj, takeoff, landing, *, control=None, whole_body=False, grounded=False):
    """Display a disposable preview. A grounded shot uses the rig's support timing settings."""
    _check(obj, takeoff, landing, control, whole_body)
    if grounded and not control:
        raise ValueError("Grounded flight requires a mapped control and support limbs")
    settings = obj.armature_preview
    old = settings.motion, settings.whole_body, settings.prepare_land
    try:
        settings.motion, settings.whole_body, settings.prepare_land = 'JUMP', whole_body, grounded
        _preview.rebuild(bpy.context, (takeoff, landing), target_obj=obj, control_name=control, remember=False)
    except Exception:
        settings.motion, settings.whole_body, settings.prepare_land = old
        raise
    return settings.result


def cancel(obj):
    """Restore the original Action and release this slot's disposable preview."""
    _preview.switch_preview(bpy.context.scene, obj, True)
    settings = obj.armature_preview
    result = settings.result
    settings.result = settings.source = None
    settings.has_flight = False
    settings.slot_id = ""
    settings.rest_values.clear()
    if not result.users:
        bpy.data.actions.remove(result)


def bake(obj):
    """Assign a new editable Action and retain the original in the file."""
    return _preview.bake_preview(obj)
