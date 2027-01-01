/* SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include "BLI_array.hh"
#include "BLI_math_vector.hh"
#include "BLI_task.hh"

namespace blender::bke::material_paint::style {

struct Settings {
  float contrast, simplify, levels, protect;
  float palette, weave;
  float3 shadow, middle, light;
};

inline float luminance(const float3 c)
{
  return .2126f * c.x + .7152f * c.y + .0722f * c.z;
}

/* Source and result store straight linear color and coverage separately. */
inline void apply(const Span<float4> input,
                  const int size,
                  const Settings &settings,
                  const MutableSpan<float4> result)
{
  const auto contrast = [&](const float3 c) {
    return math::max(float3(0), float3(.18f) + (c - .18f) * settings.contrast);
  };
  threading::parallel_for(IndexRange(size), 4, [&](IndexRange rows) {
    for (const int64_t y : rows) {
      for (int x = 0; x < size; x++) {
        const int64_t index = y * size + x;
        const float4 center = input[index];
        const float3 base = contrast(center.xyz());
        float3 rgb = base;
        float4 mean(0);
        float3 total = base;
        float weight = 1;
        if (settings.simplify || settings.protect) {
          for (int j = -1; j <= 1; j++) {
            for (int i = -1; i <= 1; i++) {
              const int px = std::clamp(x + i, 0, size - 1);
              const int py = std::clamp(int(y) + j, 0, size - 1);
              const float4 pixel = input[int64_t(py) * size + px];
              mean += pixel;
              if (settings.simplify && (i || j) && px == x + i && py == y + j) {
                const float3 c = contrast(pixel.xyz());
                const float3 d = c - base;
                const float w = pixel.w * std::exp(-14 * math::dot(d, d));
                total += c * w;
                weight += w;
              }
            }
          }
        }
        if (settings.simplify) {
          const float3 c = total / weight;
          const float l = luminance(c);
          const float steps = settings.levels - 1;
          const float band = std::nearbyint(std::sqrt(l) * steps) / steps;
          rgb += settings.simplify * (c * (band * band / std::max(l, 1e-6f)) - rgb);
        }
        if (settings.protect) {
          const float detail = math::reduce_max(math::abs(center - mean / 9.0f));
          rgb += settings.protect * std::min(1.0f, detail * 8) * (center.xyz() - rgb);
        }
        if (settings.palette) {
          const float level = 2 * std::sqrt(std::clamp(luminance(rgb), 0.0f, 1.0f));
          const float3 mapped = settings.shadow +
                                std::min(level, 1.0f) * (settings.middle - settings.shadow) +
                                std::max(0.0f, level - 1) * (settings.light - settings.middle);
          rgb += settings.palette * (mapped - rgb);
        }
        if (settings.weave) {
          const float fibers = float(std::sin(x * 1.35 + .24 * std::sin(y * .18)) * std::cos(y * 1.46));
          rgb *= 1 + .105f * settings.weave * fibers;
        }
        result[index] = float4(rgb, center.w);
      }
    }
  });
}

}  // namespace blender::bke::material_paint::style
