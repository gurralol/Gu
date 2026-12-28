# SPDX-License-Identifier: GPL-2.0-or-later
"""File-local controls and curves for bundled mesh sculpt presets."""
import json
import os

import bpy
from bpy.app.handlers import persistent
from bpy.props import BoolProperty, EnumProperty

DEFAULTS = "_bp_sculpt_defaults"
SETTINGS = "_bp_sculpt_settings"
# Only restore sculpt controls, never ID properties, asset identity or arbitrary RNA paths.
CONTROLS = """
    use_unified_size use_unified_strength use_locked_size size unprojected_size strength
    use_pressure_size use_pressure_strength use_pressure_spacing spacing jitter jitter_absolute
    use_pressure_jitter use_smooth_stroke smooth_stroke_radius smooth_stroke_factor
    stroke_method input_samples falloff_shape curve_distance_falloff_preset hardness
    auto_smooth_factor normal_radius_factor area_radius_factor
    tilt_strength_factor crease_pinch_factor plane_offset use_offset_pressure plane_trim use_plane_trim
    plane_depth plane_height normal_weight rake_factor pose_offset topology_rake_factor
    minimum_distance rate dash_ratio boundary_offset disconnected_distance_max
    multiplane_scrape_angle use_multiplane_scrape_dynamic use_multiplane_scrape_planes_preview
    use_pose_ik_anchored use_pose_lock_rotation invert_to_scrape_fill falloff_angle
    height use_persistent use_original_normal use_original_plane use_frontface
    tip_roundness tip_scale_x stabilize_normal stabilize_plane clay_pressure_smoothing
    clay_normal_limit sculpt_plane smooth_deform_type deform_target
    use_grab_active_vertex use_grab_silhouette use_connected_only elastic_deform_type
    elastic_deform_volume_preservation surface_smooth_shape_preservation
    surface_smooth_current_vertex surface_smooth_iterations
    cloth_mass cloth_damping cloth_sim_limit cloth_sim_falloff cloth_constraint_softbody_strength
    cloth_deform_type cloth_force_falloff_type cloth_simulation_area_type use_cloth_collision
    use_cloth_pin_simulation_boundary
""".split()
GROUPS = ("sculpt_settings", "mesh_automasking_settings")
_pending = {}


def controls(brush):
    if brush.name == "SculptGL Clay":
        # Explicit edits can override the preset's size-only pressure response.
        for name in ("use_smooth_pressure", "use_pressure_area_radius", "use_hardness_pressure",
                     "use_pressure_masking"):
            yield name, brush, name
    for name in CONTROLS:
        if hasattr(brush, name):
            yield name, brush, name
    for group in GROUPS:
        settings = getattr(brush, group)
        for prop in settings.bl_rna.properties:
            if not prop.is_readonly and prop.type in {'BOOLEAN', 'ENUM', 'INT', 'FLOAT'} and not getattr(prop, "is_array", False):
                yield group + "." + prop.identifier, settings, prop.identifier


def values(brush):
    return {key: getattr(owner, name) for key, owner, name in controls(brush)}


def _preset_curves(brush):
    # Clay is the public asset copied from the original Soft Clay preset.
    if brush.name == "SculptGL Clay":
        yield "curve_distance_falloff", brush.curve_distance_falloff
        yield "curve_hardness", brush.curve_hardness
        return
    if brush.name not in {"Clay", "Soft Clay", "Clay Buildup"}:
        return
    keys = ("curve_size", "curve_strength")
    if brush.name in {"Clay", "Soft Clay"}:
        keys += ("curve_distance_falloff",)
    for key in keys:
        mapping = getattr(brush, key)
        if mapping and mapping.curves:
            yield key, mapping


def _points(mapping):
    return [[*point.location, point.handle_type] for point in mapping.curves[0].points]


def _valid_points(data):
    # Validate the whole shape before mutating RNA. Bound repeated point allocations on file load.
    if not isinstance(data, list) or not 2 <= len(data) <= 1024:
        return False
    last_x = -1
    for point in data:
        if not isinstance(point, list) or len(point) != 3:
            return False
        x, y, handle = point
        if (type(x) not in (int, float) or type(y) not in (int, float) or
                not (0 <= x <= 1 and x > last_x and 0 <= y <= 1) or
                handle not in ('AUTO', 'AUTO_CLAMPED', 'VECTOR')):
            return False
        last_x = x
    return True


def _restore_points(mapping, data):
    if _points(mapping) == data:
        return
    # Resizing the collection invalidates individual point references.
    points = mapping.curves[0].points
    while len(points) > len(data):
        points.remove(points[1])
    for x, y, _ in data[len(points):]:
        points.new(x, y)
    for point, (x, y, handle) in zip(points, data):
        point.location = x, y
        point.handle_type = handle
    mapping.update()


def stamp_defaults(brush):
    defaults = values(brush)
    defaults.update((key, _points(mapping)) for key, mapping in _preset_curves(brush))
    brush[DEFAULTS] = json.dumps(defaults, separators=(',', ':'))


