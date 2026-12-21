/* SPDX-FileCopyrightText: 2023 Blender Authors
 *
 * SPDX-License-Identifier: GPL-2.0-or-later */

#include "sculpt_intern.hh"

#include "BLI_math_geom_c.hh"
#include "BLI_math_matrix_types.hh"
#include "BLI_vector.hh"

#include "DEG_depsgraph.hh"
#include "DEG_depsgraph_query.hh"

#include "BKE_brush.hh"
#include "BKE_colortools.hh"
#include "BKE_context.hh"
#include "BKE_crazyspace.hh"
#include "BKE_curves.hh"
#include "BKE_geometry_set.hh"
#include "BKE_groom_preview.hh"
#include "BKE_mesh.hh"
#include "BKE_mesh_runtime.hh"
#include "BKE_paint.hh"
#include "BKE_paint_types.hh"

#include "DNA_brush_enums.h"
#include "DNA_brush_types.h"
#include "DNA_curves_types.h"
#include "DNA_object_types.h"
#include "DNA_screen_types.h"
#include "DNA_view3d_types.h"

#include "ED_screen.hh"
#include "ED_view3d.hh"

#include "WM_api.hh"

#include <numeric>

/**
 * The code below uses a prefix naming convention to indicate the coordinate space:
 * `cu`: Local space of the curves object that is being edited.
 * `su`: Local space of the surface object.
 * `wo`: World space.
 * `re`: 2D coordinates within the region.
 */

