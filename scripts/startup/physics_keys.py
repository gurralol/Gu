# SPDX-License-Identifier: GPL-2.0-or-later
"""Physics keys: let the weight of the body shape the hip motion between poses.

A Physics key on the hips affects the frames up to the next hip key. Several in a row make one
continuous move. The keys stay as posed, the result is kept as one offset per frame on the
location curves of the hips and, while the body is in the air, of the feet controls. It is
calculated again when the keys of the action change.

Everything about Physics keys that is not drawing or storage is in this file.
"""

import bpy
from bpy.app.handlers import persistent

# How strongly the free frames follow each wish. These only shape the motion between poses.
WEIGHT_ACCELERATION = 1.0   # Per g, avoids abrupt pushes.
WEIGHT_ANIMATED = 0.35      # Per body speed, keeps the character of the animated curve.
WEIGHT_BALANCE = 6.0        # Per leg length, keeps the push from the ground below the feet.
WEIGHT_EXACT = 1.0e4
SOFT_FRAMES = 4

# Hash of the keys that the stored result belongs to, for each action.
_solved = {}
_solving = False


# ------------------------------------------------------------------------------------------------
# What the rig is made of.

def _channelbag(obj):
    from bpy_extras.anim_utils import action_get_channelbag_for_slot
    adt = obj.animation_data
    if not adt or not adt.action or not adt.action_slot:
        return None
    return action_get_channelbag_for_slot(adt.action, adt.action_slot)


def _location_curves(bag, bone):
    path = bone.path_from_id("location")
    return {fc.array_index: fc for fc in bag.fcurves if fc.data_path == path and not fc.mute}


def _mass_weights(obj):
    from armature_balance import segment_weights
    if obj.data.armature_preview_map.humanoid:
        try:
            return segment_weights(obj)
        except ValueError:
            pass  # The map is not complete.
    weights = {b.name: b.length**3 * getattr(b, "mass_factor", 1.0)
               for b in obj.data.bones if b.use_deform}
    total = sum(weights.values())
    return {name: weight / total for name, weight in weights.items() if weight} if total else {}


def _find_hips(obj, bag, weights):
    """The bone with Physics keys on its location that carries most of the body."""
    best = None
    for bone in obj.pose.bones:
        curves = _location_curves(bag, bone)
        if not any(key.type == 'PHYSICS' for fc in curves.values() for key in fc.keyframe_points):
            continue
        carried = {bone.name, *(b.name for b in bone.bone.children_recursive)}
        mass = sum(weight for name, weight in weights.items() if name in carried)
        # A root above the hips carries as much, the hips are further down.
        rank = (round(mass, 4), len(bone.parent_recursive))
        if mass > 0.2 and (best is None or rank > best[0]):
            best = rank, bone, curves
    return best[1:] if best else (None, {})


def _find_legs(obj, hips):
    """Inverse kinematics chains below the hips that reach for a control outside of them."""
    below = {hips.name, *(b.name for b in hips.bone.children_recursive)}
    legs = []
    for bone in obj.pose.bones:
        if bone.name not in below:
            continue
        for con in bone.constraints:
            if con.type != 'IK' or con.mute or con.target != obj or con.subtarget in below:
                continue
            control = obj.pose.bones.get(con.subtarget)
            if control is None:
                continue
            chain = [bone, *bone.parent_recursive]
            chain = chain[:con.chain_count] if con.chain_count else chain
            chain = [b for b in chain if b.name in below and b != hips]
            if chain:
                legs.append((chain[-1].name, control, sum(b.bone.length for b in chain)))
    return legs


# ------------------------------------------------------------------------------------------------
# Sampling.

