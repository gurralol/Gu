/* SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include <algorithm>
#include <cmath>

#include "BLI_math_vector.hh"
#include "BLI_span.hh"

namespace blender::bke::material_paint::style {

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

template<bool Separable = false, typename Read>
inline float orientation(Read input, int width, int height, int x, int y, float fallback)
{
  if (width == 1 || height == 1) {
    return fallback;
  }
  const auto light = [&](int px, int py) {
    const float4 value = input(py * width + px);
    return luminance(value.xyz()) * value.w;
  };
  /* Designer saved a two-pass tensor blur with float rounding between axes.
   * Keep the original accumulation order for existing stack style layers. */
  double3 total(0);
  float3 sum(0);
  for (int outer = -2; outer <= 2; outer++) {
    double3 column(0);
    for (int inner = -2; inner <= 2; inner++) {
      const int px = std::clamp(x + (Separable ? outer : inner), 0, width - 1);
      const int py = std::clamp(y + (Separable ? inner : outer), 0, height - 1);
      const int bottom = std::max(py - 1, 0), top = std::min(py + 1, height - 1);
      const int left = std::max(px - 1, 0), right = std::min(px + 1, width - 1);
      const float dx = (light(right, py) - light(left, py)) / (right - left);
      const float dy = (light(px, top) - light(px, bottom)) / (top - bottom);
      const float3 product(dx * dx, dy * dy, dx * dy);
      if constexpr (Separable) {
        column += double3(product);
      }
      else {
        sum += product;
      }
    }
    if constexpr (Separable) {
      total += double3(float3(column / 5.0));
    }
  }
  if constexpr (Separable) {
    sum = float3(total / 5.0);
  }
  const float xx = sum.x, yy = sum.y, xy = sum.z;
  return std::hypot(xx - yy, 2 * xy) > (Separable ? 1e-6f : 25e-6f) ?
             .5f * std::atan2(2 * xy, xx - yy) + float(M_PI_2) : fallback;
}

inline float3 stamp(const Span<Mark> marks, int n, int rows, int width, int x, int y, float3 rgb)
{
  float best = 0;
  float3 color = rgb;
  for (int j = std::max(0, y / width - 1); j <= std::min(rows - 1, y / width + 1); j++) {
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

}  // namespace blender::bke::material_paint::style