namespace blender::ed::sculpt_paint {

using bke::CurvesGeometry;

/* Projected falloff ignores distance along the view. */
void physical_comb_sweep(bke::GroomPreview &preview,
                         const CurvesGeometry &curves,
                         const CombSample &from,
                         const CombSample &to,
                         const Brush *brush,
                         const float3 &view_axis,
                         FunctionRef<bool(const float3 &)> visible)
{
  const bool projected = brush && brush->falloff_shape == PAINT_FALLOFF_SHAPE_TUBE;
  const float distance = math::distance(from.center, to.center);
  const float spacing = std::max(1e-6f, std::min(from.radius, to.radius) * 0.2f);
  if (!std::isfinite(distance) || distance == 0 || curves.offsets() != preview.offsets.as_span()) {
    return;
  }
  /* Fade targets that leave the footprint. Touched points renew their pins below. */
  preview.release_comb();
  const bool grab = preview.tool == bke::GroomTool::Grab;
  if (grab && preview.grabbing) {
    for (const int i : preview.grabbed.index_range()) {
      if (preview.grabbed[i] > 0) {
        preview.comb_point(i, to.center - from.center, preview.grabbed[i], to.radius);
      }
    }
    return;
  }
  if (grab) {
    preview.grabbing = true;
    preview.grabbed.fill(0);
  }
  /* Midpoint integration keeps the impulse proportional to distance traveled, including
   * when a single mouse event crosses the entire diameter. Bound work on cursor jumps. */
  const int steps = grab ? 1 : int(std::clamp(std::ceil(distance / spacing), 1.0f, 64.0f));
  const float3 delta = (to.center - from.center) / float(steps);
  const VArray<float> selection = *curves.attributes().lookup_or_default<float>(
      ".selection", bke::AttrDomain::Point, 1.0f);
  CurveMapping *falloff = brush ? brush->curves_sculpt_settings->curve_parameter_falloff : nullptr;
  if (falloff) {
    BKE_curvemapping_init(falloff);
  }
  const Span<float3> positions = preview.positions;
  const OffsetIndices points_by_curve = curves.points_by_curve();
  for (const int curve : curves.curves_range()) {
    const IndexRange points = points_by_curve[curve];
    float length = 0;
    for (const int i : points.drop_front(1)) {
      length += math::distance(positions[i - 1], positions[i]);
    }
    float arc = 0;
    for (const int i : points.drop_front(1)) {
      arc += math::distance(positions[i - 1], positions[i]);
      /* The root and its tangent belong to the surface binding. */
      if (i < points.start() + 2 || selection[i] <= 0 || length == 0) {
        continue;
      }
      const float mask = selection[i] *
                         (falloff ? BKE_curvemapping_evaluateF(falloff, 0, arc / length) : 1.0f);
      for (const int step : IndexRange(steps)) {
        const float u = grab ? 0.0f : (step + 0.5f) / steps;
        const float3 center = math::interpolate(from.center, to.center, u);
        const float radius = math::interpolate(from.radius, to.radius, u);
        const float strength = math::interpolate(from.strength, to.strength, u);
        float influence = 0;
        /* Share each segment hit between endpoints. Use the strongest adjacent hit
         * so a shared vertex never gets twice the displacement. */
        for (const int j : {i - 1, i + 1}) {
          if (j >= points.one_after_last()) {
            continue;
          }
          auto project = [&](const float3 &p) {
            return projected ? p - view_axis * math::dot(p - center, view_axis) : p;
          };
          float3 closest;
          const float t = closest_to_line_segment_v3(
              closest, center, project(positions[i]), project(positions[j]));
          const float d = math::distance(center, closest);
          if (d >= radius || t == 1 || !visible(math::interpolate(positions[i], positions[j], t)))
          {
            continue;
          }
          const float radial = brush ? BKE_brush_curve_strength_clamped(brush, d, radius) :
                                       1.0f - smoothstep(0.0f, radius, d);
          influence = std::max(influence, (1 - t) * radial);
        }
        const float weight = std::clamp(mask * strength * influence, 0.0f, 1.0f);
        if (weight > 0) {
          float3 movement = delta;
          if (grab) {
            preview.grabbed[i] = weight;
          }
          const float travel = math::length(delta);
          const float3 offset = positions[i] - center;
          const float3 side = math::normalize(math::cross(view_axis, delta));
          switch (preview.tool) {
            case bke::GroomTool::Part: {
              /* Use the root side for the whole lock so curls cannot cross the part twice. */
              const float d = math::dot(positions[points.first()] - center, side);
              movement = d == 0 ? float3(0) : side * std::copysign(travel, d);
              break;
            }
            case bke::GroomTool::Clump:
              movement = -offset * std::min(1.0f, travel / radius);
              break;
            case bke::GroomTool::Fluff:
              movement = math::normalize(offset) * travel;
              break;
            case bke::GroomTool::Flatten:
              movement = -view_axis * math::dot(offset, view_axis) *
                         std::min(1.0f, travel / radius);
              break;
            case bke::GroomTool::Smooth:
            case bke::GroomTool::Relax: {
              const int span = preview.tool == bke::GroomTool::Smooth ? 2 : 1;
              const int a = std::max<int>(i - span, points.first());
              const int b = std::min<int>(i + span, points.last());
              const float3 midpoint = (positions[a] + positions[b]) * 0.5f;
              movement = (midpoint - positions[i]) * std::min(1.0f, travel / radius);
              break;
            }
            default:
              break;
          }
          if (math::length_squared(movement) == 0) {
            continue;
          }
          preview.comb_point(i, movement, weight, radius);
        }
      }
    }
  }
}

class PhysicalCombOperation final : public CurvesSculptStrokeOperation {
  ViewDepths *depths_ = nullptr;
  std::optional<CombSample> previous_;

 public:
  ~PhysicalCombOperation() override
  {
    if (depths_) {
      ED_view3d_depths_free(depths_);
    }
  }

