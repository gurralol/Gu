/* SPDX-License-Identifier: GPL-2.0-or-later */

/** \file
 * \ingroup edobj
 */

#include "quad_modifier.hh"

#include "MEM_guardedalloc.h"

#include "BLI_hash_mm2a.hh"
#include "BLI_math_vector_c.hh"
#include "BLI_span.hh"

#include "DNA_modifier_types.h"
#include "DNA_object_types.h"

#include "BKE_modifier.hh"
#include "BKE_report.hh"

#include "DEG_depsgraph.hh"

#include "WM_api.hh"
#include "WM_types.hh"

namespace blender::ed::object::quad {

template<typename T> static uint32_t fingerprint(const std::vector<T> &values)
{
  return BLI_hash_mm2(reinterpret_cast<const uchar *>(values.data()), values.size() * sizeof(T), 0);
}

Options modifier_settings(const QuadRemeshModifierData &data)
{
  Options options;
  options.target = data.target_faces;
  options.quality = data.quality;
  options.strict = data.flag & MOD_QUAD_REMESH_STRICT;
  options.face_sets = data.flag & MOD_QUAD_REMESH_FACE_SETS;
  options.symmetry = data.symmetry - 1;
  options.adaptivity = data.adaptivity;
  options.strength = data.guide_strength;
  return options;
}

Options modifier_options(wmOperator &op, const QuadRemeshModifierData &data, const Surface &input)
{
  Options options = modifier_settings(data);
  if (!data.guide_points_num && !data.weights_num) {
    return options;
  }

  /* Density belongs to individual vertices. A new input may have the same number
   * of vertices in a different order. Strokes also require the original shape. */
  if (data.topology_hash != fingerprint(input.triangles) ||
      (data.weights_num && data.weights_num != int(input.positions.size())))
  {
    BKE_report(op.reports, RPT_WARNING, "Topology changed. Skipping old guides and density paint");
    return options;
  }
  if (data.weights_num) {
    const Span<float> weights = Span(data.weights, data.weights_num).cast<float>();
    options.density.assign(weights.begin(), weights.end());
  }
  if (data.guide_points_num && data.surface_hash != fingerprint(input.positions)) {
    BKE_report(op.reports, RPT_WARNING, "Surface changed. Skipping old guide strokes");
    return options;
  }
  int stroke = -1;
  for (const QuadRemeshGuidePoint &point : Span(data.guide_points, data.guide_points_num)) {
    if (point.stroke != stroke) {
      options.guides.emplace_back();
      stroke = point.stroke;
    }
    options.guides.back().emplace_back(point.co);
  }
  return options;
}

std::optional<Result> saved_preview(const QuadRemeshModifierData &data, const Surface &input)
{
  /* Reopening the controls shouldn't require another solve. Face Sets have no
   * saved fingerprint, so always refresh the preview when they are enabled. */
  if (data.dirty || !data.faces_num || (data.flag & MOD_QUAD_REMESH_FACE_SETS) ||
      data.surface_hash != fingerprint(input.positions) ||
      data.topology_hash != fingerprint(input.triangles))
  {
    return std::nullopt;
  }
  const Span<float3> positions = Span(data.positions, data.verts_num).cast<float3>();
  const Span<int4> faces = Span(data.faces, data.faces_num).cast<int4>();
  Result result;
  result.positions.assign(positions.begin(), positions.end());
  result.faces.assign(faces.begin(), faces.end());
  return result;
}

void store_result(bContext *C,
                  wmOperator &op,
                  Object &source,
                  QuadRemeshModifierData &data,
                  const Surface &input,
                  const Options &options,
                  const Result &result)
{
  /* Only publish a complete, validated result. Both the old cage and its controls
   * remain available throughout a cancelled or unsuccessful solve. */
  BKE_modifier_get_info(eModifierType_QuadRemesh)->free_data(&data.modifier);
  data.verts_num = int(result.positions.size());
  data.faces_num = int(result.faces.size());
  data.positions = MEM_new_array_uninitialized<QuadRemeshVertex>(data.verts_num, __func__);
  data.faces = MEM_new_array_uninitialized<QuadRemeshFace>(data.faces_num, __func__);
  MutableSpan(data.positions, data.verts_num).cast<float3>().copy_from(Span(result.positions));
  MutableSpan(data.faces, data.faces_num).cast<int4>().copy_from(Span(result.faces));

  data.target_faces = options.target;
  data.quality = short(options.quality);
  data.flag = {};
  if (options.strict) {
    data.flag |= MOD_QUAD_REMESH_STRICT;
  }
  if (options.face_sets) {
    data.flag |= MOD_QUAD_REMESH_FACE_SETS;
  }
  data.symmetry = options.symmetry + 1;
  data.adaptivity = options.adaptivity;
  data.guide_strength = options.strength;
  data.topology_hash = fingerprint(input.triangles);
  data.surface_hash = fingerprint(input.positions);
  if (!options.density.empty()) {
    data.weights_num = int(options.density.size());
    data.weights = MEM_new_array_uninitialized<QuadRemeshWeight>(data.weights_num, __func__);
    MutableSpan(data.weights, data.weights_num).cast<float>().copy_from(Span(options.density));
  }
  for (const auto &guide : options.guides) {
    data.guide_points_num += int(guide.size());
  }
  if (data.guide_points_num) {
    data.guide_points = MEM_new_array_uninitialized<QuadRemeshGuidePoint>(data.guide_points_num,
                                                                         __func__);
    int next = 0;
    for (const int stroke : IndexRange(options.guides.size())) {
      for (const float3 &point : options.guides[stroke]) {
        QuadRemeshGuidePoint &dest = data.guide_points[next++];
        copy_v3_v3(dest.co, point);
        dest.stroke = stroke;
      }
    }
  }
  data.dirty = 0;
  DEG_id_tag_update(&source.id, ID_RECALC_GEOMETRY);
  WM_event_add_notifier(C, NC_OBJECT | ND_MODIFIER, &source);
  BKE_reportf(op.reports, RPT_INFO, "Updated Quad Remesh with %d quads", data.faces_num);
}

}  // namespace blender::ed::object::quad