def _defaults(brush):
    try:
        data = json.loads(brush[DEFAULTS])
    except (ValueError, TypeError, RecursionError):
        return {}
    if not isinstance(data, dict):
        return {}
    if brush.name == "SculptGL Clay":
        # Older bundled libraries predate the optional filters. Include their DNA defaults
        # so the first edit also round-trips before the library is regenerated.
        for prop in brush.sculpt_settings.bl_rna.properties:
            if prop.identifier.startswith(("sculptgl_", "use_sculptgl_")):
                data.setdefault("sculpt_settings." + prop.identifier, prop.default)
    return data


def bundled(brush):
    library = brush.library
    if not library or DEFAULTS not in brush or library.packed_file:
        return False
    # A linked copy of a previous library can have exactly the same file and brush names.
    # Only the installed assets participate in the scene's name-keyed preset settings.
    installed = os.path.join(bpy.utils.system_resource('DATAFILES'),
                             "assets", "brushes", "blendphys_sculpt.blend")
    path = bpy.path.abspath(library.filepath, library=library.parent)
    try:
        return path == installed or os.path.samefile(path, installed)
    except OSError:
        return False


def restore_pending(brush):
    if brush.name in _pending:
        restore(brush)


def restore(brush):
    if not bundled(brush):
        return
    defaults = _defaults(brush)
    edits = _pending.pop(brush.name, {})
    if not isinstance(edits, dict):
        edits = {}
    for key, owner, name in controls(brush):
        if key not in defaults:
            continue
        value = edits.get(key, defaults[key])
        if getattr(owner, name) != value:
            try:
                setattr(owner, name, value)
            except (TypeError, ValueError, OverflowError):
                # An enum item may no longer be valid in a newer version.
                continue
    for key, mapping in _preset_curves(brush):
        original = defaults.get(key)
        if _valid_points(original):
            # Also reset curves retained from a previous file when this one has no edit.
            shape = edits.get(key)
            _restore_points(mapping, shape if _valid_points(shape) else original)


@persistent
def load_settings(_):
    from .sculpt_families import BY_NAME, CHOICES, PRIMARY, PREFIX, active
    _pending.clear()
    scene = bpy.context.scene
    if not scene:
        return
    try:
        data = json.loads(scene.get(SETTINGS, "{}"))
        if isinstance(data, dict):
            _pending.update(data)
    except (ValueError, TypeError, RecursionError):
        pass
    for workspace in bpy.data.workspaces:
        choices = workspace.get(CHOICES)
        if hasattr(choices, "get") and choices.get("Pinch") == "Carve":
            if "Crease" not in choices:
                choices["Crease"] = "Carve"
            del choices["Pinch"]
    # Load edited presets before the tool system resolves the active brush.
    # Also load its shelf brush for the original thumbnail on a fresh launch.
    names = set(_pending).intersection(set(BY_NAME) | set(PRIMARY))
    if scene.tool_settings.sculpt:
        current = active(bpy.context)
        family = BY_NAME.get(current)
        if family in PRIMARY and current != PRIMARY[family][0]:
            names.add(family)
    for name in sorted(names):
        bpy.ops.brush.asset_activate(asset_library_type='ESSENTIALS',
                                     relative_asset_identifier=PREFIX + name,
                                     preload_sculpt_preset=True)
    # Blender may retain live editable assets from the previously opened file.
    for brush in bpy.data.brushes:
        if bundled(brush):
            restore(brush)


@persistent
def save_settings(_):
    data = _pending.copy()
    for brush in bpy.data.brushes:
        if bundled(brush):
            defaults = _defaults(brush)
            if not defaults:
                continue
            changes = {key: value for key, value in values(brush).items()
                       if key in defaults and defaults[key] != value}
            for key, mapping in _preset_curves(brush):
                if _valid_points(defaults.get(key)):
                    points = _points(mapping)
                    if points != defaults[key] and _valid_points(points):
                        changes[key] = points
            if changes:
                data[brush.name] = changes
    # Brushes belong to the whole file, regardless of which scene opens first.
    payload = json.dumps(data, separators=(',', ':'))
    for scene in bpy.data.scenes:
        if not scene.library:
            if data:
                scene[SETTINGS] = payload
            elif SETTINGS in scene:
                del scene[SETTINGS]


def seed_shift(scene, context):
    if scene.use_unified_shift_smooth and not scene.is_property_set("unified_shift_smooth"):
        brush = context.tool_settings.sculpt.brush
        if brush:
            scene.unified_shift_smooth = brush.sculpt_settings.shift_mode


def register():
    modes = bpy.types.BrushSculptSettings.bl_rna.properties["shift_mode"].enum_items
    bpy.types.Scene.unified_shift_smooth = EnumProperty(
        name="Shift Smooth", items=[(m.identifier, m.name, m.description, m.value) for m in modes])
    bpy.types.Scene.use_unified_shift_smooth = BoolProperty(
        name="Unified Shift Smooth", description="Use one Shift Smooth preset for all sculpt brushes",
        update=seed_shift)
    bpy.app.handlers.load_post.append(load_settings)
    bpy.app.handlers.save_pre.append(save_settings)


def unregister():
    bpy.app.handlers.load_post.remove(load_settings)
    bpy.app.handlers.save_pre.remove(save_settings)
    del bpy.types.Scene.use_unified_shift_smooth
    del bpy.types.Scene.unified_shift_smooth