class _Samples:
    """World matrices of the bones on every frame, as animated."""

    def __init__(self, obj, scene, view_layer, start, end):
        import numpy as np
        values = obj.pose_matrices_over_time(scene, view_layer, start, end)
        bones = obj.pose.bones
        self.start = start
        self.matrices = np.array(values).reshape(
            end - start + 1, len(bones), 4, 4).transpose(0, 1, 3, 2)
        self.index = {b.name: i for i, b in enumerate(bones)}

    def head(self, name):
        return self.matrices[:, self.index[name], :3, 3]

    def tail(self, bone):
        m = self.matrices[:, self.index[bone.name]]
        return m[:, :3, 3] + m[:, :3, 1] * bone.length

    def mass_center(self, obj, weights):
        bones = obj.pose.bones
        return sum((self.head(name) + self.tail(bones[name])) * (0.5 * weight)
                   for name, weight in weights.items())

    def to_channels(self, obj, bone, offset):
        """Turn world space offsets into changes of the location channels of the bone."""
        import numpy as np
        rest = np.array(bone.bone.matrix_local.to_3x3())
        if bone.parent:
            parent_rest = np.array(bone.parent.bone.matrix_local.to_3x3())
            parent = self.matrices[:, self.index[bone.parent.name], :3, :3]
            space = parent @ np.linalg.inv(parent_rest) @ rest
        else:
            space = np.broadcast_to(np.array(obj.matrix_world.to_3x3()) @ rest, (len(offset), 3, 3))
        return np.linalg.solve(space, offset[:, :, None])[:, :, 0]


def _swings(curves, position, start, tolerance):
    """Frame ranges where the control moves, from the last frame on the ground to the next."""
    import numpy as np
    keys = sorted({round(key.co.x) for fc in curves.values() for key in fc.keyframe_points})
    result = []
    for a, b in zip(keys, keys[1:]):
        part = position[a - start:b - start + 1]
        if np.abs(part - part[0]).max() < tolerance:
            continue
        if result and result[-1][1] == a:
            result[-1][1] = b
        else:
            result.append([a, b])
    return result


def _flights(legs, swings, samples):
    """Frame ranges where all feet are off the ground."""
    import numpy as np
    if not legs:
        return []
    flights = swings[0]
    for other in swings[1:]:
        flights = [[max(a, c), min(b, d)] for a, b in flights for c, d in other
                   if min(b, d) - max(a, c) > 1]
    result = []
    for a, b in flights:
        fade = np.linspace(0, 1, b - a + 1)
        lift = np.inf
        for _joint, control, length in legs:
            height = samples.head(control.name)[a - samples.start:b - samples.start + 1, 2]
            rise = height - (height[0] * (1 - fade) + height[-1] * fade)
            lift = min(lift, rise.max() / length)
        if lift > 0.015:
            result.append((a, b))
    return result


# ------------------------------------------------------------------------------------------------
# The path of the center of mass.

def _nearest_support(points, corners):
    """Nearest point to each of the points in the area between the corners, on the ground."""
    import numpy as np
    from itertools import combinations
    count = corners.shape[1]
    best = corners[:, 0].copy()
    best_distance = np.linalg.norm(points - best, axis=1)
    for i, j in combinations(range(count), 2):
        a, d = corners[:, i], corners[:, j] - corners[:, i]
        t = np.clip(((points - a) * d).sum(1) / np.maximum((d * d).sum(1), 1e-12), 0, 1)
        near = a + d * t[:, None]
        distance = np.linalg.norm(points - near, axis=1)
        closer = distance < best_distance
        best[closer], best_distance[closer] = near[closer], distance[closer]

    def side(a, b):
        return ((b[:, 0] - a[:, 0]) * (points[:, 1] - a[:, 1]) -
                (b[:, 1] - a[:, 1]) * (points[:, 0] - a[:, 0]))
    for i, j, k in combinations(range(count), 3):
        s = [side(corners[:, m], corners[:, n]) for m, n in ((i, j), (j, k), (k, i))]
        inside = ((s[0] > 0) & (s[1] > 0) & (s[2] > 0)) | ((s[0] < 0) & (s[1] < 0) & (s[2] < 0))
        best[inside] = points[inside]
    return best


