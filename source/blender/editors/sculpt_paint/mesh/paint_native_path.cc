/* SPDX-License-Identifier: GPL-2.0-or-later */

/** Project cubic handle paths against the visible world-space surface. */
#include "BKE_bvhutils.hh"
#include "BKE_mesh.hh"
#include "BLI_index_mask.hh"
#include "BLI_math_matrix.hh"
#include "BLI_math_geom_c.hh"
#include "BLI_math_vector.hh"
#include "DNA_object_types.h"
#include "RNA_access.hh"
#include "RNA_define.hh"
#include "WM_types.hh"

#include "paint_native_path.hh"

namespace blender {


static bool finite_point(const float3 p)
{
  return std::isfinite(p.x) && std::isfinite(p.y) && std::isfinite(p.z);
}

const char *NativeSurfacePath::prepare(wmOperator &op,
                                       const Object &object,
                                       const Mesh &mesh,
                                       const Span<bool> visible)
{
  stitches = RNA_enum_get(op.ptr, "path_tool") == 2;
  width = RNA_float_get(op.ptr, "path_width");
  taper = RNA_float_get(op.ptr, "path_taper");
  spacing = RNA_float_get(op.ptr, "path_spacing");
  phase = RNA_float_get(op.ptr, "path_phase");
  closed = RNA_boolean_get(op.ptr, "path_closed");
  stripe = RNA_boolean_get(op.ptr, "path_stripe");
  profile = RNA_enum_get(op.ptr, "path_profile");
  cap = RNA_enum_get(op.ptr, "path_cap");
  const float angle = RNA_float_get(op.ptr, "path_twist");
  const bool smooth = RNA_boolean_get(op.ptr, "path_smooth");
  if (!(width > 0 && spacing > 0) || !std::isfinite(angle + width + spacing + phase + taper)) {
    return "Invalid surface path settings";
  }
  struct Handle {
    float3 point, tangent;
    bool manual;
  };
  Vector<Handle> handles;
  bool valid = true;
  RNA_BEGIN (op.ptr, sample, "stroke") {
    float3 point;
    RNA_float_get_array(&sample, "location", point);
    valid &= finite_point(point);
    if (RNA_boolean_get(&sample, "is_start")) {
      handles.append({point, {}, false});
    }
    else if (!handles.is_empty() && !handles.last().manual) {
      handles.last().manual = true;
      handles.last().tangent = 3 * (point - handles.last().point);
    }
    else {
      valid = false;
    }
  }
  RNA_END;
  const int count = handles.size();
  if (!valid || count < 2 + int(closed) || count > 256) {
    return "Place two to 256 valid handles, at least three for a loop";
  }
  positions.reinitialize(mesh.verts_num);
  for (const int v : positions.index_range()) {
    positions[v] = math::transform_point(object.object_to_world(), mesh.vert_positions()[v]);
    if (!finite_point(positions[v])) {
      return "Invalid surface position";
    }
  }
  IndexMaskMemory memory;
  auto tree = bke::bvhtree_from_mesh_corner_tris_ex(positions, mesh.faces(), mesh.corner_verts(),
                                                     mesh.corner_tris(), IndexMask::from_bools(visible, memory));
  const auto closest = [&](float3 p, float3 &point, float3 &normal) {
    BVHTreeNearest hit{};
    hit.index = -1;
    hit.dist_sq = FLT_MAX;
    if (!tree.tree || !finite_point(p) ||
        BLI_bvhtree_find_nearest(tree.tree, p, &hit, tree.nearest_callback, &tree) < 0)
    {
      return false;
    }
    point = float3(hit.co);
    normal = float3(hit.no);
    return finite_point(point) && math::length_squared(normal) > 0.5f;
  };
  /* Store triangle identity and barycentrics separately from replay. Doubles encode all
   * vertex indices exactly. A shape edit only replaces this stroke's raster and recipe. */
  recipe = {1, double(stitches), double(profile), double(cap), double(closed), double(stripe),
            double(smooth), width, spacing, taper, angle, phase};
  const auto bind = [&](const float3 p, const bool tangent) {
    BVHTreeNearest hit{};
    hit.index = -1;
    hit.dist_sq = FLT_MAX;
    if (!tree.tree || !finite_point(p) ||
        BLI_bvhtree_find_nearest(tree.tree, p, &hit, tree.nearest_callback, &tree) < 0)
    {
      return false;
    }
    const int3 tri = mesh.corner_tris()[hit.index];
    const Span<int> verts = mesh.corner_verts();
    const int a = verts[tri.x], b = verts[tri.y], c = verts[tri.z];
    float3 weights;
    interp_weights_tri_v3(weights, positions[a], positions[b], positions[c], hit.co);
    if (!finite_point(weights) || math::reduce_min(weights) < -0.001f) {
      return false;
    }
    recipe.append(tangent);
    recipe.append(mesh.corner_tri_faces()[hit.index]);
    recipe.append(a);
    recipe.append(b);
    recipe.append(c);
    recipe.append(weights.x);
    recipe.append(weights.y);
    recipe.append(weights.z);
    return true;
  };
  for (const Handle &h : handles) {
    if (!bind(h.point, false) || (h.manual && !bind(h.point + h.tangent / 3, true))) {
      return "Cannot bind the path to visible surface triangles";
    }
  }
  Vector<float3> path;
  for (int i = 0; i < count - !closed; i++) {
    const int j = (i + 1) % count;
    const float3 a = handles[i].point, b = handles[j].point;
    const float3 prev = (i || closed) ? handles[(i + count - 1) % count].point : a;
    const float3 next = (j + 1 < count || closed) ? handles[(j + 1) % count].point : b;
    const float3 u = handles[i].manual ? handles[i].tangent : (b - prev) * 0.5f;
    const float3 v = handles[j].manual ? handles[j].tangent : (next - a) * 0.5f;
    const int steps = int(std::clamp(std::ceil(math::distance(a, b) / width * 3), 8.0f, 96.0f));
    for (int k = 0; k < steps; k++) {
      const float t = float(k) / steps, r = 1 - t;
      float3 p = a + t * (b - a);
      if (smooth || handles[i].manual || handles[j].manual) {
        p = r*r*((1 + 2*t)*a + t*u) + t*t*((3 - 2*t)*b - r*v);
      }
      float3 point, normal;
      if (!closest(p, point, normal)) {
        return "Cannot project the path onto visible faces";
      }
      if (path.is_empty() || math::distance(point, path.last()) > 1e-7f) {
        path.append(point);
      }
    }
  }
  if (path.size() < 2) {
    return "Move consecutive points apart";
  }
  const float3 end = closed ? path.first() : handles.last().point;
  path.append(end);
  low = high = path.first();
  total = 0;
  for (int i = 1; i < path.size(); i++) {
    const float3 a = path[i - 1], b = path[i];
    low = math::min(low, b);
    high = math::max(high, b);
    const float span = math::distance(a, b);
    if (span < 1e-8f) {
      continue;
    }
    float3 point, normal;
    if (!closest((a + b) * 0.5f, point, normal)) {
      return "Missing surface under the path";
    }
    segments.append({a, (b - a) / span, normal, total, span});
    total += span;
  }
  if (!(total > 0) || !std::isfinite(total / spacing)) {
    return "Invalid path length";
  }
  if (!stitches) {
    return nullptr;
  }
  if (total / spacing > 8192) {
    return "Increase stitch spacing to stay within 8192 stamps";
  }
  Vector<Segment> marks;
  const int n = std::max(1, int(std::nearbyint(total / spacing)));
  int i = 0;
  for (int k = 0; k < 8192; k++) {
    const float along = closed ? k * total / n :
                                (spacing >= 2 * total ? total * 0.5f + k * spacing : (k + 0.5f) * spacing);
    if (along >= total || (closed && k >= n)) {
      break;
    }
    while (i + 1 < segments.size() && segments[i + 1].start <= along) {
      i++;
    }
    const Segment &s = segments[i];
    float3 point, normal;
    if (!closest(s.origin + (along - s.start) * s.direction, point, normal)) {
      return "Missing surface under a stitch";
    }
    const float3 side = math::normalize(math::cross(normal, s.direction));
    if (math::is_zero(side)) {
      return "Move consecutive points apart";
    }
    const float3 forward = std::cos(angle) * math::cross(side, normal) + std::sin(angle) * side;
    const float factor = closed ? 1 : 1 - taper * std::abs(2 * along / total - 1);
    marks.append({point, forward, normal, along, std::max(1e-8f, width * factor)});
  }
  segments = std::move(marks);
  return nullptr;
}

float NativeSurfacePath::coverage(const float3 point, const float3 normal) const
{
  if (math::reduce_max(math::max(low - point, point - high)) > 2 * width) {
    return 0;
  }
  const float radius = width * 0.5f;
  float best = 1, value = 0;
  for (const Segment &s : segments) {
    if (math::dot(s.normal, normal) <= 0.05f) {
      continue;
    }
    const float3 delta = point - s.origin;
    const float depth = std::abs(math::dot(delta, s.normal));
    const float t = math::dot(delta, s.direction);
    if (stitches) {
      if (depth <= 0.25f * s.length && std::abs(t) <= s.length) {
        const float longitudinal = std::max(std::abs(t) / s.length - 0.34f, 0.0f);
        const float side = math::dot(delta, math::cross(s.normal, s.direction)) / s.length;
        value = std::max(value, std::clamp((0.16f - std::hypot(longitudinal, side)) * 35, 0.0f, 1.0f));
      }
      continue;
    }
    if (depth > radius * 0.55f || t < -radius || t > s.length + radius) {
      continue;
    }
    const float offset = std::clamp(t, 0.0f, s.length);
    float d = math::length(delta - offset * s.direction);
    if (!closed && cap) {
      const float extension = cap == 2 ? radius : 0;
      const Segment &a = segments.first(), &b = segments.last();
      if ((s.start <= radius && math::dot(point - a.origin, a.direction) < -extension) ||
          (total - s.start - s.length <= radius &&
           math::dot(point - b.origin, b.direction) > b.length + extension))
      {
        continue;
      }
      if (extension && ((&s == &a && t < 0) || (&s == &b && t > s.length))) {
        d = math::length(delta - t * s.direction);
      }
    }
    const float u = (s.start + offset) / total;
    float factor = profile == 1 ? 0.35f + 0.65f * std::sin(u * float(M_PI)) :
                   profile == 2 ? 0.68f + 0.32f * std::cos(u * float(6 * M_PI)) : 1;
    if (!closed) {
      factor *= 1 - taper * std::abs(2 * u - 1);
    }
    const float ratio = d / std::max(1e-8f, radius * factor);
    if (ratio < best) {
      best = ratio;
      value = std::min((1 - ratio) * 18, 1.0f);
      if (stripe) {
        const float marks = closed ? std::max(1.0f, std::nearbyint(total / spacing)) : total / spacing;
        value *= 0.65f + 0.35f * std::cos((u * marks + phase) * float(2 * M_PI));
      }
    }
  }
  return value;
}

void native_path_properties(wmOperatorType *ot)
{
  static const EnumPropertyItem tools[] = {
      {0, "NONE", 0, "None", ""}, {1, "RIBBON", 0, "Ribbon", ""}, {2, "STITCHES", 0, "Stitches", ""},
      {0, nullptr, 0, nullptr, nullptr}};
  static const EnumPropertyItem profiles[] = {
      {0, "CONSTANT", 0, "Constant", ""}, {1, "BELL", 0, "Bell", ""}, {2, "PULSE", 0, "Pulse", ""},
      {0, nullptr, 0, nullptr, nullptr}};
  static const EnumPropertyItem caps[] = {
      {0, "ROUND", 0, "Round", ""}, {1, "FLAT", 0, "Flat", ""}, {2, "SQUARE", 0, "Square", ""},
      {0, nullptr, 0, nullptr, nullptr}};
  RNA_def_enum(ot->srna, "path_tool", tools, 0, "Surface Path", "");
  RNA_def_enum(ot->srna, "path_profile", profiles, 0, "Width Profile", "");
  RNA_def_enum(ot->srna, "path_cap", caps, 0, "End Caps", "");
  RNA_def_boolean(ot->srna, "path_closed", false, "Closed Loop", "");
  RNA_def_boolean(ot->srna, "path_smooth", false, "Smooth", "");
  RNA_def_boolean(ot->srna, "path_stripe", false, "Stripe Texture", "");
  RNA_def_float(ot->srna, "path_width", .14f, .00001f, FLT_MAX, "Width", "", .00001f, 10);
  RNA_def_float(ot->srna, "path_spacing", .19f, .00001f, FLT_MAX, "Spacing", "", .00001f, 10);
  RNA_def_float(ot->srna, "path_twist", 0, -FLT_MAX, FLT_MAX, "Twist", "", -M_PI, M_PI);
  RNA_def_float(ot->srna, "path_phase", 0, 0, 1, "Texture Phase", "", 0, 1);
  RNA_def_float(ot->srna, "path_taper", 0, 0, 1, "Taper", "", 0, 1);
}
}  // namespace blender
