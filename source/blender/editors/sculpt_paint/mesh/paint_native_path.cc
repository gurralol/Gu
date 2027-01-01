/* SPDX-License-Identifier: GPL-2.0-or-later */

/** Project cubic handle paths against the visible world-space surface. */
#include "BKE_bvhutils.hh"
#include "BKE_mesh.hh"
#include "BKE_image.hh"
#include "DNA_image_types.h"
#include "IMB_imbuf_types.hh"
#include "BLI_math_color_c.hh"
#include "BLI_disjoint_set.hh"
#include "BLI_rand.hh"
#include "BLI_index_mask.hh"
#include "BLI_math_matrix.hh"
#include "BLI_math_rotation_c.hh"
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

const char *NativeSurfacePath::read_image(Image *image)
{
  if (!image || !ELEM(image->source, IMA_SRC_FILE, IMA_SRC_GENERATED) ||
      BKE_image_is_multiview(image)) {
    return "Choose an available single decal image";
  }
  ImBuf *buf = BKE_image_acquire_ibuf(image, nullptr, nullptr);
  if (!buf || buf->channels != 4 || !(buf->float_data() || buf->byte_data()) ||
      buf->x < 1 || buf->y < 1 || int64_t(buf->x) * buf->y > (1 << 24)) {
    BKE_image_release_ibuf(image, buf, nullptr);
    return "Use a readable decal up to 16 megapixels";
  }
  columns = buf->x;
  rows = buf->y;
  pixels.reinitialize(columns * rows);
  const bool srgb = STREQ(image->colorspace_settings.name, "sRGB");
  bool valid = true;
  for (const int i : pixels.index_range()) {
    float4 &p = pixels[i];
    if (buf->float_data()) {
      p = float4(buf->float_data() + i * 4);
      if (image->alpha_mode == IMA_ALPHA_PREMUL && p.w > 0) {
        p = float4(p.xyz() / p.w, p.w);
      }
    }
    else if (srgb) {
      srgb_to_linearrgb_uchar4(p, buf->byte_data() + i * 4);
    }
    else {
      p = float4(uchar4(buf->byte_data() + i * 4)) / 255.0f;
    }
    for (int c = 0; c < 4; c++) {
      valid &= p[c] >= 0 && p[c] <= 1;
    }
  }
  BKE_image_release_ibuf(image, buf, nullptr);
  return valid ? nullptr : "Choose a finite decal with channels between zero and one";
}

float4 NativeSurfacePath::sample_decal(const float3 point, const float3 facing) const
{
  const float dot = math::dot(facing, normal);
  float3 delta = point - center;
  if (dot < cosine || std::abs(math::dot(delta, normal)) > depth) {
    return float4(0);
  }
  if (wrap && dot > .001f && dot < .99999f) {
    const float3 axis = math::normalize(facing - dot * normal);
    const float theta = std::acos(dot);
    delta += axis * (math::dot(delta, axis) * (theta / std::sin(theta) - 1));
  }
  const float u = math::dot(delta, axis_u) / width + .5f;
  const float v = math::dot(delta, axis_v) / width * columns / rows + .5f;
  if (!(u >= 0 && u <= 1 && v >= 0 && v <= 1)) {
    return float4(0);
  }
  return sample_image(u, v);
}

float4 NativeSurfacePath::sample_image(const float u, const float v) const
{
  const float x = u * columns - .5f, y = v * rows - .5f;
  const int left = int(std::floor(x)), bottom = int(std::floor(y));
  const auto row = [&](int j) {
    const int offset = std::clamp(j, 0, rows - 1) * columns;
    return math::interpolate(pixels[offset + std::max(0, left)],
                             pixels[offset + std::min(columns - 1, left + 1)], x - left);
  };
  const float4 value = math::interpolate(row(bottom), row(bottom + 1), y - bottom);
  if (stencil) {
    const float l = math::dot(value.xyz(), float3(.2126f, .7152f, .0722f));
    return float4(0, 0, 0, value.w * (invert ? 1 - l : l));
  }
  return float4(linearrgb_to_srgb(value.x), linearrgb_to_srgb(value.y),
                linearrgb_to_srgb(value.z), value.w);
}