def _solve_path(base, fixed, airborne, supports, step, gravity, leg_length):
    """Path of the center of mass, including one known frame before and after.

    base: animated path. fixed: frames that stay as posed. airborne: frames with no contact.
    supports: corners of the feet on the ground for groups of frames, as (frames, corners).
    """
    import numpy as np
    count = len(base)
    second = np.zeros((count, count))
    rows = np.arange(1, count - 1)
    second[rows, rows - 1] = second[rows, rows + 1] = 1 / step**2
    second[rows, rows] = -2 / step**2
    first = (np.eye(count, k=1) - np.eye(count))[:-1] / step
    speed = (gravity * leg_length)**0.5
    grounded = ~airborne
    grounded[[0, -1]] = False
    exact = np.eye(count)[fixed] * WEIGHT_EXACT

    fixed_rows = [exact, second[airborne] * (WEIGHT_EXACT * step**2),
                  second[grounded] * (WEIGHT_ACCELERATION / gravity),
                  first * (WEIGHT_ANIMATED / speed)]
    animated = first @ base * (WEIGHT_ANIMATED / speed)

    def solve(extra_rows, extra_values, axis, fall):
        matrix = np.vstack(fixed_rows + extra_rows)
        values = np.concatenate([
            base[fixed, axis] * WEIGHT_EXACT,
            np.full(airborne.sum(), fall * WEIGHT_EXACT * step**2),
            np.zeros(grounded.sum()),
            animated[:, axis], *extra_values])
        return np.linalg.lstsq(matrix, values, rcond=None)[0]

    path = base.copy()
    # Height. The ground can only push, so the body never drops faster than it would fall.
    path[:, 2] = solve([], [], 2, -gravity)
    for _ in range(4):
        pulled = grounded & (second @ path[:, 2] < -0.85 * gravity)
        if not pulled.any():
            break
        path[:, 2] = solve([second[pulled] * (30 / gravity)], [np.full(pulled.sum(), -0.8 * 30)],
                           2, -gravity)

    # Sideways and forward. The body tips over its support like an upside down pendulum: the
    # point where the ground pushes has to stay below the feet.
    supports = [(frames, corners) for frames, corners in supports if len(frames)]
    if not supports:
        for axis in (0, 1):
            path[:, axis] = solve([], [], axis, 0)
        return path
    frames = np.concatenate([frames for frames, _corners in supports])
    ground = np.concatenate([corners[:, :, 2].min(1) for _frames, corners in supports])
    height = np.maximum(base[frames, 2] - ground, 0.2 * leg_length)
    push = np.eye(count)[frames] - second[frames] * (height / gravity)[:, None]
    scale = WEIGHT_BALANCE / leg_length
    matrix = np.vstack([*fixed_rows, push * scale])
    inverse = np.linalg.pinv(matrix)
    target = push @ base[:, :2]
    for _ in range(40):
        previous = target
        target = np.concatenate([
            _nearest_support(part, corners[:, :, :2]) for part, (_frames, corners) in
            zip(np.split(target, np.cumsum([len(f) for f, _c in supports])[:-1]), supports)])
        for axis in (0, 1):
            path[:, axis] = inverse @ np.concatenate([
                base[fixed, axis] * WEIGHT_EXACT, np.zeros(airborne.sum() + grounded.sum()),
                animated[:, axis], target[:, axis] * scale])
        target = push @ path[:, :2]
        if np.abs(target - previous).max() < 1e-4 * leg_length:
            break
    return path


# ------------------------------------------------------------------------------------------------
# Putting it together.

def _runs(curves):
    """Ranges of hip keys that start with Physics keys, with all keys and strengths inside."""
    keys = {}
    for fc in curves.values():
        for key in fc.keyframe_points:
            physics, strength = keys.get(round(key.co.x), (False, 1.0))
            if key.type == 'PHYSICS':
                strength = min(strength, key.physics_strength)
                physics = True
            keys[round(key.co.x)] = physics, strength
    runs, current = [], None
    for frame in sorted(keys):
        physics, strength = keys[frame]
        if current is not None:
            current.append((frame, strength if physics else current[-1][1]))
            if not physics:
                runs.append(current)
                current = None
        elif physics:
            current = [(frame, strength)]
    if current:
        runs.append(current)
    return [run for run in runs if len(run) > 1]


