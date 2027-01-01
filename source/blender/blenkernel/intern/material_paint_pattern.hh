/* SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include "BKE_surface_pattern.hh"
#include "BLI_string_ref.hh"

namespace blender::bke::material_paint::pattern {

/* Same stable indices as surface_pattern::generate. 3 is an external image. */
enum class Kind { None, Pores, Noise, Image, Fur, FBM, Voronoi, Ridged, White, Wrinkle, Grain,
                  Fish, Reptile, Hex, Irregular, Strands, Clumps, Veins, Cracks, Cells, Bark, Rock,
                  Wood };

inline Kind kind(const StringRef role)
{
  static constexpr const char *names[] = {
      "", "PORES", "NOISE", "IMAGE", "FUR", "FBM", "VORONOI", "RIDGED", "WHITE", "WRINKLE",
      "GRAIN", "FISH", "REPTILE", "HEX", "IRREGULAR", "STRANDS", "CLUMPS", "VEINS", "CRACKS",
      "CELLS", "BARK", "ROCK", "WOOD"};
  if (!role.startswith("SURFACE.") || role.size() <= 8) {
    return Kind::None;
  }
  for (int i = 1; i < int(ARRAY_SIZE(names)); i++) {
    if (role.drop_prefix(8) == names[i]) {
      return Kind(i);
    }
  }
  return Kind::None;
}

inline float sample(const Kind kind,
                    const float3 p,
                    const float seed,
                    const float angle,
                    const float3 flow = float3(0),
                    const float scale = 0,
                    const float density = 0)
{
  if (kind == Kind::Pores) {
    return surface_pattern::pores(p, 1, seed, std::clamp(1 + scale, .25f, 1.25f), 1 + density);
  }
  if (ELEM(kind, Kind::Fur, Kind::Strands, Kind::Clumps) ||
      (kind >= Kind::Fish && kind <= Kind::Irregular))
  {
    const float3 axis = math::length(flow) < .00001f ?
                            float3(std::cos(angle), std::sin(angle), 0) : flow;
    if (ELEM(kind, Kind::Fur, Kind::Strands, Kind::Clumps)) {
      return surface_pattern::fur(p + .5f, seed, axis, std::clamp(1 + scale, .25f, 1.25f),
                                  .65f + density, int(kind));
    }
    const float rotation = std::atan2(axis.y, axis.x);
    const float c = std::cos(rotation), s = std::sin(rotation);
    const float3 local(c * p.x + s * p.y, c * p.y - s * p.x, p.z);
    return surface_pattern::generate(int(kind), local / std::max(.25f, 1 + scale), seed);
  }
  return surface_pattern::generate(int(kind), p, seed);
}

}  // namespace blender::bke::material_paint::pattern