  void on_stroke_extended(const PaintStroke &stroke, const StrokeExtension &extension) override
  {
    auto &preview = stroke.paint->runtime->physical_groom;
    const CurvesGeometry &curves = id_cast<const Curves *>(stroke.object->data)->geometry.wrap();
    if (!preview || preview->object_uid != stroke.object->id.session_uid ||
        curves.offsets() != preview->offsets.as_span())
    {
      return;
    }
    const ViewContext &vc = stroke.vc;
    if (!depths_) {
      view3d_operator_needs_gpu(stroke.evil_C);
      ED_view3d_depth_override(
          vc.depsgraph, vc.region, vc.v3d, stroke.object, V3D_DEPTH_ALL, false, &depths_);
    }
    auto visible = [&](const float3 &point) {
      float3 screen;
      ED_view3d_project_v3(vc.region, point, screen);
      float depth;
      if (!(screen.x >= 0 && screen.x < vc.region->winx && screen.y >= 0 &&
            screen.y < vc.region->winy && screen.z >= 0 && screen.z <= 1))
      {
        return false;
      }
      if (!depths_ || !ED_view3d_depth_read_cached(depths_, int2(screen.xy()), 0, &depth) ||
          screen.z <= depth)
      {
        return true;
      }
      /* Allow the guide's own rasterized width without a depth bias tied to clip range. */
      const float pixel = ED_view3d_pixel_size(vc.rv3d, point);
      ED_view3d_project_v3(vc.region, point + float3(vc.rv3d->viewinv[2]) * pixel, screen);
      return screen.z <= depth;
    };
    const float2 mouse = extension.mouse_position;
    const float radius = brush_radius_get(*stroke.paint, *stroke.brush, extension);
    float3 anchor;
    if (!previous_) {
      /* Choose a depth from a visible, selectable segment of the simulated guides.
       * Keep that plane for the drag so crossing a different guide cannot jump in depth. */
      const VArray<float> selection = *curves.attributes().lookup_or_default<float>(
          ".selection", bke::AttrDomain::Point, 1.0f);
      const OffsetIndices ranges = curves.points_by_curve();
      float best = radius;
      bool found = false;
      for (const int curve : curves.curves_range()) {
        const IndexRange points = ranges[curve];
        for (const int i : points.drop_front(2)) {
          if (selection[i] <= 0 && (i == points.start() + 2 || selection[i - 1] <= 0)) {
            continue;
          }
          const float3 a = preview->positions[i - 1], b = preview->positions[i];
          float2 p, q, closest;
          if (ED_view3d_project_float_global(vc.region, a, p, V3D_PROJ_TEST_CLIP_NEAR) !=
                  V3D_PROJ_RET_OK ||
              ED_view3d_project_float_global(vc.region, b, q, V3D_PROJ_TEST_CLIP_NEAR) !=
                  V3D_PROJ_RET_OK)
          {
            continue;
          }
          const float t = closest_to_line_segment_v2(closest, mouse, p, q);
          const float d = math::distance(closest, mouse);
          if (d >= best) {
            continue;
          }
          /* Convert the projected segment parameter back to world space. */
          const float wa = ED_view3d_calc_zfac(vc.rv3d, a);
          const float wb = ED_view3d_calc_zfac(vc.rv3d, b);
          const float3 hit = math::interpolate(a, b, t * wa / ((1 - t) * wb + t * wa));
          if (visible(hit)) {
            best = d;
            anchor = hit;
            found = true;
          }
        }
      }
      if (!found) {
        return;
      }
    }
    else {
      anchor = previous_->center;
    }
    CombSample sample;
    float3 edge;
    ED_view3d_win_to_3d(vc.v3d, vc.region, anchor, mouse, sample.center);
    ED_view3d_win_to_3d(vc.v3d, vc.region, anchor, mouse + float2(radius, 0), edge);
    sample.radius = math::distance(edge, sample.center);
    sample.strength = brush_strength_get(*stroke.paint, *stroke.brush, extension);
    if (previous_) {
      const float3 axis = math::normalize(float3(vc.rv3d->viewinv[2]));
      physical_comb_sweep(*preview, curves, *previous_, sample, stroke.brush, axis, visible);
    }
    previous_ = sample;
  }
};

std::unique_ptr<CurvesSculptStrokeOperation> new_physical_comb_operation()
{
  return std::make_unique<PhysicalCombOperation>();
}

/**
 * Moves individual points under the brush and does a length preservation step afterwards.
 */
class CombOperation : public CurvesSculptStrokeOperation {
 private:
  /** Last mouse position. */
  float2 brush_pos_last_re_;