def _smooth_offsets(bag, hips, runs, start, count):
    """Turn Elastic, Constant and the like into smooth curves between the Physics keys.

    A Physics key decides how the hips get to the next key, so other ways to get there would only
    throw the body around. Returns what to add to each curve of the hips.
    """
    import numpy as np
    prefix = hips.path_from_id() + "."
    frames = np.arange(start, start + count)
    result = {}
    for fc in bag.fcurves:
        if not fc.data_path.startswith(prefix) or fc.mute:
            continue
        offsets = np.zeros(count)
        for a, b in zip(fc.keyframe_points, fc.keyframe_points[1:]):
            if a.interpolation == 'BEZIER' or not any(
                    run[0][0] <= round(a.co.x) < run[-1][0] for run in runs):
                continue
            points = np.array([a.co, a.handle_right, b.handle_left, b.co], float)
            width = points[3, 0] - points[0, 0]
            if width < 1e-3:
                continue
            right, left = points[1] - points[0], points[3] - points[2]
            # Like the curves do, so that time never runs backwards.
            scale = min(1, width / max(abs(right[0]) + abs(left[0]), 1e-6))
            points[1], points[2] = points[0] + right * scale, points[3] - left * scale
            t = np.linspace(0, 1, 256)[:, None]
            curve = ((1 - t)**3 * points[0] + 3 * (1 - t)**2 * t * points[1] +
                     3 * (1 - t) * t**2 * points[2] + t**3 * points[3])
            inside = (frames > a.co.x) & (frames < b.co.x)
            offsets[inside] = np.interp(frames[inside], curve[:, 0], curve[:, 1]) - [
                fc.evaluate(frame) for frame in frames[inside]]
        if offsets.any():
            result[fc] = offsets
    return result