float4 NativeSurfacePath::sample_projection(const float3 point, const float3 facing) const
{
  const float4 clip = matrix * float4(point, 1);
  if (!(clip.w > 1e-8f && math::reduce_max(math::abs(clip.xyz())) <= clip.w)) {
    return float4(0);
  }
  const float2 ndc = clip.xy() / clip.w;
  const float2 screen = ((ndc + 1.0f) * .5f - offset) * viewport;
  const float2 rel = float2(math::dot(screen, basis), screen.y * basis.x - screen.x * basis.y);
  const float factor = std::min(viewport.x, viewport.y) * width / std::max(columns, rows);
  const float2 uv = rel * flip / (float2(columns, rows) * factor) + .5f;
  if (!(uv.x >= 0 && uv.x <= 1 && uv.y >= 0 && uv.y <= 1)) {
    return float4(0);
  }
  const float4 near = inverse * float4(ndc.x, ndc.y, -1, 1);
  if (!(std::abs(near.w) > 1e-10f)) {
    return float4(0);
  }
  const float3 ray = near.xyz() / near.w - point;
  const float distance = math::length(ray);
  if (!(math::dot(ray, facing) > 0 && distance > 1e-6f && std::isfinite(distance))) {
    return float4(0);
  }
  const float3 direction = ray / distance;
  const float3 start = point + direction * std::max(distance * 1e-6f, 1e-6f);
  BVHTreeRayHit hit{};
  hit.dist = distance;
  hit.index = -1;
  if (BLI_bvhtree_ray_cast(tree.tree, start, direction, 0, &hit, tree.raycast_callback, &tree) >= 0) {
    return float4(0);
  }
  return sample_image(uv.x, uv.y);
}

