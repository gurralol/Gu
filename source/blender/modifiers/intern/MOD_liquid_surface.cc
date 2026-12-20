/* SPDX-FileCopyrightText: 2026 Blender Authors
 *
 * SPDX-License-Identifier: GPL-2.0-or-later */

#include "BLI_map.hh"
#include "BLI_math_matrix.hh"
#include "BLI_math_vector.hh"
#include "BKE_attribute.hh"
#include "BKE_mesh.hh"
#include "BKE_modifier.hh"
#include "DNA_mesh_types.h"
#include "DNA_object_types.h"
#include "MOD_liquid.hh"

namespace blender::physics_world {
namespace {

using Sample = xpbd::liquid::GridSample;

/* A compact density field keeps disconnected drops independent of the distance between them.
 * Keep the grid fixed in world space, including across replay and render evaluations. */
struct Surface {
  static constexpr double iso = 0.68;
  Map<int3, Sample> grid;
  Map<std::pair<int3, int3>, int> crossings;
  Vector<double3> positions, velocities;
  Vector<int3> faces;

  bool accumulate(Span<float3> particles, const double cell, const int detail)
  {
    const double support = 1.6 * detail;
    const int extent = int(std::ceil(support));
    for (int i = 0; i < particles.size(); i += 2) {
      const double3 center = double3(particles[i]) / cell;
      if (!(math::reduce_max(math::abs(center)) < 2.0e9)) {
        return false;
      }
      const int3 base(math::floor(center));
      for (int z = -extent + 1; z <= extent; z++) {
        for (int y = -extent + 1; y <= extent; y++) {
          for (int x = -extent + 1; x <= extent; x++) {
            const int3 key = base + int3(x, y, z);
            const double q = 1 - math::length_squared(double3(key) - center) / (support * support);
            if (q > 0) {
              Sample &s = grid.lookup_or_add_default(key);
              s.weight += q * q * q;
              s.velocity += double3(particles[i + 1]) * (q * q * q);
            }
          }
        }
      }
      if (grid.size() > 4000000) {
        return false;
      }
    }
    return true;
  }

  /* Edges are always directed from inside to outside. Adjacent tetrahedra therefore reuse
   * the exact same crossing, including across cube boundaries. */
  int vertex(const int3 &a, const int3 &b, const xpbd::liquid::Output *output = nullptr)
  {
    return crossings.lookup_or_add_cb({a, b}, [&]() {
      const auto sample = [&](const int3 &key) {
        if (!output) {
          return grid.lookup_default(key, {});
        }
        const int3 k = key - output->origin;
        return output->samples[k.x + output->size.x * (k.y + output->size.y * k.z)];
      };
      const Sample s = sample(a), t = sample(b);
      const double f = std::clamp((s.weight - iso) / (s.weight - t.weight), 1e-4, 1.0 - 1e-4);
      positions.append(double3(a) + f * double3(b - a));
      velocities.append(((1 - f) * s.velocity + f * t.velocity) /
                        ((1 - f) * s.weight + f * t.weight));
      return int(positions.size() - 1);
    });
  }

  void triangle(int a, int b, int c, const double3 &out)
  {
    const double3 n = math::cross(positions[b] - positions[a], positions[c] - positions[a]);
    if (math::dot(n, out) < 0) {
      std::swap(b, c);
    }
    faces.append(int3(a, b, c));
  }

  void weld(const xpbd::liquid::Output &output)
  {
    const int3 size = output.size;
    for (int i = 0; i < int(output.patches.size()); i++) {
      const auto &patch = output.patches[i];
      if (!patch.size) {
        continue;
      }
      const int3 origin = output.origin + int3(i % size.x, i / size.x % size.y, i / size.x / size.y);
      const auto corner = [&](int k) {
        return origin + int3(k & 1, (k >> 1) & 1, (k >> 2) & 1);
      };
      for (int j = 0; j < patch.size; j += 3) {
        int v[3];
        for (int k = 0; k < 3; k++) {
          const int edge = patch.edges[j + k];
          v[k] = vertex(corner(edge >> 3), corner(edge), &output);
        }
        const int edge = patch.edges[j];
        triangle(v[0], v[1], v[2], double3(corner(edge) - corner(edge >> 3)));
      }
    }
  }