def _calculate(obj, scene, view_layer, bag, store):
    """Call store(curve, start, offsets) for every curve that changes."""
    import numpy as np

    weights = _mass_weights(obj)
    hips, hip_curves = _find_hips(obj, bag, weights)
    if hips is None:
        return
    runs = _runs(hip_curves)
    if not runs:
        return
    legs = _find_legs(obj, hips)
    leg_curves = [_location_curves(bag, control) for _joint, control, _length in legs]
    leg_length = (max(length for _j, _c, length in legs) if legs else
                  max(obj.dimensions.z * 0.5, 0.1)) * obj.matrix_world.median_scale
    reach = [length * obj.matrix_world.median_scale for _j, _c, length in legs]

    foot_keys = [round(key.co.x) for curves in leg_curves for fc in curves.values()
                 for key in fc.keyframe_points]
    start = min([runs[0][0][0], *foot_keys]) - 1
    end = max([runs[-1][-1][0], *foot_keys]) + 1
    frames_num = end - start + 1
    smooth = _smooth_offsets(bag, hips, runs, start, frames_num)
    for fc, offsets in smooth.items():
        store(fc, start, offsets)
    base = _Samples(obj, scene, view_layer, start, end)

    swings = [_swings(curves, base.head(control.name), start, 0.002 * leg_length)
              for curves, (_joint, control, _length) in zip(leg_curves, legs)]
    flights = _flights(legs, swings, base)
    planted = np.ones((len(legs), frames_num), bool)
    for row, ranges in zip(planted, swings):
        for a, b in ranges:
            row[a - start + 1:b - start] = False

    fps = scene.render.fps / scene.render.fps_base
    gravity = -scene.gravity[2] if scene.use_gravity and scene.gravity[2] < -0.01 else 9.81
    gravity /= scene.unit_settings.scale_length

    base_center = base.mass_center(obj, weights)
    wanted = base_center.copy()
    still = np.ones(frames_num, bool)
    strength = np.ones(frames_num)
    inside_flight = np.zeros(frames_num, bool)
    for a, b in flights:
        inside_flight[a - start + 1:b - start] = True
    corners = np.stack([p for _joint, control, _length in legs
                        for p in (base.head(control.name), base.tail(control))], 1) if legs else None

    for run in runs:
        first, last = run[0][0] - start, run[-1][0] - start
        frames = np.arange(first - 1, last + 2)
        airborne = inside_flight[frames].copy()
        airborne[[0, 1, -2, -1]] = False
        fixed = np.zeros(len(frames), bool)
        fixed[[0, 1, -2, -1]] = True
        for frame, _strength in run:
            # In the air the pose is kept, but the fall decides how high the body is.
            if not inside_flight[frame - start]:
                fixed[frame - start - first + 1] = True
        supports = []
        if legs:
            states = planted[:, frames]
            for state in {tuple(column) for column in states.T}:
                if not any(state):
                    continue
                match = (states == np.array(state)[:, None]).all(0) & ~airborne
                match[[0, -1]] = False
                local = np.nonzero(match)[0]
                feet = [c for i, on in enumerate(state) if on for c in (2 * i, 2 * i + 1)]
                supports.append((local, corners[frames[local]][:, feet]))
        path = _solve_path(base_center[frames], fixed, airborne, supports, 1 / fps, gravity,
                           leg_length)
        wanted[frames[1:-1]] = path[1:-1]
        still[frames[1:-1]] = fixed[1:-1]
        keys = np.array(run, float)
        strength[first:last + 1] = np.interp(np.arange(first, last + 1) + start, *keys.T)

    # Move the hips until the center of mass follows the path. In the air everything moves along.
    hip_offset = wanted - base_center
    foot_offset = np.zeros_like(hip_offset)

    def apply(factor):
        channels = base.to_channels(obj, hips, hip_offset * factor[:, None])
        offsets = {fc: values * factor for fc, values in smooth.items()}
        for axis, fc in hip_curves.items():
            offsets[fc] = offsets.get(fc, 0) + channels[:, axis]
        for fc, values in offsets.items():
            store(fc, start, values)
        foot = foot_offset * factor[:, None]
        if flights:
            for (_joint, control, _length), curves in zip(legs, leg_curves):
                channels = base.to_channels(obj, control, foot)
                for axis, fc in curves.items():
                    store(fc, start, channels[:, axis])

    for a, b in flights:
        part = slice(a - start, b - start + 1)
        fade = np.linspace(0, 1, b - a + 1)[:, None]
        offset = hip_offset[part]
        foot_offset[part] = offset - offset[0] * (1 - fade) - offset[-1] * fade

    def keep_in_reach():
        """The feet stay on the ground, so the hips can not go further than the legs reach."""
        hip_offset[still] = 0
        lower = np.zeros(frames_num)
        for (joint, control, _length), on, length in zip(legs, planted, reach):
            away = base.head(joint) - base.head(control.name)
            allowed = np.maximum(length * 0.998, np.linalg.norm(away, axis=1))
            moved = away + hip_offset
            highest = np.sqrt(np.maximum(allowed**2 - (moved[:, :2]**2).sum(1), 0))
            lower = np.maximum(lower, np.where(on, moved[:, 2] - highest, 0))
        # Bend the knees over a few frames, not all at once.
        reached = np.pad(lower, 2 * SOFT_FRAMES)
        reached = np.lib.stride_tricks.sliding_window_view(reached, 2 * SOFT_FRAMES + 1).max(1)
        bell = np.hanning(2 * SOFT_FRAMES + 3)[1:-1]
        soft = np.convolve(reached, bell / bell.sum(), 'valid')
        kept = np.nonzero(still | inside_flight)[0]
        distance = np.abs(np.arange(frames_num)[:, None] - kept).min(1)
        fade = np.clip(distance / (SOFT_FRAMES + 1), 0, 1)
        soft *= fade * fade * (3 - 2 * fade)
        hip_offset[:, 2] -= np.maximum(soft, lower)

    for _ in range(3):
        keep_in_reach()
        apply(np.ones(frames_num))
        center = _Samples(obj, scene, view_layer, start, end).mass_center(obj, weights)
        error = wanted - center
        if np.abs(error[~still]).max(initial=0) < 0.002 * leg_length:
            break
        hip_offset += error
    keep_in_reach()
    apply(strength)


