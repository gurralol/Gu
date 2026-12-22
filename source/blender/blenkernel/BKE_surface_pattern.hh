/* SPDX-License-Identifier: GPL-2.0-or-later */
#pragma once

#include "BLI_math_vector.hh"
#include "BLI_noise.hh"

namespace blender::bke::surface_pattern {

float generate(int type, const float3 &p, float seed);

/* Keep the cell center in its inner half so the compact support never crosses a boundary.
 * Rotate the lattice so a planar patch cannot fall between entire slices of pores.
 * Keep in sync with surface_patterns.pore_nodes. Relief sign belongs to the caller. */
inline float pores(const float3 &position, const float size, const float seed,
                   const float scale = 1, const float density = 1)
{
  const float3 q = position / std::max(1e-8f, size);
  const float3 p = float3(2 * q.x - 2 * q.y + q.z,
                          2 * q.x + q.y - 2 * q.z,
                          q.x + 2 * q.y + 2 * q.z) / 3.0f + float3(0.5f);
  const float3 cell = math::floor(p);
  const float3 random = noise::hash_float_to_float3(float4(cell, seed));
  if (density < 1 && noise::hash_float_to_float(float4(cell, seed + 17)) >= density) {
    return 0;
  }
  const float3 d = (p - cell - (0.25f + 0.5f * random)) / scale;
  const float f = std::max(0.0f, 1.0f - 16.0f * math::length_squared(d));
  return f * f;
}

inline float fur(const float3 &p, const float seed, const float3 &flow,
                 const float scale = 1, const float density = .65f, const int type = 4)
{
  const float3 cell = math::floor(p);
  const float3 random = noise::hash_float_to_float3(float4(cell, seed));
  if (density < 1 && noise::hash_float_to_float(float4(cell, seed + 17)) >= density) {
    return 0;
  }
  const float3 d = (p - cell - (float3(.4f, .4f, .48f) + float3(.2f, .2f, .04f) * random)) / scale;
  const float3 dir = math::is_zero(flow) ? float3(1, 0, 0) : math::normalize(flow);
  const float along = math::dot(d, dir);
  const float3 radial = d - dir * along;
  const float width = type == 15 ? 220 : type == 16 ? 28 : 65;
  const float f = std::max(0.0f, 1 - 6.25f * along * along - width * math::length_squared(radial));
  if (type == 16) {
    return f * f * (.65f + .35f * std::cos(56.548668f * math::length(radial)));
  }
  return f * f;
}

}  // namespace blender::bke::surface_pattern