  /** Only used when a 3D brush is used. */
  CurvesBrush3D brush_3d_;

  /** Solver for length and collision constraints. */
  CurvesConstraintSolver constraint_solver_;

  Array<float> curve_lengths_;

  friend struct CombOperationExecutor;

 public:
  void on_stroke_extended(const PaintStroke &stroke,
                          const StrokeExtension &stroke_extension) override;
};

/**
 * Utility class that actually executes the update when the stroke is updated. That's useful
 * because it avoids passing a very large number of parameters between functions.
 */
struct CombOperationExecutor {
  CombOperation *self_ = nullptr;
  CurvesSculptCommonContext ctx_;

  CurvesSculpt *curves_sculpt_ = nullptr;
  const Brush *brush_ = nullptr;
  float brush_radius_base_re_;
  float brush_radius_factor_;
  float brush_strength_;

  Object *curves_ob_orig_ = nullptr;
  Curves *curves_id_orig_ = nullptr;
  CurvesGeometry *curves_orig_ = nullptr;

  VArray<float> point_factors_;
  IndexMaskMemory selected_curve_memory_;
  IndexMask curve_selection_;

  float2 brush_pos_prev_re_;
  float2 brush_pos_re_;
  float2 brush_pos_diff_re_;

  CurvesSurfaceTransforms transforms_;

  CombOperationExecutor(const PaintStroke &stroke) : ctx_(stroke) {}

  void execute(CombOperation &self, const StrokeExtension &stroke_extension)
  {
    self_ = &self;

    BLI_SCOPED_DEFER([&]() { self_->brush_pos_last_re_ = stroke_extension.mouse_position; });

    curves_ob_orig_ = ctx_.object;
    curves_id_orig_ = id_cast<Curves *>(curves_ob_orig_->data);
    curves_orig_ = &curves_id_orig_->geometry.wrap();
    if (curves_orig_->is_empty()) {
      return;
    }

    curves_sculpt_ = ctx_.scene->toolsettings->curves_sculpt;
    brush_ = BKE_paint_brush_for_read(&curves_sculpt_->paint);
    brush_radius_base_re_ = BKE_brush_radius_get(&curves_sculpt_->paint, brush_);
    brush_radius_factor_ = brush_radius_factor(*brush_, stroke_extension);
    brush_strength_ = brush_strength_get(curves_sculpt_->paint, *brush_, stroke_extension);

    const eBrushFalloffShape falloff_shape = eBrushFalloffShape(brush_->falloff_shape);

    transforms_ = CurvesSurfaceTransforms(*curves_ob_orig_, curves_id_orig_->surface);

    point_factors_ = *curves_orig_->attributes().lookup_or_default<float>(
        ".selection", bke::AttrDomain::Point, 1.0f);
    curve_selection_ = curves::retrieve_selected_curves(*curves_id_orig_, selected_curve_memory_);

    brush_pos_prev_re_ = self_->brush_pos_last_re_;
    brush_pos_re_ = stroke_extension.mouse_position;
    brush_pos_diff_re_ = brush_pos_re_ - brush_pos_prev_re_;

    if (stroke_extension.is_first) {
      if (falloff_shape == PAINT_FALLOFF_SHAPE_SPHERE || (U.uiflag & USER_ORBIT_SELECTION)) {
        this->initialize_spherical_brush_reference_point();
      }
      self_->constraint_solver_.initialize(*curves_orig_,
                                           curve_selection_,
                                           curves_id_orig_->flag & CV_SCULPT_COLLISION_ENABLED,
                                           curves_id_orig_->surface_collision_distance);

      self_->curve_lengths_.reinitialize(curves_orig_->curves_num());
      const Span<float> segment_lengths = self_->constraint_solver_.segment_lengths();
      const OffsetIndices points_by_curve = curves_orig_->points_by_curve();
      curve_selection_.foreach_segment(
          [&](const IndexMaskSegment segment) {
            for (const int curve_i : segment) {
              const IndexRange points = points_by_curve[curve_i];
              const Span<float> lengths = segment_lengths.slice(points.drop_back(1));
              self_->curve_lengths_[curve_i] = std::accumulate(
                  lengths.begin(), lengths.end(), 0.0f);
            }
          },
          exec_mode::grain_size(512));
      /* Combing does nothing when there is no mouse movement, so return directly. */
      return;
    }

    Array<bool> changed_curves(curves_orig_->curves_num(), false);

    if (falloff_shape == PAINT_FALLOFF_SHAPE_TUBE) {
      this->comb_projected_with_symmetry(changed_curves);
    }
    else if (falloff_shape == PAINT_FALLOFF_SHAPE_SPHERE) {
      this->comb_spherical_with_symmetry(changed_curves);
    }
    else {
      BLI_assert_unreachable();
    }

    const Mesh *surface = curves_id_orig_->surface && curves_id_orig_->surface->type == OB_MESH ?
                              id_cast<Mesh *>(curves_id_orig_->surface->data) :
                              nullptr;

    IndexMaskMemory memory;
    const IndexMask changed_curves_mask = IndexMask::from_bools(changed_curves, memory);
    self_->constraint_solver_.solve_step(*curves_orig_, changed_curves_mask, surface, transforms_);

    curves_orig_->tag_positions_changed();
    DEG_id_tag_update(&curves_id_orig_->id, ID_RECALC_GEOMETRY);
    WM_main_add_notifier(NC_GEOM | ND_DATA, &curves_id_orig_->id);
    ED_region_tag_redraw(ctx_.region);
  }