def solve(obj, scene, view_layer):
    """Calculate the Physics keys of the armature again, or clear the result without any."""
    bag = _channelbag(obj)
    if bag is None:
        return
    frame = scene.frame_current_final
    before = {fc: fc.evaluate(frame) for fc in bag.fcurves}
    result = {}
    for fc in bag.fcurves:
        if fc.has_physics_offsets:
            fc.physics_offsets_set(0, (), update_pose=False)

    def store(fc, start, offsets):
        result[fc] = start, offsets
        fc.physics_offsets_set(start, offsets, update_pose=False)

    try:
        _calculate(obj, scene, view_layer, bag, store)
    finally:
        # Poses that have no keys yet are only discarded when the body really moves.
        if any(abs(fc.evaluate(frame) - value) > 1e-5 for fc, value in before.items()):
            for fc in bag.fcurves:
                start, offsets = result.get(fc, (0, ()))
                fc.physics_offsets_set(start, offsets, update_pose=True)
                break


def _refresh(actions, scene, view_layer, force=False):
    global _solving
    if _solving:
        return
    changed = {}
    for action in actions:
        keys = action.physics_keys_hash()
        if keys != _solved.get(action.session_uid, 0) or (force and keys):
            changed[action] = keys
    if not changed:
        return
    _solving = True
    try:
        for obj in bpy.data.objects:
            adt = obj.animation_data
            if obj.type == 'ARMATURE' and adt and adt.action in changed and adt.action.is_editable:
                solve(obj, scene, view_layer)
    finally:
        for action in changed:
            _solved[action.session_uid] = action.physics_keys_hash()
        _solving = False


@persistent
def _on_update(scene, depsgraph):
    actions = [update.id.original for update in depsgraph.updates
               if isinstance(update.id, bpy.types.Action)]
    if actions:
        _refresh(actions, scene, depsgraph.view_layer)


@persistent
def _on_undo(scene, _depsgraph=None):
    _refresh(bpy.data.actions, scene, bpy.context.view_layer, force=True)


@persistent
def _on_load(_path):
    # The result is saved in the file, but another version may have calculated it.
    _solved.clear()
    _refresh(bpy.data.actions, bpy.context.scene, bpy.context.view_layer, force=True)


# ------------------------------------------------------------------------------------------------
# Strength of keys that are already Physics keys.

def _selected_keys(context):
    return [key for key in (context.selected_editable_keyframes or ())
            if isinstance(key, bpy.types.Keyframe) and key.type == 'PHYSICS']


class ACTION_OT_physics_strength(bpy.types.Operator):
    """Set how much weight shapes the motion of the selected Physics keys"""
    bl_idname = "action.physics_strength"
    bl_label = "Physics Strength"
    bl_options = {'REGISTER', 'UNDO'}

    strength: bpy.props.FloatProperty(
        name="Strength", description="Zero keeps the animated curve", subtype='FACTOR',
        min=0, max=1, default=1)

    def invoke(self, context, _event):
        keys = _selected_keys(context)
        if not keys:
            self.report({'WARNING'}, "Select Physics keys first")
            return {'CANCELLED'}
        self.strength = keys[0].physics_strength
        return context.window_manager.invoke_props_popup(self, _event)

    def execute(self, context):
        for key in _selected_keys(context):
            key.physics_strength = self.strength
        return {'FINISHED'}


def _draw_strength(self, context):
    """For the key menus, only there when it can do something."""
    if _selected_keys(context):
        self.layout.separator()
        self.layout.operator("action.physics_strength", text="Physics Strength...")


_menus = "DOPESHEET_MT_key", "DOPESHEET_MT_context_menu", "GRAPH_MT_key", "GRAPH_MT_context_menu"

_handlers = (
    (bpy.app.handlers.depsgraph_update_post, _on_update),
    (bpy.app.handlers.undo_post, _on_undo),
    (bpy.app.handlers.redo_post, _on_undo),
    (bpy.app.handlers.load_post, _on_load),
)


def register():
    bpy.utils.register_class(ACTION_OT_physics_strength)
    for handlers, function in _handlers:
        handlers.append(function)
    for menu in _menus:
        getattr(bpy.types, menu).append(_draw_strength)


def unregister():
    for menu in _menus:
        getattr(bpy.types, menu).remove(_draw_strength)
    for handlers, function in _handlers:
        handlers.remove(function)
    bpy.utils.unregister_class(ACTION_OT_physics_strength)
