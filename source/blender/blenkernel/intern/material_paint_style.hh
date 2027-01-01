/* SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include "BKE_material_brushwork.hh"
#include "BLI_array.hh"
#include "BLI_hash_c.hh"
#include "BLI_rand.hh"
#include "BLI_math_vector.hh"
#include "BLI_task.hh"

namespace blender::bke::material_paint::style {

struct Settings {
  float contrast, simplify, levels, protect;
  float palette, weave;
  float strokes, direction, grain;
  int size, seed;
  float3 shadow, middle, light;
  float edge, cavity, lighting;
  float3 tint;
  const float *curvature, *illumination;
  int source_size, stride;
};

inline int mark_count(const Settings &settings, const int size)
{
  if (!settings.strokes) {
    return 0;
  }
  const int n = (size + settings.size - 1) / settings.size;
  return n * n;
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
        const float detail = math::reduce_max(math::abs(center - mean / 9.0f));
        result[index] = float4(rgb, std::min(1.0f, detail * 8));
      }
    }
  });
  const int width = std::max(2, settings.size);
  const int n = (size + width - 1) / width;
  Array<Mark> marks(mark_count(settings, size));
  threading::parallel_for(marks.index_range(), 256, [&](IndexRange range) {
    for (const int64_t k : range) {
      RandomNumberGenerator rng(BLI_hash_int_2d(settings.seed, k));
      const int x = std::min(size - 1, int((k % n + .18f + .64f * rng.get_float()) * width));
      const int y = std::min(size - 1, int((k / n + .18f + .64f * rng.get_float()) * width));
      Mark &mark = marks[k];
      const int pixel = y * size + x;
      if (input[pixel].w <= 0) {
        mark.tint = 0;
        continue;
      }
      const float radius = std::sqrt(-2 * std::log(std::max(1e-8f, rng.get_float())));
      const float jitter = .13f * radius * std::cos(float(2 * M_PI) * rng.get_float());
      const float angle = orientation([&](int i) { return input[i]; }, size, size, x, y, settings.direction) + jitter;
      mark.center = float2(x, y);
      mark.axis = float2(std::cos(angle), std::sin(angle));
      mark.tint = .94f + .12f * rng.get_float();
      mark.pigment = result[pixel].xyz() * mark.tint;
    }
  });
  threading::parallel_for(IndexRange(size), 4, [&](IndexRange rows) {
    for (const int64_t y : rows) {
      for (int x = 0; x < size; x++) {
        const int64_t index = y * size + x;
        const float4 center = input[index];
        float3 rgb = result[index].xyz();
        if (!marks.is_empty() && center.w > 0) {
          rgb += settings.strokes * (stamp(marks, n, n, width, x, y, rgb) - rgb);
        }
        rgb += settings.protect * result[index].w * (center.xyz() - rgb);
        if (settings.palette) {
          const float level = 2 * std::sqrt(std::clamp(luminance(rgb), 0.0f, 1.0f));
          const float3 mapped = settings.shadow +
                                std::min(level, 1.0f) * (settings.middle - settings.shadow) +
                                std::max(0.0f, level - 1) * (settings.light - settings.middle);
          rgb += settings.palette * (mapped - rgb);
        }
        /* Maps stay at the original resolution even during reduced previews. */
        const int64_t offset = (y * settings.source_size + x) * settings.stride * 4;
        if (settings.curvature) {
          const float *bend = settings.curvature + offset;
          const float signed_bend = (2 * bend[0] - 1) * bend[3] * 3;
          const float dark = std::clamp(-signed_bend, 0.0f, 1.0f) * settings.cavity;
          const float bright = std::clamp(signed_bend, 0.0f, 1.0f) * settings.edge;
          rgb = rgb * (1 - dark) + math::max(float3(1) - rgb, float3(0)) * bright;
        }
        if (settings.illumination) {
          const float *light = settings.illumination + offset;
          const float shadow = (1 - light[0]) * light[3] * settings.lighting;
          rgb *= float3(1) - shadow * (float3(1) - settings.tint);
        }
        if (settings.weave || settings.grain) {
          const float fibers = float(std::sin(x * 1.35 + .24 * std::sin(y * .18)) * std::cos(y * 1.46));
          const float grain = BLI_hash_int_2d_to_float(settings.seed, index) - .5f;
          rgb *= 1 + .26f * settings.grain * grain + .105f * settings.weave * fibers;
        }
        result[index] = float4(rgb, center.w);
      }
    }
  });
}

}  // namespace blender::bke::material_paint::style
