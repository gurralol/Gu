/* SPDX-License-Identifier: GPL-2.0-or-later */

/** \file
 * \ingroup edsculpt
 * Bake mesh maps for native paint from the painted mesh or from high detail meshes.
 *
 * Everything that the worker reads is copied from a private dependency graph first. The scene,
 * hidden sources included, can be edited while it runs. New images are only created at the end.
 */

#include <algorithm>
#include <atomic>
#include <cmath>
#include <numbers>

#include "BLI_array.hh"
#include "BLI_disjoint_set.hh"
#include "BLI_listbase.hh"
#include "BLI_map.hh"
#include "BLI_mutex.hh"
#include "BLI_set.hh"
#include "BLI_math_color.hh"
#include "BLI_math_matrix.hh"
#include "BLI_math_vector.hh"
#include "BLI_string_utf8.hh"
#include "BLI_task.hh"
#include "BLI_vector.hh"

#include "DNA_image_types.h"
#include "DNA_material_types.h"
#include "DNA_mesh_types.h"
#include "DNA_object_types.h"

#include "BKE_attribute.hh"
#include "BKE_bvh.hh"
#include "BKE_context.hh"
#include "BKE_global.hh"
#include "BKE_idprop.hh"
#include "BKE_image.hh"
#include "BKE_lib_id.hh"
#include "BKE_library.hh"
#include "BKE_material.hh"
#include "BKE_material_paint.hh"
#include "BKE_material_paint_eval.hh"
#include "BKE_mesh.hh"
#include "BKE_mesh_tangent.hh"
#include "BKE_object.hh"
#include "BKE_report.hh"

#include "DEG_depsgraph.hh"
#include "DEG_depsgraph_build.hh"
#include "DEG_depsgraph_query.hh"

#include "ED_util.hh"

#include "IMB_imbuf_types.hh"
#include "IMB_partial_update.hh"

#include "RNA_access.hh"
#include "RNA_define.hh"

#include "WM_api.hh"
#include "WM_types.hh"

#include "../paint_intern.hh"

namespace blender {
namespace {

enum class Role {
  AO,
  Curvature,
  Cavity,
  Thickness,
  Position,
  Normal,
  WorldNormal,
  BentNormal,
  Height,
  MaterialID,
  ObjectID,
  Attribute,
  Coverage,
  /** Becomes a layer instead of an input of masks. */
  TangentNormal,
};
constexpr int roles_num = int(Role::TangentNormal) + 1;

const EnumPropertyItem role_items[] = {
    {1 << int(Role::AO), "AO", 0, "Ambient Occlusion", ""},
    {1 << int(Role::Curvature), "CURVATURE", 0, "Curvature", ""},
    {1 << int(Role::Cavity), "CAVITY", 0, "Cavity", ""},
    {1 << int(Role::Thickness), "THICKNESS", 0, "Thickness", ""},
    {1 << int(Role::Position), "POSITION", 0, "Position", ""},
    {1 << int(Role::Normal), "NORMAL", 0, "Object Normal", ""},
    {1 << int(Role::WorldNormal), "WORLD_NORMAL", 0, "World Normal", ""},
    {1 << int(Role::BentNormal), "BENT_NORMAL", 0, "Bent Normal", ""},
    {1 << int(Role::Height), "HEIGHT", 0, "Height", ""},
    {1 << int(Role::MaterialID), "MATERIAL_ID", 0, "Material ID", ""},
    {1 << int(Role::ObjectID), "OBJECT_ID", 0, "Part ID", ""},
    {1 << int(Role::Attribute), "ATTRIBUTE", 0, "Attribute", ""},
    {1 << int(Role::Coverage), "COVERAGE", 0, "Coverage", ""},
    {1 << int(Role::TangentNormal), "TANGENT_NORMAL", 0, "Surface Detail", ""},
    {0, nullptr, 0, nullptr, nullptr},
};

/** Separate values must never be mixed. */
bool categorical(const Role role)
{
  return ELEM(role, Role::MaterialID, Role::ObjectID);
}

bool direction(const Role role)
{
  return ELEM(role, Role::Normal, Role::WorldNormal, Role::BentNormal, Role::TangentNormal);
}

/** Well separated colors. The red channel alone identifies an entry. */
float3 id_color(const int index)
{
  const auto fraction = [&](const double step, const double start) {
    const double value = start + index * step;
    return float(value - std::floor(value));
  };
  return float3(fraction(0.6180339887498949, 0.5),
                fraction(0.7548776662466927, 0.25),
                fraction(0.5698402909980532, 0.75));
}

struct MeshDeleter {
  void operator()(Mesh *mesh) const
  {
    BKE_id_free(nullptr, mesh);
  }
};

/** An evaluated mesh with its place in the world. */
struct Surface {
  std::unique_ptr<Mesh, MeshDeleter> mesh;
  float4x4 to_world;
  float4x4 to_local;
  float3x3 normal_to_world;
  Span<float3> positions;
  Span<int> corner_verts;
  Span<int3> tris;
  Span<int> tri_faces;
  Span<float3> corner_normals;
  Span<float3> vert_normals;
  Array<int> face_material;
  Array<int> vert_part;
  VArraySpan<ColorGeometry4f> attribute;

  /* Only for surfaces that receive maps. */
  Array<bool> receives;
  VArraySpan<float2> uv;
  Array<float4> tangents;
  Array<float> texel_size;
  float3 low, extent;