  /**
   * Do combing in screen space.
   */
  void comb_projected_with_symmetry(MutableSpan<bool> r_changed_curves)
  {
    const Vector<float4x4> symmetry_brush_transforms = get_symmetry_brush_transforms(
        eCurvesSymmetryType(curves_id_orig_->symmetry));
    for (const float4x4 &brush_transform : symmetry_brush_transforms) {
      this->comb_projected(r_changed_curves, brush_transform);
    }
  }

  void comb_projected(MutableSpan<bool> r_changed_curves, const float4x4 &brush_transform)
  {
    const float4x4 brush_transform_inv = math::invert(brush_transform);

    MutableSpan<float3> positions_cu_orig = curves_orig_->positions_for_write();
    const bke::crazyspace::GeometryDeformation deformation =
        bke::crazyspace::get_evaluated_curves_deformation(*ctx_.depsgraph, *curves_ob_orig_);
    const OffsetIndices points_by_curve = curves_orig_->points_by_curve();

    const float4x4 projection = ED_view3d_ob_project_mat_get(ctx_.rv3d, curves_ob_orig_);

    const float brush_radius_re = brush_radius_base_re_ * brush_radius_factor_;
    const float brush_radius_sq_re = pow2f(brush_radius_re);

    CurveMapping &curve_parameter_falloff_mapping =
        *brush_->curves_sculpt_settings->curve_parameter_falloff;
    BKE_curvemapping_init(&curve_parameter_falloff_mapping);

    const Span<float> segment_lengths = self_->constraint_solver_.segment_lengths();

    curve_selection_.foreach_segment(
        [&](const IndexMaskSegment segment) {
          for (const int curve_i : segment) {
            bool curve_changed = false;
            const IndexRange points = points_by_curve[curve_i];

            const float total_length = self_->curve_lengths_[curve_i];
            const float total_length_inv = math::safe_rcp(total_length);
            float current_length = 0.0f;
            for (const int point_i : points.drop_front(1)) {
              current_length += segment_lengths[point_i - 1];

              const float3 old_pos_cu = deformation.positions[point_i];
              const float3 old_symm_pos_cu = math::transform_point(brush_transform_inv,
                                                                   old_pos_cu);

              /* Find the position of the point in screen space. */
              const float2 old_symm_pos_re = ED_view3d_project_float_v2_m4(
                  ctx_.region, old_symm_pos_cu, projection);

              const float distance_to_brush_sq_re = dist_squared_to_line_segment_v2(
                  old_symm_pos_re, brush_pos_prev_re_, brush_pos_re_);
              if (distance_to_brush_sq_re > brush_radius_sq_re) {
                /* Ignore the point because it's too far away. */
                continue;
              }

              const float distance_to_brush_re = std::sqrt(distance_to_brush_sq_re);
              /* A falloff that is based on how far away the point is from the stroke. */
              const float radius_falloff = BKE_brush_curve_strength(
                  brush_, distance_to_brush_re, brush_radius_re);
              const float curve_parameter = current_length * total_length_inv;
              const float curve_falloff = BKE_curvemapping_evaluateF(
                  &curve_parameter_falloff_mapping, 0, curve_parameter);
              /* Combine the falloff and brush strength. */
              const float weight = brush_strength_ * curve_falloff * radius_falloff *
                                   point_factors_[point_i];

              /* Offset the old point position in screen space and transform it back into 3D space.
               */
              const float2 new_symm_pos_re = old_symm_pos_re + brush_pos_diff_re_ * weight;
              float3 new_symm_pos_wo;
              ED_view3d_win_to_3d(
                  ctx_.v3d,
                  ctx_.region,
                  math::transform_point(transforms_.curves_to_world, old_symm_pos_cu),
                  new_symm_pos_re,
                  new_symm_pos_wo);
              const float3 new_pos_cu = math::transform_point(
                  brush_transform,
                  math::transform_point(transforms_.world_to_curves, new_symm_pos_wo));

              const float3 translation_eval = new_pos_cu - old_pos_cu;
              const float3 translation_orig = deformation.translation_from_deformed_to_original(
                  point_i, translation_eval);
              positions_cu_orig[point_i] += translation_orig;

              curve_changed = true;
            }
            if (curve_changed) {
              r_changed_curves[curve_i] = true;
            }
          }
        },
        exec_mode::grain_size(256));
  }

