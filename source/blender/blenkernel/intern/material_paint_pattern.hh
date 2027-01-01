/* SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include "BLI_math_vector.hh"
#include "BLI_noise.hh"
#include "BLI_string_ref.hh"
#include "DNA_node_types.h"

namespace blender::bke::material_paint::pattern {

enum class Kind { None, Noise, FBM, Ridged, Grain, Wrinkle, White, Voronoi, Cells, Veins, Cracks,
                  Wood, Rock, Bark };

inline Kind kind(const StringRef role)
{
  static constexpr const char *names[] = {"SURFACE.NOISE", "SURFACE.FBM", "SURFACE.RIDGED",
                                          "SURFACE.GRAIN", "SURFACE.WRINKLE", "SURFACE.WHITE",
                                          "SURFACE.VORONOI", "SURFACE.CELLS", "SURFACE.VEINS",
                                          "SURFACE.CRACKS", "SURFACE.WOOD", "SURFACE.ROCK",
                                          "SURFACE.BARK"};
  for (int i = 0; i < int(ARRAY_SIZE(names)); i++) {
    if (role == names[i]) {
      return Kind(i + 1);
    }
  }
  return Kind::None;
}

inline float sample(const Kind kind, const float3 p, const float seed)
{
  const auto signal = [seed](float3 q, float detail = 0) {
    return noise::perlin_fractal_distorted(
        float4(q, seed), detail, .5f, 2.0f, 0, 0, 0, SHD_NOISE_FBM, true);
  };
  const auto wave = [](float cycles, float power) {
    return std::pow(0.5f + 0.5f * std::cos(cycles * float(2 * M_PI)), power);
  };
  noise::VoronoiParams params{};
  params.randomness = 1;
  params.scale = 1;
  const auto edge = [&](float3 q) {
    return noise::voronoi_distance_to_edge(params, float4(q, seed));
  };
  switch (kind) {
    case Kind::Noise:
      return signal(p);
    case Kind::FBM:
      return signal(p, 4);
    case Kind::Ridged:
      return 1 - std::abs(signal(p) * 2 - 1);
    case Kind::Grain:
      return signal(p * 5);
    case Kind::Wrinkle:
      return wave(p.y + .7f * signal(p * float3(.45f, .8f, .45f)), 4);
    case Kind::White:
      return noise::hash_float_to_float(float4(math::floor(p), seed));
    case Kind::Voronoi:
      return std::min(1.0f, noise::voronoi_f1(params, float4(p, seed)).distance);
    case Kind::Cells:
    case Kind::Veins:
    case Kind::Cracks: {
      const bool veins = kind == Kind::Veins, cells = kind == Kind::Cells;
      const float warp = cells ? 0 : (veins ? 1.4f : .09f) * signal(p * (veins ? .65f : 6));
      const float rim = std::max(0.0f, 1 - (cells ? 6 : veins ? 14 : 42) * edge(p + warp));
      return cells ? 1 - rim * rim : rim * rim;
    }
    case Kind::Wood:
      return wave(std::hypot(p.x, p.z) + .65f * signal(p), 3);
    case Kind::Rock:
      return std::abs(signal(p, 4) * 2 - 1);
    case Kind::Bark: {
      const float3 stretched = p * float3(2, .28f, 2) + .55f * signal(p * .6f);
      return std::min(1.0f, 8 * edge(stretched)) * (.55f * signal(p * 4) + .45f);
    }
    case Kind::None:
      return 0;
  }
  BLI_assert_unreachable();
  return 0;
}

}  // namespace blender::bke::material_paint::pattern