const char *NativeSurfacePath::prepare(wmOperator &op,
                                       const Object &object,
                                       const Mesh &mesh,
                                       const Span<bool> visible)
{
  const bool stamping = RNA_enum_get(op.ptr, "path_tool") == 6;
  projection = RNA_enum_get(op.ptr, "path_tool") == 5;
  decal = projection || RNA_enum_get(op.ptr, "path_tool") == 4;
  trails = RNA_enum_get(op.ptr, "path_tool") == 3;
  trail = RNA_enum_get(op.ptr, "path_trail");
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
    float pressure;
  };
  Vector<Handle> handles;
  bool valid = true;
  RNA_BEGIN (op.ptr, sample, "stroke") {
    float3 point;
    RNA_float_get_array(&sample, "location", point);
    valid &= finite_point(point);
    if (RNA_boolean_get(&sample, "is_start")) {
      handles.append({point, {}, false, RNA_float_get(&sample, "pressure")});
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
  int count = handles.size();
  if (!valid || (!projection && count < (trails || decal || stamping ? 1 : 2 + int(closed))) || count > 256) {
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
  tree = bke::bvhtree_from_mesh_corner_tris_ex(positions, mesh.faces(), mesh.corner_verts(),
                                                     mesh.corner_tris(), IndexMask::from_bools(visible, memory));
  const auto closest = [&](float3 p, float3 &point, float3 &normal, int *face = nullptr) {
    BVHTreeNearest hit{};
    hit.index = -1;
    hit.dist_sq = FLT_MAX;
    if (!tree.tree || !finite_point(p) ||
        BLI_bvhtree_find_nearest(tree.tree, p, &hit, tree.nearest_callback, &tree) < 0)
    {
      return false;
    }
    if (face) {
      *face = mesh.corner_tri_faces()[hit.index];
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
  clone = RNA_enum_get(op.ptr, "path_tool") == 7;
  if (clone) {
    RNA_string_get(op.ptr, "path_source_uid", source_uid);
    RNA_string_get(op.ptr, "path_source_layer", source_layer);
    float3 source_normal;
    if (handles.first().manual || !bind(handles.first().point, false) ||
        !closest(handles.first().point, source_origin, source_normal) ||
        !closest(handles[1].point, center, normal))
    {
      return "Pick source and destination on visible surfaces";
    }
    rotation_between_vecs_to_mat3(to_source.ptr(), normal, source_normal);
    handles.remove(0);
    if (--count == 1) {
      low = high = center;
      return bind(center, false) ? nullptr : "Cannot bind clone destination";
    }
  }
  if (stamping) {
    stamp.kind = RNA_enum_get(op.ptr, "path_mark");
    stamp.radius = width * .5f;
    RNA_float_get_array(op.ptr, "path_tint", stamp.tint);
    const float rotation = RNA_float_get(op.ptr, "path_rotation");
    const float relief = RNA_float_get(op.ptr, "path_relief");
    const bool pressure = RNA_boolean_get(op.ptr, "path_pressure_height");
    if (!finite_point(stamp.tint) || !std::isfinite(rotation + relief)) {
      return "Invalid material stamp";
    }
    recipe[1] = 5;
    recipe.extend(Vector<double>{double(stamp.kind), rotation, relief, double(pressure),
                                 stamp.tint.x, stamp.tint.y, stamp.tint.z, double(count)});
    for (const Handle &h : handles) {
      float3 point, facing;
      if (h.manual || !bind(h.point, false) || !closest(h.point, point, facing) ||
          !(h.pressure >= 0 && h.pressure <= 1)) {
        return "Choose a stamp point on the visible surface";
      }
      const float3 right = math::normalize(math::cross(
          std::abs(facing.z) < .99f ? float3(0, 0, 1) : float3(0, 1, 0), facing));
      const double3 u = std::cos(double(rotation)) * double3(right) +
                        std::sin(double(rotation)) * double3(math::cross(facing, right));
      stamp.placements.append({point, facing, u, math::cross(double3(facing), u),
                               relief * (pressure ? h.pressure : 1)});
      recipe.append(h.pressure);
    }
    return nullptr;
  }
  if (projection) {
    float values[16];
    RNA_float_get_array(op.ptr, "path_matrix", values);
    for (int i = 0; i < 16; i++) {
      matrix[i % 4][i / 4] = values[i];
    }
    RNA_float_get_array(op.ptr, "path_center", offset);
    RNA_float_get_array(op.ptr, "path_viewport", viewport);
    width = RNA_float_get(op.ptr, "path_scale");
    const float rotation = RNA_float_get(op.ptr, "path_rotation");
    basis = float2(std::cos(rotation), std::sin(rotation));
    const bool x = RNA_boolean_get(op.ptr, "path_flip_x");
    const bool y = RNA_boolean_get(op.ptr, "path_flip_y");
    flip = float2(x ? -1 : 1, y ? -1 : 1);
    stencil = RNA_boolean_get(op.ptr, "path_stencil");
    invert = RNA_boolean_get(op.ptr, "path_invert");
    bool success;
    inverse = math::invert(matrix, success);
    if (!success || !tree.tree || !tree.raycast_callback ||
        !(viewport.x > 0 && viewport.y > 0 && width > 0)) {
      return "Invalid projection view";
    }
    recipe[1] = 4;
    for (const float v : values) {
      recipe.append(v);
    }
    recipe.extend(Vector<double>{viewport.x, viewport.y, offset.x, offset.y, width, rotation,
                                 double(x), double(y), double(stencil), double(invert),
                                 double(RNA_boolean_get(op.ptr, "path_lock_view")),
                                 RNA_float_get(op.ptr, "path_reference_opacity"), 0, 0, 0, 0});
    for (const double v : recipe) {
      if (!std::isfinite(v)) {
        return "Invalid projection parameters";
      }
    }
    return nullptr;
  }
  if (decal) {
    const float scale = RNA_float_get(op.ptr, "path_scale");
    const float rotation = RNA_float_get(op.ptr, "path_rotation");
    depth = RNA_float_get(op.ptr, "path_depth");
    const float limit = RNA_float_get(op.ptr, "path_angle");
    cosine = std::cos(limit);
    wrap = RNA_boolean_get(op.ptr, "path_wrap");
    if (count > 2 || !std::isfinite(rotation + scale + depth + limit) ||
        !closest(handles[0].point, center, normal)) {
      return "Pick a decal center and optional edge";
    }
    recipe[1] = 3;
    recipe.extend(Vector<double>{scale, rotation, depth, limit, double(wrap), 0, 0, 0});
    for (const Handle &handle : handles) {
      if (handle.manual || !bind(handle.point, false)) {
        return "Invalid decal anchor";
      }
    }
    float3 right = math::normalize(math::cross(
        std::abs(normal.z) < .99f ? float3(0, 0, 1) : float3(0, 1, 0), normal));
    if (count == 2) {
      const float3 delta = handles[1].point - center;
      const float3 tangent = delta - math::dot(delta, normal) * normal;
      width = 2 * math::length(tangent);
      right = math::normalize(tangent);
    }
    width *= scale;
    if (!(width > 1e-8f && std::isfinite(width))) {
      return "Move the decal edge away from its center";
    }
    axis_u = std::cos(rotation) * right + std::sin(rotation) * math::cross(normal, right);
    axis_v = math::cross(normal, axis_u);
    return nullptr;
  }
  if (trails) {
    const int particles = RNA_int_get(op.ptr, "path_particles");
    const int steps = RNA_int_get(op.ptr, "path_steps");
    const int seed = RNA_int_get(op.ptr, "path_seed");
    const float travel = RNA_float_get(op.ptr, "path_travel");
    const float turbulence = RNA_float_get(op.ptr, "path_turbulence");
    float3 field;
    RNA_float_get_array(op.ptr, "path_field", field);
    if (!finite_point(field) || math::length(field) < 1e-8f ||
        !std::isfinite(travel + turbulence) || count * particles * steps > 8192)
    {
      return "Choose a nonzero field and at most 8192 particle steps";
    }
    recipe[1] = 2;
    recipe.extend(Vector<double>{double(trail), double(particles), double(steps), double(seed),
                                 travel, turbulence, field.x, field.y, field.z, 0, 0, 0, 0, 0, 0, 0});
    field = math::normalize(field);
    RandomNumberGenerator rng(seed);
    DisjointSet<int> connected(mesh.faces_num);
    Array<int> previous(mesh.edges_num, -1);
    const OffsetIndices faces = mesh.faces();
    const Span<int> edges = mesh.corner_edges();
    for (const int face : faces.index_range()) {
      if (visible[face]) {
        for (const int corner : faces[face]) {
          int &last = previous[edges[corner]];
          if (last != -1) {
            connected.join(last, face);
          }
          last = face;
        }
      }
    }
    components.reinitialize(mesh.faces_num);
    for (const int face : faces.index_range()) {
      components[face] = connected.find_root(face);
    }
    low = high = handles.first().point;
    for (const Handle &h : handles) {
      if (!bind(h.point, false)) {
        return "Cannot bind the emitter to the mesh";
      }
      float3 origin, up;
      int start;
      if (!closest(h.point, origin, up, &start)) {
        return "Choose a visible emitter face";
      }
      float3 axis = field - math::dot(field, up) * up;
      if (math::length(axis) < 1e-6f) {
        axis = math::cross(std::abs(up.z) < .99f ? float3(0, 0, 1) : float3(0, 1, 0), up);
      }
      axis = math::normalize(axis);
      const float3 across = math::cross(up, axis);
      for (int k = 0; k < particles; k++) {
        float step = travel * (.48f + .52f * rng.get_float()) / steps;
        float3 point = origin, direction = axis, normal = up;
        if (trail >= 2) {
          const float turn = float(2 * M_PI) * (k + .7f * (rng.get_float() - .5f)) / particles;
          direction = std::cos(turn) * axis + std::sin(turn) * across;
          if (trail == 3) {
            step *= .75f;
          }
        }
        else {
          point += across * ((rng.get_float() - .5f) * .44f * travel);
        }
        float3 prev{};
        const int first = segments.size();
        float length = 0;
        for (int i = 0; i <= steps; i++) {
          float3 pos, face_normal;
          int face;
          if (!closest(point, pos, face_normal, &face) || math::distance(pos, point) > step * .7f ||
              components[start] != components[face] || math::dot(normal, face_normal) < .25f)
          {
            break;
          }
          if (i) {
            const float span = math::distance(prev, pos);
            if (span < step * .42f) {
              break;
            }
            segments.append({prev, (pos - prev) / span, face_normal, length, span, components[start]});
            length += span;
          }
          low = math::min(low, pos);
          high = math::max(high, pos);
          prev = pos;
          normal = face_normal;
          if (trail < 2) {
            direction = .77f * direction + .23f * field;
          }
          const float3 projected = direction - math::dot(direction, normal) * normal;
          if (math::length(projected) < 1e-7f) {
            break;
          }
          const float3 tangent = math::normalize(projected);
          constexpr float force[] = {.1f, .47f, 2.2f, .65f};
          const float turn = (2 * rng.get_float() - 1) * force[trail] * turbulence;
          direction = std::cos(turn) * tangent + std::sin(turn) * math::cross(normal, tangent);
          point = pos + step * direction;
        }
        for (int i = first; i < segments.size(); i++) {
          segments[i].total = length;
        }
        if (segments.size() > first) {
          segments.last().tip = trail == 1 || trail == 3;
        }
      }
    }
    return segments.is_empty() ? "Move the emitter away from the boundary or adjust the field" : nullptr;
  }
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

/* Keep the original segment order for ties at corners and crossings. A flat depth-first
 * hierarchy skips whole subpaths without a traversal stack or per-texel allocations. */
void NativeSurfacePath::build_bounds(const int start, const int count)
{
  const int index = bounds.size();
  bounds.append({});
  if (count > 8) {
    const int left = index + 1;
    build_bounds(start, count / 2);
    const int right = bounds.size();
    build_bounds(start + count / 2, count - count / 2);
    bounds[index] = {math::min(bounds[left].min, bounds[right].min),
                     math::max(bounds[left].max, bounds[right].max),
                     start, 0, int(bounds.size())};
    return;
  }
  float3 minimum = segments[start].origin, maximum = minimum;
  for (const Segment &s : segments.as_span().slice(start, count)) {
    const float3 end = stitches ? s.origin : s.origin + s.direction * s.length;
    minimum = math::min(minimum, math::min(s.origin, end));
    maximum = math::max(maximum, math::max(s.origin, end));
  }
  /* Includes square caps, rotated stitches and terminal drops. */
  bounds[index] = {minimum - width, maximum + width, start, count, index + 1};
}

float NativeSurfacePath::coverage(const float3 point, const float3 normal, const int face) const
{
  if (math::reduce_max(math::max(low - point, point - high)) > 2 * width) {
    return 0;
  }
  const float radius = width * 0.5f;
  if (clone && segments.is_empty()) {
    return math::dot(this->normal, normal) > .05f ?
               std::clamp((1 - math::distance(point, center) / radius) * 10, 0.0f, 1.0f) : 0;
  }
  float best = 1, value = 0;
  for (int i = 0; i < bounds.size();) {
    const Bounds &node = bounds[i];
    if (math::reduce_max(math::max(node.min - point, point - node.max)) > 0) {
      i = node.skip;
      continue;
    }
    i++;
    for (const Segment &s : segments.as_span().slice(node.start, node.count)) {
      if (math::dot(s.normal, normal) <= 0.05f) {
        continue;
      }
      const float3 delta = point - s.origin;
      const float depth = std::abs(math::dot(delta, s.normal));
      const float t = math::dot(delta, s.direction);
      if (trails) {
        if (components[face] != s.component) {
          continue;
        }
        if (s.tip && math::dot(s.normal, normal) > .3f) {
          const float distance = math::length(delta - s.direction * s.length);
          value = std::max(value, std::clamp((1 - distance / (width * .57f)) * 6, 0.0f, 1.0f));
        }
        const float r = width * (trail == 0 ? .18f : .29f);
        if (depth <= r * .55f && t >= -r && t <= s.length + r) {
          const float offset = std::clamp(t, 0.0f, s.length);
          const float progress = (s.start + offset) / s.total;
          const float falloff = 1 - (trail == 2 ? .64f : .22f) * std::abs(2 * progress - 1);
          const float ratio = math::length(delta - offset * s.direction) / (r * falloff);
          const float mark = std::clamp((1 - ratio) * 18, 0.0f, 1.0f);
          value = std::max(value, trail == 3 ? .18f * mark : mark);
        }
        continue;
      }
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
  }
  return value;
}

void native_path_properties(wmOperatorType *ot)
{
  static const EnumPropertyItem tools[] = {
      {0, "NONE", 0, "None", ""}, {1, "RIBBON", 0, "Ribbon", ""}, {2, "STITCHES", 0, "Stitches", ""},
      {3, "TRAILS", 0, "Particle Trails", ""},
      {4, "DECAL", 0, "Decal", ""},
      {5, "PROJECTION", 0, "Projection", ""},
      {6, "STAMP", 0, "Material Stamp", ""},
      {7, "CLONE", 0, "Aligned Clone", ""},
      {0, nullptr, 0, nullptr, nullptr}};
  static const EnumPropertyItem kinds[] = {
      {0, "RAIN", 0, "Rain", ""}, {1, "DRIP", 0, "Drips", ""}, {2, "CRACK", 0, "Cracks", ""},
      {3, "IMPACT", 0, "Impact Scatter", ""}, {0, nullptr, 0, nullptr, nullptr}};
  static const float field[] = {0, 0, -1};
  RNA_def_string(ot->srna, "path_source_uid", nullptr, 64, "Bound Source", "");
  RNA_def_string(ot->srna, "path_source_layer", nullptr, 128, "Source Layer", "");
  RNA_def_enum(ot->srna, "path_trail", kinds, 0, "Pattern", "");
  RNA_def_float_vector(ot->srna, "path_field", 3, field, -1, 1, "Field", "", -1, 1);
  RNA_def_int(ot->srna, "path_steps", 18, 2, 128, "Steps", "", 2, 128);
  RNA_def_int(ot->srna, "path_particles", 5, 1, 48, "Particles", "", 1, 48);
  RNA_def_int(ot->srna, "path_seed", 11, 0, INT_MAX, "Seed", "", 0, INT_MAX);
  RNA_def_float(ot->srna, "path_travel", .65f, .0001f, FLT_MAX, "Travel", "", .0001f, 10);
  RNA_def_float(ot->srna, "path_turbulence", .46f, 0, 1, "Turbulence", "", 0, 1);
  static const EnumPropertyItem profiles[] = {
      {0, "CONSTANT", 0, "Constant", ""}, {1, "BELL", 0, "Bell", ""}, {2, "PULSE", 0, "Pulse", ""},
      {0, nullptr, 0, nullptr, nullptr}};
  static const EnumPropertyItem caps[] = {
      {0, "ROUND", 0, "Round", ""}, {1, "FLAT", 0, "Flat", ""}, {2, "SQUARE", 0, "Square", ""},
      {0, nullptr, 0, nullptr, nullptr}};
  RNA_def_float_vector(ot->srna, "path_matrix", 16, nullptr, -FLT_MAX, FLT_MAX, "View Matrix", "", -10, 10);
  RNA_def_float_vector(ot->srna, "path_center", 2, nullptr, -FLT_MAX, FLT_MAX, "Center", "", 0, 1);
  RNA_def_float_vector(ot->srna, "path_viewport", 2, nullptr, 0, FLT_MAX, "Viewport", "", 0, 8192);
  RNA_def_boolean(ot->srna, "path_flip_x", false, "Flip X", "");
  RNA_def_boolean(ot->srna, "path_flip_y", false, "Flip Y", "");
  RNA_def_boolean(ot->srna, "path_invert", false, "Invert", "");
  RNA_def_boolean(ot->srna, "path_stencil", false, "Stencil", "");
  RNA_def_boolean(ot->srna, "path_lock_view", true, "Lock View", "");
  RNA_def_float(ot->srna, "path_reference_opacity", .45f, 0, 1, "Overlay Opacity", "", 0, 1);
  RNA_def_int(ot->srna, "path_image", 0, 0, INT_MAX, "Image Session UID", "", 0, INT_MAX);
  RNA_def_float(ot->srna, "path_scale", 1, .001f, FLT_MAX, "Scale", "", .001f, 10);
  RNA_def_float(ot->srna, "path_rotation", 0, -FLT_MAX, FLT_MAX, "Rotation", "", -M_PI, M_PI);
  RNA_def_float(ot->srna, "path_depth", .1f, .00001f, FLT_MAX, "Depth", "", .00001f, 10);
  RNA_def_float(ot->srna, "path_angle", 1.396263f, 0, M_PI, "Facing Limit", "", 0, M_PI);
  RNA_def_boolean(ot->srna, "path_wrap", true, "Wrap over Curves", "");
  static const EnumPropertyItem stamps[] = {
      {0, "BOLT", 0, "Bolt", ""}, {1, "SCAR", 0, "Scar", ""},
      {2, "SEAM", 0, "Seam", ""}, {3, "PANEL", 0, "Panel", ""}, {0, nullptr, 0, nullptr, nullptr}};
  static const float tint[] = {.61f, .65f, .71f};
  RNA_def_enum(ot->srna, "path_mark", stamps, 0, "Mark", "");
  RNA_def_float_vector(ot->srna, "path_tint", 3, tint, 0, 1, "Tint", "", 0, 1);
  RNA_def_float(ot->srna, "path_relief", .12f, -1, 1, "Relief", "", -1, 1);
  RNA_def_boolean(ot->srna, "path_pressure_height", true, "Pressure for Height", "");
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