  /**
   * Do combing in 3D space.
   */
  void comb_spherical_with_symmetry(MutableSpan<bool> r_changed_curves)
  {
    float3 brush_start_wo, brush_end_wo;
    ED_view3d_win_to_3d(
        ctx_.v3d,
        ctx_.region,
        math::transform_point(transforms_.curves_to_world, self_->brush_3d_.position_cu),
        brush_pos_prev_re_,
        brush_start_wo);
    ED_view3d_win_to_3d(
        ctx_.v3d,
        ctx_.region,
        math::transform_point(transforms_.curves_to_world, self_->brush_3d_.position_cu),
        brush_pos_re_,
        brush_end_wo);
    const float3 brush_start_cu = math::transform_point(transforms_.world_to_curves,
                                                        brush_start_wo);
    const float3 brush_end_cu = math::transform_point(transforms_.world_to_curves, brush_end_wo);

    const float brush_radius_cu = self_->brush_3d_.radius_cu * brush_radius_factor_;

    const Vector<float4x4> symmetry_brush_transforms = get_symmetry_brush_transforms(
        eCurvesSymmetryType(curves_id_orig_->symmetry));
    for (const float4x4 &brush_transform : symmetry_brush_transforms) {
      this->comb_spherical(r_changed_curves,
                           math::transform_point(brush_transform, brush_start_cu),
                           math::transform_point(brush_transform, brush_end_cu),
                           brush_radius_cu);
    }
  }

