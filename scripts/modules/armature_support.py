# SPDX-License-Identifier: GPL-2.0-or-later
"""Standing support geometry on one flat plane perpendicular to gravity."""

from mathutils import Vector


def hull(points):
    """Convex hull in counterclockwise order, with duplicate and collinear points removed."""
    ordered = [Vector(p) for p in sorted(set(map(tuple, points)))]

    def chain(vertices):
        out = []
        for point in vertices:
            while len(out) > 1 and (out[-1] - out[-2]).cross(point - out[-1]) <= 0:
                out.pop()
            out.append(point)
        return out

    return chain(ordered)[:-1] + chain(reversed(ordered))[:-1] if len(ordered) > 1 else ordered


def edges(polygon):
    return zip(polygon, polygon[1:] + polygon[:1])


def inset(polygon, margin):
    """Clip the original polygon against each shifted supporting half-plane."""
    if margin <= 0:
        return polygon
    clipped = polygon
    for a, b in edges(polygon):
        direction = (b - a).normalized()
        output = []
        for left, right in edges(clipped):
            x = direction.cross(left - a) - margin
            y = direction.cross(right - a) - margin
            if x >= 0:
                output.append(left)
            if (x >= 0) != (y >= 0):
                output.append(left.lerp(right, x / (x - y)))
        clipped = output
    return hull(clipped)


def nearest(point, polygon):
    """Leave a stable pose alone. Otherwise return the closest point on an edge."""
    if not polygon:
        return None
    if len(polygon) == 1:
        return polygon[0]
    if len(polygon) > 2 and all((b - a).cross(point - a) >= 0 for a, b in edges(polygon)):
        return point
    candidates = []
    for a, b in edges(polygon):
        axis = b - a
        t = (point - a).dot(axis) / axis.length_squared
        candidates.append(a.lerp(b, max(0., min(1., t))))
    return min(candidates, key=lambda p: (p - point).length_squared)


def project(helper, point):
    return Vector((point.dot(Vector(helper["east"])), point.dot(Vector(helper["north"]))))


def tangent(helper, point):
    return point.x * Vector(helper["east"]) + point.y * Vector(helper["north"])


def feet(rig):
    settings = rig.armature_preview
    names = (settings.balance_lift, settings.balance_pin)
    if len(set(names)) != 2 or not all(n in rig.pose.bones for n in names):
        raise ValueError("Choose two distinct foot IK controls")
    for name in names:
        bone = rig.pose.bones[name]
        if any(b.name in (settings.balance_hip, settings.balance_chest) for b in (bone, *bone.parent_recursive)):
            raise ValueError(f"Choose an independent foot IK control instead of '{name}'")
        yield rig.matrix_world @ bone.matrix


def capture(rig, helper):
    """Capture a neutral, both-down stance. The IK bone points toward its toes."""
    up = Vector(helper["up"])
    heights = []
    for index, matrix in enumerate(feet(rig)):
        forward = matrix.to_3x3().col[1]
        forward -= up * forward.dot(up)
        if forward.length < 1e-6:
            # Vertical target bones use the rig's front direction.
            forward = rig.matrix_world.to_3x3() @ Vector((0, -1, 0))
            forward -= up * forward.dot(up)
            if forward.length < 1e-6:
                forward = Vector(helper["east"])
        forward.normalize()
        rotation = matrix.to_quaternion().inverted()
        helper[f"forward_{index}"] = tuple(rotation @ forward)
        helper[f"side_{index}"] = tuple(rotation @ forward.cross(up))
        helper[f"up_{index}"] = tuple(rotation @ up)
        heights.append(matrix.translation.dot(up) - rig.armature_preview.support_height)
    helper["ground"] = min(heights)


def override(settings, index, frame):
    key = ('FIRST', 'SECOND')[index]
    for interval in reversed(list(settings.support_intervals)):
        if interval.end < interval.start:
            raise ValueError("Support interval ends before its start")
        if interval.foot == key and interval.start <= frame <= interval.end:
            return interval.contact
    return 'AUTO'


def geometry(rig, helper, frame):
    """Evaluate contact patches in the captured gravity plane without touching rig data."""
    settings = rig.armature_preview
    up = Vector(helper["up"])
    heel, toe = settings.support_heel, settings.support_toe
    radius = settings.support_width / 2
    if heel + toe < 1e-5:
        raise ValueError("Set a nonzero sole length")
    depth = min(radius, .5 * (heel + toe))
    patches, contacts = [], []
    for index, matrix in enumerate(feet(rig)):
        rotation = matrix.to_quaternion()
        forward = rotation @ Vector(helper[f"forward_{index}"])
        side = rotation @ Vector(helper[f"side_{index}"])
        normal = rotation @ Vector(helper[f"up_{index}"])
        sole = matrix.translation - normal * settings.support_height
        mode = override(settings, index, frame)
        active = []
        for label, offset, length in (('HEEL', -heel, depth), ('TOE', toe, -depth)):
            edge = sole + forward * offset
            if mode == 'AUTO':
                on_floor = edge.dot(up) <= helper["ground"] + settings.support_tolerance
            else:
                on_floor = mode in ('SOLE', label)
            if on_floor:
                active.append(label)
                corners = [project(helper, edge + side * x + forward * y)
                           for x in (-radius, radius) for y in (0, length)]
                patches.append((label, hull(corners)))
        contacts.append('SOLE' if len(active) == 2 else active[0] if active else 'AIR')
    boundary = hull(p for _, region in patches for p in region)
    if patches and len(boundary) < 3:
        raise ValueError("Support patch collapsed. Check the foot orientation")
    safe = inset(boundary, settings.support_margin)
    if boundary and not safe:
        raise ValueError("Reduce the margin to fit the active support patch")
    return tuple(contacts), patches, boundary, safe


def guide(rig, helper, frame, center):
    contacts, patches, boundary, safe = geometry(rig, helper, frame)
    goal = nearest(center, safe)
    origin = Vector(helper["up"]) * helper["ground"]

    def world(position):
        return origin + tangent(helper, position)

    return dict(patches=[(label, [world(p) for p in polygon]) for label, polygon in patches],
                hull=[world(p) for p in boundary], safe=[world(p) for p in safe],
                center=world(center), target=world(goal) if goal is not None else None,
                residual=(center - goal).length if goal is not None else 0., contacts=contacts)


def transfer_target(samples, index, lead, point):
    """Prepare for loss of support and ease off after replanting.

    Only look as far as the adjacent change on each side. Avoid anticipating
    a second lift through a gap with no support.
    """
    frame, modes, region = samples[index]
    if not region:
        return point
    goal = nearest(point, region)
    for direction in (-1, 1):
        previous = frame
        i = index + direction
        while 0 <= i < len(samples):
            time, other, area = samples[i]
            fraction = abs(previous - frame) / lead
            if fraction >= 1:
                break
            if modes != other:
                # The smaller region sets the required shift across the join.
                # If both feet leave the ground, fade out the standing correction.
                if not area:
                    toward = point
                elif any(a == 'AIR' or b == 'SOLE' and a != b for a, b in zip(other, modes)):
                    toward = nearest(point, area)
                else:
                    break
                t = 1 - fraction
                goal = goal.lerp(toward, t * t * (3 - 2 * t))
                break
            previous = time
            i += direction
    return goal
