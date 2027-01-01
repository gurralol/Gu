/* SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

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

inline float luminance(const float3 c)
{
  return .2126f * c.x + .7152f * c.y + .0722f * c.z;
}

struct Mark {
  float2 center;
  float2 axis;
  float tint;
  float3 pigment;
};

inline int mark_count(const Settings &settings, const int size)
{
  if (!settings.strokes) {
    return 0;
  }
  const int n = (size + settings.size - 1) / settings.size;
  return n * n;
}

inline float orientation(const Span<float4> input, int size, int x, int y, float fallback)
{
  if (size == 1) {
    return fallback;
  }
  const auto light = [&](int px, int py) {
    const float4 value = input[py * size + px];
    return luminance(value.xyz()) * value.w;
  };
  float xx = 0, yy = 0, xy = 0;
  for (int j = -2; j <= 2; j++) {
    const int py = std::clamp(y + j, 0, size - 1);
    const int bottom = std::max(py - 1, 0), top = std::min(py + 1, size - 1);
    for (int i = -2; i <= 2; i++) {
      const int px = std::clamp(x + i, 0, size - 1);
      const int left = std::max(px - 1, 0), right = std::min(px + 1, size - 1);
      const float dx = (light(right, py) - light(left, py)) / (right - left);
      const float dy = (light(px, top) - light(px, bottom)) / (top - bottom);
      xx += dx * dx;
      yy += dy * dy;
      xy += dx * dy;
    }
  }
  return std::hypot(xx - yy, 2 * xy) > 25e-6f ?
             .5f * std::atan2(2 * xy, xx - yy) + float(M_PI_2) : fallback;
}

inline float3 stamp(const Span<Mark> marks, int n, int width, int x, int y, float3 rgb)
{
  float best = 0;
  float3 color = rgb;
  for (int j = std::max(0, y / width - 1); j <= std::min(n - 1, y / width + 1); j++) {
    for (int i = std::max(0, x / width - 1); i <= std::min(n - 1, x / width + 1); i++) {
      const Mark &mark = marks[j * n + i];
      if (!mark.tint) {
        continue;
      }
      const float2 offset = (float2(x, y) - mark.center) / float(width);
      const float a = math::dot(offset, mark.axis);
      const float b = offset.y * mark.axis.x - offset.x * mark.axis.y;
      const float strength = 1 - .55f * a * a - 3.5f * b * b +
                             .09f * std::cos(44 * b + mark.tint * 30);
      if (strength > best) {
        best = strength;
        color = mark.pigment;
      }
    }
  }
  return rgb + std::min(best * 4, 1.0f) * (color - rgb);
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
      const float angle = orientation(input, size, x, y, settings.direction) + jitter;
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
          rgb += settings.strokes * (stamp(marks, n, width, x, y, rgb) - rgb);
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