  void comb_spherical(MutableSpan<bool> r_changed_curves,
                      const float3 &brush_start_cu,
                      const float3 &brush_end_cu,
                      const float brush_radius_cu)
  {
    MutableSpan<float3> positions_cu = curves_orig_->positions_for_write();
    const float brush_radius_sq_cu = pow2f(brush_radius_cu);
    const float3 brush_diff_cu = brush_end_cu - brush_start_cu;

    CurveMapping &curve_parameter_falloff_mapping =
        *brush_->curves_sculpt_settings->curve_parameter_falloff;
    BKE_curvemapping_init(&curve_parameter_falloff_mapping);

    const bke::crazyspace::GeometryDeformation deformation =
        bke::crazyspace::get_evaluated_curves_deformation(*ctx_.depsgraph, *curves_ob_orig_);
    const OffsetIndices points_by_curve = curves_orig_->points_by_curve();
    const Span<float> segment_lengths = self_->constraint_solver_.segment_lengths();

    curve_selection_.foreach_segment(
        [&](const IndexMaskSegment segment) {
          for (const int curve_i : segment) {
            bool curve_changed = false;
            const IndexRange points = points_by_curve[curve_i];

            const float total_length = self_->curve_lengths_[curve_i];
            const float total_length_inv = math::safe_rcp(total_length);
            float current_length = 0.0f;
            for (const int point_i : points.drop_front(1)) {
              current_length += segment_lengths[point_i - 1];

              const float3 pos_old_cu = deformation.positions[point_i];

              /* Compute distance to the brush. */
              const float distance_to_brush_sq_cu = dist_squared_to_line_segment_v3(
                  pos_old_cu, brush_start_cu, brush_end_cu);
              if (distance_to_brush_sq_cu > brush_radius_sq_cu) {
                /* Ignore the point because it's too far away. */
                continue;
              }

              const float distance_to_brush_cu = std::sqrt(distance_to_brush_sq_cu);

              /* A falloff that is based on how far away the point is from the stroke. */
              const float radius_falloff = BKE_brush_curve_strength(
                  brush_, distance_to_brush_cu, brush_radius_cu);
              const float curve_parameter = current_length * total_length_inv;
              const float curve_falloff = BKE_curvemapping_evaluateF(
                  &curve_parameter_falloff_mapping, 0, curve_parameter);
              /* Combine the falloff and brush strength. */
              const float weight = brush_strength_ * curve_falloff * radius_falloff *
                                   point_factors_[point_i];

              const float3 translation_eval_cu = weight * brush_diff_cu;
              const float3 translation_orig_cu = deformation.translation_from_deformed_to_original(
                  point_i, translation_eval_cu);

              /* Update the point position. */
              positions_cu[point_i] += translation_orig_cu;
              curve_changed = true;
            }
            if (curve_changed) {
              r_changed_curves[curve_i] = true;
            }
          }
        },
        exec_mode::grain_size(256));
  }

  /**
   * Sample depth under mouse by looking at curves and the surface.
   */
  void initialize_spherical_brush_reference_point()
  {
    std::optional<CurvesBrush3D> brush_3d = sample_curves_3d_brush(*ctx_.depsgraph,
                                                                   *ctx_.region,
                                                                   *ctx_.v3d,
                                                                   *ctx_.rv3d,
                                                                   *curves_ob_orig_,
                                                                   brush_pos_re_,
                                                                   brush_radius_base_re_);
    if (brush_3d.has_value()) {
      self_->brush_3d_ = *brush_3d;
      remember_stroke_position(
          *curves_sculpt_,
          math::transform_point(transforms_.curves_to_world, self_->brush_3d_.position_cu));
    }
  }
};

void CombOperation::on_stroke_extended(const PaintStroke &stroke,
                                       const StrokeExtension &stroke_extension)
{
  CombOperationExecutor executor{stroke};
  executor.execute(*this, stroke_extension);
}

std::unique_ptr<CurvesSculptStrokeOperation> new_comb_operation()
{
  return std::make_unique<CombOperation>();
}

}  // namespace blender::ed::sculpt_paint
