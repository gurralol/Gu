/* SPDX-License-Identifier: GPL-2.0-or-later */
#include "BKE_surface_pattern.hh"
#include "DNA_node_types.h"

namespace blender::bke::surface_pattern {

/* Stable identifiers correspond to surface_patterns.KINDS. The original pore and
 * fur versions keep their own entry points for the sculpt tools. */
float generate(const int type, const float3 &p, const float seed)
{
  const float4 q(p, seed);
  noise::VoronoiParams params{};
  params.randomness = 1;
  switch (type) {
    case 2:
      return noise::perlin(q);
    case 5:
      return noise::perlin_fractal_distorted(q, 4, .5f, 2, 0, 0, 0, SHD_NOISE_FBM, true);
    case 6:
      return std::min(1.0f, noise::voronoi_f1(params, q).distance);
    case 7:
      return 1 - std::abs(2 * noise::perlin(q) - 1);
    case 8:
      return noise::hash_float_to_float(float4(math::floor(p), seed));
    case 9: {
      const float warp = noise::perlin(float4(p * float3(.45f, .8f, .45f), seed));
      const float line = .5f + .5f * std::cos(6.2831853f * (p.y + .7f * warp));
      return line * line * line * line;
    }
    case 10:
      return noise::perlin(float4(p * 5, seed));
    case 11:
    case 12:
    case 13: {
      const float warp = noise::perlin(q) - .5f;
      const float y = p.y * (type == 11 ? 1.6f : 1.1547f) + .18f * warp;
      const float row = std::floor(y);
      const float x = std::abs(math::fract(p.x + .5f * row + .12f * warp) - .5f);
      const float v = math::fract(y) - .5f;
      if (type == 11) {
        const float arc = math::fract(v + 1.4f * x * x + .5f);
        return std::min(1.0f, 16 * arc) * (1 - .7f * arc);
      }
      const float dist = type == 12 ? std::sqrt(x * x + v * v) :
                                      std::max(x, .5f * x + .85f * std::abs(v));
      return std::clamp((.5f - dist) * 9, 0.0f, 1.0f) * (1 - .55f * dist);
    }
    case 14:
      return std::min(1.0f, 7 * noise::voronoi_distance_to_edge(params, q));
    case 17:
    case 18:
    case 19: {
      const float warp = type == 17 ? 1.4f * noise::perlin(float4(p * .65f, seed)) :
                         type == 18 ? .09f * noise::perlin(float4(p * 6, seed)) : 0;
      const float d = noise::voronoi_distance_to_edge(params, float4(p + warp, seed));
      const float rim = std::max(0.0f, 1 - d * (type == 18 ? 42 : type == 17 ? 14 : 6));
      return type == 19 ? 1 - rim * rim : rim * rim;
    }
    case 20: {
      const float warp = noise::perlin(float4(p * .6f, seed));
      const float3 stretched = p * float3(2, .28f, 2) + .55f * warp;
      return std::min(1.0f, 8 * noise::voronoi_distance_to_edge(params, float4(stretched, seed))) *
             (.45f + .55f * noise::perlin(float4(p * 4, seed)));
    }
    case 21: {
      const float fbm = noise::perlin_fractal_distorted(q, 4, .5f, 2, 0, 0, 0, SHD_NOISE_FBM, true);
      return std::abs(2 * fbm - 1);
    }
    case 22: {
      const float rings = math::length(float2(p.x, p.z)) + .65f * noise::perlin(q);
      const float line = .5f + .5f * std::cos(6.2831853f * rings);
      return line * line * line;
    }
    default:
      return 0;
  }
}

}  // namespace blender::bke::surface_pattern