  float3 position(const int tri, const float3 &weights) const
  {
    const int3 &t = tris[tri];
    return positions[corner_verts[t[0]]] * weights.x + positions[corner_verts[t[1]]] * weights.y +
           positions[corner_verts[t[2]]] * weights.z;
  }
  template<typename T> static T mix(const Span<T> values, const int3 &tri, const float3 &weights)
  {
    return values[tri[0]] * weights.x + values[tri[1]] * weights.y + values[tri[2]] * weights.z;
  }
  float3 face_normal(const int tri) const
  {
    const int3 &t = tris[tri];
    const float3 a = positions[corner_verts[t[0]]];
    return math::cross(positions[corner_verts[t[1]]] - a, positions[corner_verts[t[2]]] - a);
  }
};

struct Settings {
  int roles = 0;
  int size = 0;
  int samples = 32;
  int antialias = 1;
  int padding = 0;
  float distance = 0;
  float front = 0;
  float back = 0;
  float edge_width = 6;
  /** The reach was measured, so a ray that misses may look further. */
  bool measured = false;
  bool directx = false;
};

struct Target {
  std::unique_ptr<Surface> surface;
  std::unique_ptr<Surface> cage;
  /** Indices of the high detail surfaces that belong to this target. */
  Vector<int> sources;
};

struct Map2D {
  Role role;
  int tile;
  Array<float4> pixels;
};

struct Bake {
  Settings settings;
  Vector<Target> targets;
  Vector<std::unique_ptr<Surface>> sources;
  Vector<std::unique_ptr<Surface>> occluders;
  Vector<int> tiles;
  Vector<Map2D> maps;
  uint32_t material_uid = 0;
  int64_t covered = 0;
  int64_t missed = 0;
  /** One byte per texel, for the tiles with missed texels. */
  Map<int, Array<uint8_t>> gaps;
  bool finished = false;
  std::atomic<bool> cancel = false;
};

struct Hit {
  const Surface *surface = nullptr;
  int tri = -1;
  float3 weights;
  /** In the world. */
  float3 position;
  float3 normal;
  float3 face_normal;
};

/** Distance along the ray, which is not normalized in the space of the surface. */
std::optional<bke::bvh::RayHit> cast(const Surface &surface,
                                     const float3 &origin,
                                     const float3 &direction,
                                     const float distance)
{
  return surface.mesh->bvh_tris().ray_intersect(
      bke::bvh::Ray(math::transform_point(surface.to_local, origin),
                    math::transform_direction(surface.to_local, direction),
                    distance));
}

/** Distance to the first surface, or a negative value. */
float nearest_hit(const Span<const Surface *> surfaces,
                  const float3 &origin,
                  const float3 &direction,
                  float distance)
{
  float result = -1.0f;
  for (const Surface *surface : surfaces) {
    if (const auto hit = cast(*surface, origin, direction, distance)) {
      result = distance = hit->distance;
    }
  }
  return result;
}

Hit surface_hit(const Surface &surface, const int tri, const float3 &weights)
{
  Hit hit;
  hit.surface = &surface;
  hit.tri = tri;
  hit.weights = weights;
  hit.position = math::transform_point(surface.to_world, surface.position(tri, weights));
  hit.normal = math::normalize(
      surface.normal_to_world *
      Surface::mix(surface.corner_normals, surface.tris[tri], weights));
  hit.face_normal = math::normalize(surface.normal_to_world * surface.face_normal(tri));
  if (math::determinant(surface.normal_to_world) < 0.0f) {
    hit.face_normal = -hit.face_normal;
  }
  return hit;
}

/** First surface from the outside that faces the painted mesh. Back sides are ignored. */
Hit project(const Span<const Surface *> sources,
            const float3 &origin,
            const float3 &direction,
            const float distance)
{
  Hit result;
  float nearest = distance;
  for (const Surface *surface : sources) {
    const float3 local_direction = math::transform_direction(surface->to_local, direction);
    const float3 to_local_normal = local_direction;
    int tri = -1;
    float3 weights;
    surface->mesh->bvh_tris().ray_intersect_all(
        bke::bvh::Ray(
            math::transform_point(surface->to_local, origin), local_direction, distance),
        [&](const bke::bvh::RayHit &hit) {
          if (hit.distance < nearest && math::dot(hit.normal, to_local_normal) < 0.0f) {
            nearest = hit.distance;
            tri = hit.index;
            weights = hit.bary_coord;
          }
        });
    if (tri != -1) {
      result.surface = surface;
      result.tri = tri;
      result.weights = weights;
    }
  }
  return result.surface ? surface_hit(*result.surface, result.tri, result.weights) : result;
}

/** Evenly spread, more towards the normal. The angle differs between neighboring texels. */
float3 hemisphere(const int index, const int count, const float turn)
{
  const float radius = std::sqrt((index + 0.5f) / count);
  const float angle = index * 2.39996323f + turn;
  return float3(radius * std::cos(angle),
                radius * std::sin(angle),
                std::sqrt(std::max(0.0f, 1.0f - radius * radius)));
}

struct Frame {
  float3 x, y, z;
  explicit Frame(const float3 &normal) : z(normal)
  {
    const float3 other = std::abs(normal.z) > 0.95f ? float3(1, 0, 0) : float3(0, 0, 1);
    x = math::normalize(math::cross(other, normal));
    y = math::cross(normal, x);
  }
  float3 operator*(const float3 &v) const
  {
    return x * v.x + y * v.y + z * v.z;
  }
};

/** The triangle of every texel center moved by a part of a texel, or -1. */
void rasterize(const Surface &surface,
               const int tile,
               const int size,
               const float2 offset,
               const int target,
               MutableSpan<int2> texels)
{
  const float2 origin((tile - 1001) % 10, (tile - 1001) / 10);
  for (const int tri : surface.tris.index_range()) {
    if (!surface.receives[surface.tri_faces[tri]]) {
      continue;
    }
    float2 p[3];
    for (const int i : IndexRange(3)) {
      p[i] = (surface.uv[surface.tris[tri][i]] - origin) * float(size) - 0.5f - offset;
    }
    const float2 e1 = p[1] - p[0], e2 = p[2] - p[0];
    const double area = double(e1.x) * e2.y - double(e1.y) * e2.x;
    if (std::abs(area) < 1e-9) {
      continue;
    }
    const float2 low = math::min(math::min(p[0], p[1]), p[2]);
    const float2 high = math::max(math::max(p[0], p[1]), p[2]);
    if (high.x < 0 || high.y < 0 || low.x > size - 1 || low.y > size - 1) {
      continue;
    }
    const int2 first = math::max(int2(0), int2(math::ceil(low)));
    const int2 last = math::min(int2(size - 1), int2(math::floor(high)));
    for (int y = first.y; y <= last.y; y++) {
      for (int x = first.x; x <= last.x; x++) {
        const float2 d = float2(x, y) - p[0];
        const double b = (double(d.x) * e2.y - double(d.y) * e2.x) / area;
        const double c = (double(e1.x) * d.y - double(e1.y) * d.x) / area;
        if (b >= -1e-6 && c >= -1e-6 && b + c <= 1 + 1e-6) {
          texels[int64_t(y) * size + x] = int2(target, tri);
        }
      }
    }
  }
}

float3 texel_weights(const Surface &surface,
                     const int tri,
                     const int tile,
                     const int size,
                     const float2 position)
{
  const float2 origin((tile - 1001) % 10, (tile - 1001) / 10);
  const float2 uv = (position + 0.5f) / float(size) + origin;
  const int3 &t = surface.tris[tri];
  const float2 a = surface.uv[t[0]];
  const float2 e1 = surface.uv[t[1]] - a, e2 = surface.uv[t[2]] - a, d = uv - a;
  const double area = double(e1.x) * e2.y - double(e1.y) * e2.x;
  const float b = float((double(d.x) * e2.y - double(d.y) * e2.x) / area);
  const float c = float((double(e1.x) * d.y - double(e1.y) * d.x) / area);
  return float3(1.0f - b - c, b, c);
}

/** All values of one point on a painted mesh. */
struct Shader {
  const Settings &settings;
  const Target &target;
  Span<const Surface *> sources;
  Span<const Surface *> occluders;
  float scale;