  void extract()
  {
    /* The same body diagonal and face splits in every cell avoid ambiguous checkerboard cases. */
    constexpr int ring[] = {1, 3, 2, 6, 4, 5, 1};
    const auto offset = [](int i) { return int3(i & 1, (i >> 1) & 1, i >> 2); };
    for (const int3 &key : grid.keys()) {
      if (grid.lookup(key).weight < iso) {
        continue;
      }
      for (int owner = 0; owner < 8; owner++) {
        const int3 origin = key - offset(owner);
        int mask = 0;
        for (int i = 0; i < 8; i++) {
          if (grid.lookup_default(origin + offset(i), {}).weight >= iso) {
            mask |= 1 << i;
          }
        }
        /* Only the first interior corner emits this cell. */
        if (mask == 255 || (mask & ((1 << owner) - 1))) {
          continue;
        }
        for (int j = 0; j < 6; j++) {
          int3 in[4], out[4];
          int ni = 0, no = 0;
          for (int k : {0, ring[j], ring[j + 1], 7}) {
            if (mask & (1 << k)) {
              in[ni++] = origin + offset(k);
            }
            else {
              out[no++] = origin + offset(k);
            }
          }
          if (!ni || !no) {
            continue;
          }
          const double3 direction(out[0] - in[0]);
          const int a = vertex(in[0], out[0]);
          const int b = ni == 1 ? vertex(in[0], out[1]) : vertex(in[1], out[0]);
          const int c = no == 1 ? vertex(in[2], out[0]) : vertex(in[0], out[no - 1]);
          triangle(a, b, c, direction);
          if (ni == 2) {
            triangle(b, vertex(in[1], out[1]), c, direction);
          }
        }
      }
    }
  }
};
}  // namespace

Mesh *liquid_surface(const ModifierEvalContext &ctx,
                     const Mesh &mesh,
                     LiquidModifierData &data,
                     Span<float3> particles,
                     const xpbd::liquid::Output *output)
{
  const double cell = double(data.spacing) / data.surface_detail;
  Surface surface;
  if (output) {
    surface.weld(*output);
  }
  else if (!surface.accumulate(particles, cell, data.surface_detail)) {
    BKE_modifier_set_error(ctx.object, &data.modifier, "Liquid grid too large. Reduce surface detail");
    return nullptr;
  }
  else {
    surface.extract();
  }
  Mesh *result = BKE_mesh_new_nomain(
      surface.positions.size(), 0, surface.faces.size(), surface.faces.size() * 3);
  BKE_mesh_copy_parameters_for_eval(result, &mesh);
  const float4x4 local = ctx.object->world_to_object();
  auto attributes = result->attributes_for_write();
  auto velocities = attributes.lookup_or_add_for_write_only_span<float3>("velocity",
                                                                         bke::AttrDomain::Point);
  MutableSpan<float3> positions = result->vert_positions_for_write();
  for (const int i : positions.index_range()) {
    positions[i] = math::transform_point(local, float3(surface.positions[i] * cell));
    velocities.span[i] = math::transform_direction(local, float3(surface.velocities[i]));
  }
  velocities.finish();
  MutableSpan<int> offsets = result->face_offsets_for_write();
  MutableSpan<int> corners = result->corner_verts_for_write();
  const bool flip = math::determinant(local) < 0;
  for (const int i : surface.faces.index_range()) {
    offsets[i] = i * 3;
    const int3 face = surface.faces[i];
    corners[i * 3] = face.x;
    corners[i * 3 + 1] = flip ? face.z : face.y;
    corners[i * 3 + 2] = flip ? face.y : face.z;
  }
  bke::mesh_calc_edges(*result, false, false);
  return result;
}

}  // namespace blender::physics_world
