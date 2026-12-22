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
    default:
      return 0;
  }
}

}  // namespace blender::bke::surface_pattern