  bool wants(const Role role) const
  {
    return settings.roles & (1 << int(role));
  }

  float3 tangent_normal(const int tri, const float3 &weights, const float3 &world) const
  {
    const Surface &low = *target.surface;
    const float3 normal = math::normalize(
        math::transpose(float3x3(low.to_world)) * world);
    const int3 &t = low.tris[tri];
    const float3 n = Surface::mix(low.corner_normals, t, weights);
    const float4 tangent = low.tangents[t[0]] * weights.x + low.tangents[t[1]] * weights.y +
                           low.tangents[t[2]] * weights.z;
    /* Same convention as the shader, which scales by the sign of a corner. */
    const float3 bitangent = math::cross(n, tangent.xyz()) * (low.tangents[t[0]].w < 0 ? -1.0f : 1.0f);
    const float3x3 frame(tangent.xyz(), bitangent, n);
    bool valid = false;
    const float3x3 inverse = math::invert(frame, valid);
    float3 result = valid ? math::normalize(inverse * normal) : float3(0, 0, 1);
    if (settings.directx) {
      result.y = -result.y;
    }
    return result * 0.5f + 0.5f;
  }

  /** Returns false where the rays missed the high detail surfaces. */
  bool operator()(const int tri, const float3 &weights, const float turn, float3 (&values)[roles_num]) const
  {
    const Surface &low = *target.surface;
    const Hit base = surface_hit(low, tri, weights);
    Hit hit = base;
    bool found = true;
    if (!sources.is_empty()) {
      const int3 &t = low.tris[tri];
      float3 origin, direction;
      float length;
      if (target.cage) {
        origin = math::transform_point(target.cage->to_world, target.cage->position(tri, weights));
        direction = base.position - origin;
        length = math::length(direction);
        direction = length > 1e-12f ? direction / length : -base.normal;
        length += settings.back;
      }
      else {
        /* Smooth directions leave no gaps along sharp edges. */
        const float3 axis = math::normalize(
            low.normal_to_world * (low.vert_normals[low.corner_verts[t[0]]] * weights.x +
                                   low.vert_normals[low.corner_verts[t[1]]] * weights.y +
                                   low.vert_normals[low.corner_verts[t[2]]] * weights.z));
        direction = -axis;
        origin = base.position + axis * settings.front;
        length = settings.front + settings.back;
      }
      hit = project(sources, origin, direction, length);
      if (!hit.surface && settings.measured) {
        hit = project(sources, origin - direction * settings.front * 2.0f, direction, length * 3.0f);
      }
      found = hit.surface != nullptr;
      if (!found) {
        hit = base;
      }
    }
    Vector<const Surface *, 8> self;
    if (found && !sources.is_empty()) {
      self.extend(sources);
    }
    else {
      self.append(&low);
    }

    const Surface &source = *hit.surface;
    const float bias = scale * 1e-5f;
    if (wants(Role::AO) || wants(Role::BentNormal)) {
      const Frame frame(hit.normal);
      const float3 start = hit.position + hit.face_normal * bias;
      float visible = 0;
      int counted = 0;
      float3 bent(0);
      for (const int i : IndexRange(settings.samples)) {
        const float3 ray = frame * hemisphere(i, settings.samples, turn);
        /* A smooth normal can point rays below a flat face. They say nothing about the shape. */
        if (math::dot(ray, hit.face_normal) <= 0.0f) {
          continue;
        }
        counted++;
        if (nearest_hit(self, start, ray, settings.distance) < 0.0f &&
            nearest_hit(occluders, start, ray, settings.distance) < 0.0f)
        {
          visible++;
          bent += ray;
        }
      }
      values[int(Role::AO)] = float3(counted ? visible / counted : 1.0f);
      const float3 local = math::transpose(float3x3(low.to_world)) *
                           (math::length_squared(bent) > 1e-12f ? bent : hit.normal);
      values[int(Role::BentNormal)] = math::normalize(local) * 0.5f + 0.5f;
    }
    if (wants(Role::Curvature) || wants(Role::Cavity)) {
      /* Rays just above and below the surface meet other faces near an edge. Their share grows
       * with the angle, so the root is the sine of half the angle. */
      const float width = low.texel_size[low.tri_faces[tri]] * settings.edge_width;
      const int count = std::max(8, settings.samples / 2);
      /* Detailed meshes have rounded edges, which only show from further away. */
      const int scales = sources.is_empty() ? 1 : 2;
      const float radii[2] = {width, width * 4.0f};
      float sides[2][2] = {};
      for (const int side : IndexRange(2)) {
        const float3 normal = side ? -hit.face_normal : hit.face_normal;
        const Frame frame(normal);
        const float3 start = hit.position + normal * (width * 0.01f);
        for (const int i : IndexRange(count)) {
          const float distance = nearest_hit(
              self, start, frame * hemisphere(i, count, turn), radii[scales - 1]);
          for (const int scale : IndexRange(scales)) {
            if (distance >= 0.0f) {
              sides[scale][side] += std::max(0.0f, 1.0f - distance / radii[scale]) / count;
            }
          }
        }
      }
      float bend = 0, cavity = 0;
      for (const int scale : IndexRange(scales)) {
        const float difference = sides[scale][1] - sides[scale][0];
        const float root = std::sqrt(std::min(1.0f, std::abs(difference)));
        if (root > std::abs(bend)) {
          bend = std::copysign(root, difference);
        }
        cavity = std::max(cavity, std::sqrt(std::min(1.0f, sides[scale][0])));
      }
      values[int(Role::Curvature)] = float3(0.5f + 0.5f * bend);
      values[int(Role::Cavity)] = float3(cavity);
    }
    if (wants(Role::Thickness)) {
      const Frame frame(-hit.normal);
      const float3 start = hit.position - hit.face_normal * bias;
      const int count = std::max(4, settings.samples / 4);
      float sum = 0;
      for (const int i : IndexRange(count)) {
        /* A narrow cone. Wide rays would mostly measure the curvature. */
        const float3 ray = math::normalize(frame * (hemisphere(i, count, turn) * float3(0.5f, 0.5f, 1)));
        const float distance = nearest_hit(self, start, ray, settings.distance);
        sum += distance < 0.0f ? 1.0f : distance / settings.distance;
      }
      values[int(Role::Thickness)] = float3(sum / count);
    }
    const float3 local = math::transform_point(low.to_local, hit.position);
    values[int(Role::Position)] = math::clamp(
        (local - low.low) / math::max(low.extent, float3(1e-9f)), 0.0f, 1.0f);
    values[int(Role::Normal)] = math::normalize(math::transpose(float3x3(low.to_world)) *
                                                hit.normal) * 0.5f + 0.5f;
    values[int(Role::WorldNormal)] = hit.normal * 0.5f + 0.5f;
    values[int(Role::Height)] = float3(math::dot(hit.position - base.position, base.normal));
    values[int(Role::MaterialID)] = id_color(source.face_material[source.tri_faces[hit.tri]]);
    if (wants(Role::ObjectID)) {
      values[int(Role::ObjectID)] = id_color(
          source.vert_part[source.corner_verts[source.tris[hit.tri][0]]]);
    }
    if (wants(Role::Attribute) && !source.attribute.is_empty()) {
      const int3 &t = source.tris[hit.tri];
      float3 color(0);
      for (const int i : IndexRange(3)) {
        const ColorGeometry4f &c = source.attribute[t[i]];
        color += float3(c.r, c.g, c.b) * hit.weights[i];
      }
      values[int(Role::Attribute)] = color;
    }
    values[int(Role::Coverage)] = float3(1);
    if (wants(Role::TangentNormal)) {
      values[int(Role::TangentNormal)] = tangent_normal(tri, weights, hit.normal);
    }
    return found;
  }
};

/** Repeat the border of the islands, because rendering also reads the texels around them. */
void pad(MutableSpan<float4> pixels, const int size, const int steps)
{
  Vector<int64_t> border;
  const auto neighbors = [&](const int64_t i, const auto &fn) {
    const int x = i % size, y = i / size;
    for (const int2 o : {int2(1, 0), int2(-1, 0), int2(0, 1), int2(0, -1)}) {
      if (x + o.x >= 0 && y + o.y >= 0 && x + o.x < size && y + o.y < size) {
        fn(i + o.x + int64_t(o.y) * size);
      }
    }
  };
  for (const int64_t i : pixels.index_range()) {
    if (pixels[i].w > 0) {
      bool edge = false;
      neighbors(i, [&](const int64_t other) { edge |= pixels[other].w == 0; });
      if (edge) {
        border.append(i);
      }
    }
  }
  for ([[maybe_unused]] const int step : IndexRange(steps)) {
    Vector<int64_t> next;
    for (const int64_t i : border) {
      neighbors(i, [&](const int64_t other) {
        if (pixels[other].w == 0) {
          pixels[other] = pixels[i];
          next.append(other);
        }
      });
    }
    border = std::move(next);
  }
}

/** Gaps between the vertices of a surface and the nearest point on others, without distant parts. */
void measure_gaps(const Surface &from,
                  const Span<const Surface *> others,
                  const float limit,
                  Vector<float> &gaps)
{
  const int64_t step = std::max<int64_t>(1, from.positions.size() / 8192);
  for (int64_t vert = 0; vert < from.positions.size(); vert += step) {
    const float3 position = math::transform_point(from.to_world, from.positions[vert]);
    float nearest = limit;
    for (const Surface *other : others) {
      if (const auto hit = other->mesh->bvh_tris().closest_point(
              math::transform_point(other->to_local, position)))
      {
        nearest = std::min(
            nearest,
            math::distance(position, math::transform_point(other->to_world, hit->position)));
      }
    }
    if (nearest < limit) {
      gaps.append(nearest);
    }
  }
}

/** Distances that reach nearly all detail, including parts that stand out. */
void find_distance(Bake &bake, const float scale)
{
  const float limit = scale * 0.1f;
  Vector<float> gaps;
  for (const Target &target : bake.targets) {
    Vector<const Surface *> sources;
    for (const int index : target.sources) {
      sources.append(bake.sources[index].get());
    }
    measure_gaps(*target.surface, sources, limit, gaps);
    for (const Surface *source : sources) {
      measure_gaps(*source, {target.surface.get()}, limit, gaps);
    }
  }
  float gap = 0;
  if (!gaps.is_empty()) {
    std::sort(gaps.begin(), gaps.end());
    gap = gaps[gaps.size() * 99 / 100];
  }
  bake.settings.front = bake.settings.back = std::clamp(gap * 1.2f, scale * 0.01f, limit);
  bake.settings.measured = true;
}

void compute(Bake &bake, const FunctionRef<bool()> stopped, const FunctionRef<void(float)> progress)
{
  Settings &settings = bake.settings;
  float scale = 0;
  for (const Target &target : bake.targets) {
    const Surface &low = *target.surface;
    scale = std::max(scale, math::length(float3x3(low.to_world) * low.extent));
  }
  scale = std::max(scale, 1e-6f);
  if (settings.distance <= 0) {
    settings.distance = scale * 0.3f;
  }
  if (!bake.sources.is_empty() && settings.front <= 0 && settings.back <= 0) {
    find_distance(bake, scale);
  }
  for (Target &target : bake.targets) {
    Surface &low = *target.surface;
    if (settings.roles & (1 << int(Role::TangentNormal))) {
      const Mesh &mesh = *low.mesh;
      const VArraySpan<bool> sharp = *mesh.attributes().lookup<bool>("sharp_face",
                                                                    bke::AttrDomain::Face);
      Array<Array<float4>> result = bke::mesh::calc_uv_tangents(low.positions,
                                                                mesh.faces(),
                                                                low.corner_verts,
                                                                low.tris,
                                                                low.tri_faces,
                                                                sharp,
                                                                mesh.vert_normals(),
                                                                mesh.face_normals(),
                                                                low.corner_normals,
                                                                {low.uv});
      low.tangents = std::move(result[0]);
    }
  }
  const auto pointers = [](const Span<std::unique_ptr<Surface>> surfaces) {
    Vector<const Surface *> result;
    for (const auto &surface : surfaces) {
      result.append(surface.get());
    }
    return result;
  };
  const Vector<const Surface *> occluders = pointers(bake.occluders);
  Array<Vector<const Surface *>> sources(bake.targets.size());
  for (const int i : bake.targets.index_range()) {
    for (const int index : bake.targets[i].sources) {
      sources[i].append(bake.sources[index].get());
    }
  }

  const int size = settings.size;
  const int64_t count = int64_t(size) * size;
  const int passes = settings.antialias * settings.antialias;
  Vector<Role> roles;
  for (const int i : IndexRange(roles_num)) {
    if (settings.roles & (1 << i)) {
      roles.append(Role(i));
    }
  }
  std::atomic<int64_t> done = 0;
  const float total = float(bake.tiles.size()) * passes * size;
  for (const int tile : bake.tiles) {
    Array<Array<float4>> fields(roles.size());
    for (Array<float4> &field : fields) {
      field = Array<float4>(count, float4(0));
    }
    Array<uint8_t> gaps(count, uint8_t(0));
    for (const int pass : IndexRange(passes)) {
      const int n = settings.antialias;
      const float2 offset = float2((pass % n + 0.5f) / n - 0.5f, (pass / n + 0.5f) / n - 0.5f);
      Array<int2> texels(count, int2(-1));
      for (const int i : bake.targets.index_range()) {
        rasterize(*bake.targets[i].surface, tile, size, offset, i, texels);
      }
      threading::parallel_for(IndexRange(size), 4, [&](const IndexRange rows) {
        for (const int y : rows) {
          if (bake.cancel.load(std::memory_order_relaxed)) {
            return;
          }
          for (const int x : IndexRange(size)) {
            const int64_t index = int64_t(y) * size + x;
            const int2 texel = texels[index];
            if (texel.y == -1) {
              continue;
            }
            const Target &target = bake.targets[texel.x];
            const Shader shader{settings, target, sources[texel.x], occluders, scale};
            const float3 weights = texel_weights(
                *target.surface, texel.y, tile, size, float2(x, y) + offset);
            /* A repeating 4 × 4 arrangement of angles hides the pattern of the rays. */
            const float turn = float(((x & 3) * 4 + (y & 3) * 7 + pass * 5) & 15) *
                               float(std::numbers::pi / 8);
            float3 values[roles_num]{};
            if (!shader(texel.y, weights, turn, values)) {
              gaps[index] = 1;
            }
            for (const int i : roles.index_range()) {
              float4 &pixel = fields[i][index];
              const float3 value = values[int(roles[i])];
              if (categorical(roles[i])) {
                pixel = pixel.w > 0 ? pixel : float4(value, 1);
              }
              else {
                pixel += float4(value, 1);
              }
            }
          }
          done.fetch_add(1, std::memory_order_relaxed);
        }
        if (stopped()) {
          bake.cancel = true;
        }
        progress(float(done.load(std::memory_order_relaxed)) / total);
      });
      if (bake.cancel) {
        return;
      }
    }
    for (const int i : roles.index_range()) {
      threading::parallel_for(IndexRange(count), 4096, [&](const IndexRange range) {
        for (const int64_t index : range) {
          float4 &pixel = fields[i][index];
          if (pixel.w > 0) {
            float3 value = pixel.xyz() / pixel.w;
            if (direction(roles[i])) {
              value = math::normalize(value * 2.0f - 1.0f) * 0.5f + 0.5f;
            }
            pixel = float4(value, 1);
          }
        }
      });
      if (i == 0) {
        for (const int64_t index : IndexRange(count)) {
          bake.covered += fields[i][index].w > 0;
          bake.missed += gaps[index];
        }
      }
      if (roles[i] != Role::Coverage) {
        pad(fields[i], size, settings.padding);
      }
      bake.maps.append({roles[i], tile, std::move(fields[i])});
    }
    bake.gaps.add_new(tile, std::move(gaps));
  }
  bake.finished = true;
}

Vector<Object *> find_objects(Main &main, const StringRef uids)
{
  Vector<Object *> result;
  int64_t start = 0;
  while (start < uids.size()) {
    const int64_t end = std::min(uids.find(',', start), uids.size());
    const std::string text = uids.substr(start, (end < 0 ? uids.size() : end) - start);
    if (ID *id = BKE_libblock_find_session_uid(&main, ID_OB, uint32_t(std::atoll(text.c_str())))) {
      result.append_non_duplicates(id_cast<Object *>(id));
    }
    if (end < 0) {
      break;
    }
    start = end + 1;
  }
  return result;
}

/** Copy the parts of an evaluated object that the worker needs. */
const char *capture(const Depsgraph &graph,
                    Object &object,
                    Map<const Material *, int> &materials,
                    int &parts,
                    const int roles,
                    const StringRef attribute,
                    std::unique_ptr<Surface> &result)
{
  Object *evaluated = DEG_get_evaluated(&graph, &object);
  const Mesh *mesh = evaluated && object.type == OB_MESH ? BKE_object_get_evaluated_mesh(evaluated) :
                                                           nullptr;
  if (!mesh || mesh->faces_num == 0) {
    return "has no faces";
  }
  auto surface = std::make_unique<Surface>();
  surface->mesh.reset(BKE_mesh_copy_for_eval(*mesh));
  const Mesh &copy = *surface->mesh;
  surface->to_world = evaluated->object_to_world();
  bool valid = false;
  surface->to_local = math::invert(surface->to_world, valid);
  if (!valid) {
    return "has no size in one direction";
  }
  surface->normal_to_world = math::transpose(float3x3(surface->to_local));
  surface->positions = copy.vert_positions();
  surface->corner_verts = copy.corner_verts();
  surface->tris = copy.corner_tris();
  surface->tri_faces = copy.corner_tri_faces();
  surface->corner_normals = copy.corner_normals();
  surface->vert_normals = copy.vert_normals();
  const bke::AttributeAccessor attributes = copy.attributes();
  const VArray<int> slots = *attributes.lookup_or_default<int>(
      "material_index", bke::AttrDomain::Face, 0);
  surface->face_material.reinitialize(copy.faces_num);
  for (const int face : IndexRange(copy.faces_num)) {
    const int slot = std::clamp(slots[face], 0, std::max(0, object.totcol - 1));
    const Material *material = BKE_object_material_get(&object, slot + 1);
    surface->face_material[face] = materials.lookup_or_add(material, int(materials.size()));
  }
  if (roles & (1 << int(Role::ObjectID))) {
    DisjointSet<int> islands(copy.verts_num);
    for (const int2 &edge : copy.edges()) {
      islands.join(edge.x, edge.y);
    }
    Map<int, int> numbers;
    surface->vert_part.reinitialize(copy.verts_num);
    for (const int vert : IndexRange(copy.verts_num)) {
      surface->vert_part[vert] = numbers.lookup_or_add_cb(islands.find_root(vert),
                                                          [&]() { return parts++; });
    }
  }
  if (roles & (1 << int(Role::Attribute))) {
    const StringRef name = attribute.is_empty() ? StringRef(copy.active_color_attribute ?
                                                                copy.active_color_attribute :
                                                                "") :
                                                  attribute;
    if (const auto values = *attributes.lookup<ColorGeometry4f>(name, bke::AttrDomain::Corner)) {
      surface->attribute = values;
    }
    else {
      return "does not have this attribute";
    }
  }
  result = std::move(surface);
  return nullptr;
}

const char *prepare_target(Surface &surface,
                           const Object &object,
                           const Material &material,
                           const StringRefNull uv_map,
                           const int size)
{
  const Mesh &mesh = *surface.mesh;
  if (!mesh.uv_map_names().contains(uv_map)) {
    return "needs the UV map of the paint";
  }
  surface.uv = *mesh.attributes().lookup<float2>(uv_map, bke::AttrDomain::Corner);
  const VArray<int> slots = *mesh.attributes().lookup_or_default<int>(
      "material_index", bke::AttrDomain::Face, 0);
  surface.receives.reinitialize(mesh.faces_num);
  bool any = false;
  for (const int face : IndexRange(mesh.faces_num)) {
    const int slot = std::clamp(slots[face], 0, std::max(0, object.totcol - 1));
    surface.receives[face] = BKE_object_material_get(const_cast<Object *>(&object), slot + 1) ==
                             &material;
    any |= surface.receives[face];
  }
  if (!any) {
    return "has no faces with this material";
  }
  float3 low(std::numeric_limits<float>::max()), high(std::numeric_limits<float>::lowest());
  for (const float3 &position : surface.positions) {
    math::min_max(position, low, high);
  }
  surface.low = low;
  surface.extent = high - low;
  /* One size for a whole face, even if its UVs are distorted. */
  Array<double> areas(mesh.faces_num, 0), uv_areas(mesh.faces_num, 0);
  for (const int tri : surface.tris.index_range()) {
    const int3 &t = surface.tris[tri];
    const float2 a = surface.uv[t[0]], e1 = surface.uv[t[1]] - a, e2 = surface.uv[t[2]] - a;
    uv_areas[surface.tri_faces[tri]] += std::abs(double(e1.x) * e2.y - double(e1.y) * e2.x);
    float3 p[3];
    for (const int i : IndexRange(3)) {
      p[i] = math::transform_point(surface.to_world, surface.positions[surface.corner_verts[t[i]]]);
    }
    areas[surface.tri_faces[tri]] += math::length(math::cross(p[1] - p[0], p[2] - p[0]));
  }
  surface.texel_size.reinitialize(mesh.faces_num);
  for (const int face : IndexRange(mesh.faces_num)) {
    surface.texel_size[face] = float(std::sqrt(areas[face] / std::max(uv_areas[face], 1e-12)) / size);
  }
  return nullptr;
}

/** "arm_low" and "arm_high" belong together, as do "arm" and "arm_high". */
std::string match_name(const Object &object)
{
  std::string name = object.id.name + 2;
  const int64_t dot = StringRef(name).rfind('.');
  if (dot > 0 && name.size() - dot == 4 &&
      std::all_of(name.begin() + dot + 1, name.end(), [](const char c) { return c >= '0' && c <= '9'; }))
  {
    name.resize(dot);
  }
  for (char &c : name) {
    c = char(std::tolower(uchar(c)));
  }
  for (const StringRef suffix : {"_low", "_high", "_lp", "_hp", "_lowpoly", "_highpoly", "_lo", "_hi"}) {
    if (StringRef(name).endswith(suffix)) {
      return name.substr(0, name.size() - suffix.size());
    }
  }
  return name;
}

std::unique_ptr<Bake> prepare(bContext *C, wmOperator *op)
{
  Main &main = *CTX_data_main(C);
  Object *active = CTX_data_active_object(C);
  Material *material = active ? BKE_object_material_get(active, active->actcol) : nullptr;
  const auto fail = [&](const Object *object, const char *error) -> std::unique_ptr<Bake> {
    if (object) {
      BKE_reportf(op->reports, RPT_ERROR, "%s %s", object->id.name + 2, error);
    }
    else {
      BKE_report(op->reports, RPT_ERROR, error);
    }
    return nullptr;
  };
  if (!material || !material->native_paint.version || !ID_IS_EDITABLE(material) ||
      bke::material_paint::validate(material->native_paint))
  {
    return fail(nullptr, "Start painting on this material first");
  }
  if (bke::material_paint::set_locked(material->native_paint)) {
    return fail(nullptr, bke::material_paint::set_locked_message);
  }
  auto bake = std::make_unique<Bake>();
  Settings &settings = bake->settings;
  settings.roles = RNA_enum_get(op->ptr, "maps");
  settings.size = material->native_paint.resolution;
  settings.samples = RNA_int_get(op->ptr, "samples");
  settings.antialias = RNA_int_get(op->ptr, "antialias");
  settings.padding = RNA_int_get(op->ptr, "padding");
  settings.distance = RNA_float_get(op->ptr, "distance");
  settings.front = RNA_float_get(op->ptr, "front");
  settings.back = RNA_float_get(op->ptr, "back");
  settings.edge_width = RNA_float_get(op->ptr, "edge_width");
  settings.directx = RNA_boolean_get(op->ptr, "directx");
  bake->tiles = bke::material_paint::tile_numbers(material->native_paint);
  bake->material_uid = material->id.session_uid;
  if (!settings.roles) {
    return fail(nullptr, "Choose at least one map");
  }

  Vector<Object *> lows = find_objects(main, RNA_string_get(op->ptr, "targets"));
  if (lows.is_empty()) {
    lows.append(active);
  }
  const Vector<Object *> highs = find_objects(main, RNA_string_get(op->ptr, "sources"));
  const Vector<Object *> blockers = find_objects(main, RNA_string_get(op->ptr, "occluders"));
  const Vector<Object *> cages = find_objects(main, RNA_string_get(op->ptr, "cage"));
  for (const Object *object : highs) {
    if (lows.contains(const_cast<Object *>(object)) || cages.contains(const_cast<Object *>(object))) {
      return fail(object, "cannot be the painted mesh or the cage and the source of detail");
    }
  }
  if (!cages.is_empty() && lows.size() != 1) {
    return fail(nullptr, "A cage works with one painted object");
  }
  Set<ID *> ids;
  for (const Span<Object *> objects : {lows.as_span(), highs.as_span(), blockers.as_span(), cages.as_span()}) {
    for (Object *object : objects) {
      ids.add(&object->id);
    }
  }

  /* Sculpting and mesh editing keep their changes to themselves until now. */
  ED_editors_flush_edits(&main);
  Depsgraph *graph = DEG_graph_new(
      &main, CTX_data_scene(C), CTX_data_view_layer(C), DAG_EVAL_VIEWPORT);
  DEG_disable_visibility_optimization(graph);
  DEG_graph_build_from_ids(graph, Vector<ID *>(ids.begin(), ids.end()));
  DEG_evaluate_on_refresh(graph);

  const std::string uv_map = RNA_string_get(op->ptr, "uv_map");
  const std::string attribute = RNA_string_get(op->ptr, "attribute");
  Map<const Material *, int> materials;
  int parts = 0;
  const Object *culprit = nullptr;
  const char *error = [&]() -> const char * {
    const int detail = 1 << int(Role::ObjectID) | 1 << int(Role::Attribute);
    for (Object *object : lows) {
      culprit = object;
      Target target;
      if (const char *error = capture(*graph, *object, materials, parts,
                                      highs.is_empty() ? settings.roles : settings.roles & ~detail,
                                      attribute, target.surface))
      {
        return error;
      }
      if (const char *error = prepare_target(
              *target.surface, *object, *material, uv_map, settings.size))
      {
        return error;
      }
      bake->targets.append(std::move(target));
    }
    for (Object *object : highs) {
      culprit = object;
      std::unique_ptr<Surface> surface;
      if (const char *error = capture(
              *graph, *object, materials, parts, settings.roles, attribute, surface))
      {
        return error;
      }
      bake->sources.append(std::move(surface));
    }
    const bool match = RNA_boolean_get(op->ptr, "match_names");
    for (const int i : lows.index_range()) {
      for (const int j : highs.index_range()) {
        if (!match || match_name(*lows[i]) == match_name(*highs[j])) {
          bake->targets[i].sources.append(j);
        }
      }
      if (!highs.is_empty() && bake->targets[i].sources.is_empty()) {
        culprit = lows[i];
        return "has no high detail mesh with a matching name";
      }
    }
    for (Object *object : blockers) {
      if (lows.contains(object) || highs.contains(object)) {
        continue;
      }
      culprit = object;
      std::unique_ptr<Surface> surface;
      if (const char *error = capture(*graph, *object, materials, parts, 0, "", surface)) {
        return error;
      }
      bake->occluders.append(std::move(surface));
    }
    if (!cages.is_empty() && !highs.is_empty()) {
      culprit = cages[0];
      std::unique_ptr<Surface> &cage = bake->targets[0].cage;
      if (const char *error = capture(*graph, *cages[0], materials, parts, 0, "", cage)) {
        return error;
      }
      const Mesh &a = *cage->mesh, &b = *bake->targets[0].surface->mesh;
      if (a.verts_num != b.verts_num || a.faces_num != b.faces_num ||
          cage->corner_verts != bake->targets[0].surface->corner_verts ||
          a.face_offsets() != b.face_offsets())
      {
        return "must be an inflated copy of the painted mesh with the same vertices";
      }
      /* Both use the triangles of the painted mesh. */
      cage->tris = bake->targets[0].surface->tris;
    }
    return nullptr;
  }();
  DEG_graph_free(graph);
  return error ? fail(culprit, error) : std::move(bake);
}

void set_property(Image &image, const char *name, const double value)
{
  IDPropertyTemplate property{};
  property.d = value;
  IDP_AddToGroup(IDP_EnsureProperties(&image.id), IDP_New(IDP_DOUBLE, &property, name));
}

void set_property(Image &image, const char *name, const StringRef value)
{
  IDP_AddToGroup(IDP_EnsureProperties(&image.id), IDP_NewString(value, name));
}

/** Leave the finished maps as images that the calling operator attaches to the layers. */
const char *publish(Main &main, Bake &bake)
{
  Material *material = id_cast<Material *>(
      BKE_libblock_find_session_uid(&main, ID_MA, bake.material_uid));
  if (!material || material->native_paint.resolution != bake.settings.size ||
      bke::material_paint::tile_numbers(material->native_paint) != bake.tiles)
  {
    return "The paint changed its size or tiles while baking. Bake again";
  }
  const auto write = [&](const char *name, const bool floating, const auto &fill) -> Image * {
    Image *image = nullptr;
    const float clear[4] = {};
    if (bke::material_paint::create_canvas(
            main, material->native_paint, name, floating, true, clear, image, bake.tiles))
    {
      if (image) {
        BKE_id_free(&main, image);
      }
      return nullptr;
    }
    image->alpha_mode = IMA_ALPHA_CHANNEL_PACKED;
    for (const ImageTile &tile : image->tiles) {
      ImageUser user;
      BKE_imageuser_default(&user);
      user.tile = tile.tile_number;
      ImBuf *ibuf = BKE_image_acquire_ibuf(image, &user, nullptr);
      if (ibuf) {
        fill(*ibuf, image->source == IMA_SRC_TILED ? tile.tile_number : 1001);
        IMB_partial_update_mark_full(ibuf);
        IMB_mark_dirty(ibuf);
      }
      BKE_image_release_ibuf(image, ibuf, nullptr);
    }
    /* The new image belongs to nobody until it is attached. */
    id_us_min(&image->id);
    if (!BKE_image_memorypack(image)) {
      BKE_id_free(&main, image);
      return nullptr;
    }
    return image;
  };
  Set<Role> roles;
  for (const Map2D &map : bake.maps) {
    roles.add(map.role);
  }
  Vector<Image *> images;
  for (const int i : IndexRange(roles_num)) {
    if (!roles.contains(Role(i))) {
      continue;
    }
    Image *image = write(role_items[i].name, true, [&](ImBuf &ibuf, const int tile) {
      for (Map2D &map : bake.maps) {
        if (map.role == Role(i) && map.tile == tile) {
          std::copy_n(&map.pixels[0].x, map.pixels.size() * 4, ibuf.float_data_for_write());
          map.pixels = {};
        }
      }
    });
    if (!image) {
      for (Image *other : images) {
        BKE_id_free(&main, other);
      }
      return "Not enough memory for the maps. Bake fewer at once or use a lower resolution";
    }
    set_property(*image, "gu_bake_staged", role_items[i].identifier);
    images.append(image);
  }
  if (bake.missed) {
    Image *image = write("Missed by Bake", false, [&](ImBuf &ibuf, const int tile) {
      uchar *pixels = ibuf.byte_data_for_write();
      const Array<uint8_t> *gaps = bake.gaps.lookup_ptr(tile);
      for (const int64_t i : IndexRange(int64_t(ibuf.x) * ibuf.y)) {
        std::fill_n(pixels + i * 4, 3, uchar(gaps && (*gaps)[i] ? 255 : 0));
        pixels[i * 4 + 3] = 255;
      }
    });
    if (image) {
      set_property(*image, "gu_bake_staged", "MISSED");
      set_property(*image, "missed", double(bake.missed) / double(std::max<int64_t>(1, bake.covered)));
    }
  }
  return nullptr;
}

wmOperatorStatus bake_exec(bContext *C, wmOperator *op)
{
  std::unique_ptr<Bake> bake = prepare(C, op);
  if (!bake) {
    return OPERATOR_CANCELLED;
  }
  compute(*bake, []() { return false; }, [](const float) {});
  if (const char *error = publish(*CTX_data_main(C), *bake)) {
    BKE_report(op->reports, RPT_ERROR, error);
    return OPERATOR_CANCELLED;
  }
  return OPERATOR_FINISHED;
}

/** Shared by the job and the operator, whichever ends last. */
struct BakeJob {
  std::shared_ptr<Bake> bake;
  /** Wakes the operator when the job ends while nobody touches the window. */
  wmTimer *timer = nullptr;
};

wmOperatorStatus bake_invoke(bContext *C, wmOperator *op, const wmEvent * /*event*/)
{
  wmWindowManager *wm = CTX_wm_manager(C);
  Scene *scene = CTX_data_scene(C);
  if (WM_jobs_has_running(wm, scene, WM_JOB_TYPE_OBJECT_BAKE)) {
    BKE_report(op->reports, RPT_WARNING, "Another bake is still running");
    return OPERATOR_CANCELLED;
  }
  std::shared_ptr<Bake> bake = prepare(C, op);
  if (!bake) {
    return OPERATOR_CANCELLED;
  }
  op->customdata = MEM_new<BakeJob>(
      __func__, BakeJob{bake, WM_event_timer_add(wm, CTX_wm_window(C), TIMER, 0.2)});
  wmJob *job = WM_jobs_get(wm,
                           CTX_wm_window(C),
                           scene,
                           "Baking mesh maps...",
                           WM_JOB_PROGRESS,
                           WM_JOB_TYPE_OBJECT_BAKE);
  WM_jobs_customdata_set(job, MEM_new<BakeJob>(__func__, BakeJob{bake}), [](void *data) {
    MEM_delete(static_cast<BakeJob *>(data));
  });
  WM_jobs_timer(job, 0.1, 0, 0);
  WM_jobs_callbacks(
      job,
      [](void *data, wmJobWorkerStatus *status) {
        compute(
            *static_cast<BakeJob *>(data)->bake,
            [&]() { return status->stop || G.is_break; },
            [&, mutex = std::make_shared<Mutex>()](const float value) {
              std::scoped_lock lock(*mutex);
              status->progress = std::max(status->progress, value);
              status->do_update = true;
            });
      },
      nullptr,
      nullptr,
      nullptr);
  G.is_break = false;
  WM_jobs_start(wm, job);
  WM_event_add_modal_handler(C, op);
  return OPERATOR_RUNNING_MODAL;
}

void bake_cancel(bContext *C, wmOperator *op)
{
  BakeJob *job = static_cast<BakeJob *>(op->customdata);
  if (job) {
    WM_event_timer_remove(CTX_wm_manager(C), CTX_wm_window(C), job->timer);
    job->bake->cancel = true;
    MEM_delete(job);
    op->customdata = nullptr;
  }
}

wmOperatorStatus bake_modal(bContext *C, wmOperator *op, const wmEvent * /*event*/)
{
  if (WM_jobs_has_running(CTX_wm_manager(C), CTX_data_scene(C), WM_JOB_TYPE_OBJECT_BAKE)) {
    return OPERATOR_PASS_THROUGH;
  }
  const std::shared_ptr<Bake> bake = static_cast<BakeJob *>(op->customdata)->bake;
  bake_cancel(C, op);
  if (!bake->finished) {
    BKE_report(op->reports, RPT_INFO, "Baking stopped. The earlier maps are unchanged");
    return OPERATOR_CANCELLED | OPERATOR_PASS_THROUGH;
  }
  if (const char *error = publish(*CTX_data_main(C), *bake)) {
    BKE_report(op->reports, RPT_ERROR, error);
    return OPERATOR_CANCELLED | OPERATOR_PASS_THROUGH;
  }
  PointerRNA props = WM_operator_properties_create("MATERIAL_OT_bake_attach");
  RNA_int_set(&props, "material", int(bake->material_uid));
  WM_operator_name_call(
      C, "MATERIAL_OT_bake_attach", wm::OpCallContext::ExecDefault, &props, nullptr);
  WM_operator_properties_free(&props);
  return OPERATOR_FINISHED | OPERATOR_PASS_THROUGH;
}

}  // namespace

void PAINT_OT_native_bake(wmOperatorType *ot)
{
  ot->name = "Bake Mesh Maps";
  ot->idname = "PAINT_OT_native_bake";
  ot->description = "Compute mesh maps of the active painted material as new images";
  ot->exec = bake_exec;
  ot->invoke = bake_invoke;
  ot->modal = bake_modal;
  ot->cancel = bake_cancel;
  ot->flag = OPTYPE_INTERNAL;
  RNA_def_enum_flag(ot->srna, "maps", role_items, 0, "Maps", "");
  const auto text = [&](const char *name, const char *description) {
    RNA_def_string(ot->srna, name, nullptr, 0, name, description);
  };
  text("targets", "Session numbers of the painted objects, separated by commas");
  text("sources", "Objects with the detail. Empty to use the painted mesh itself");
  text("occluders", "Objects that only cast occlusion");
  text("cage", "Inflated copy of the painted mesh");
  text("uv_map", "UV map of the paint");
  text("attribute", "Attribute to bake. Empty for the active color attribute");
  RNA_def_boolean(ot->srna, "match_names", false, "Match Names", "");
  RNA_def_boolean(ot->srna, "directx", false, "DirectX Normals", "");
  RNA_def_int(ot->srna, "samples", 32, 4, 4096, "Samples", "", 4, 4096);
  RNA_def_int(ot->srna, "antialias", 2, 1, 4, "Antialiasing", "", 1, 4);
  RNA_def_int(ot->srna, "padding", 8, 0, 256, "Padding", "", 0, 256);
  RNA_def_float(ot->srna, "distance", 0, 0, 1e6f, "Occlusion Distance", "Zero is automatic", 0, 100);
  RNA_def_float(ot->srna, "front", 0, 0, 1e6f, "Front", "Zero for both is automatic", 0, 100);
  RNA_def_float(ot->srna, "back", 0, 0, 1e6f, "Back", "", 0, 100);
  RNA_def_float(ot->srna, "edge_width", 6, 0.5f, 256, "Edge Width", "", 1, 64);
  native_forget_options(ot);
}

}  // namespace blender
