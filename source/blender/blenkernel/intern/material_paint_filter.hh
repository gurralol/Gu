/* SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include <algorithm>
#include <cmath>

#include "BLI_array.hh"
#include "BLI_math_vector.hh"
#include "BLI_string_ref.hh"
#include "BLI_task.hh"

#include "DNA_material_types.h"

namespace blender::bke::material_paint::filter {

enum class Kind { None, Fill, Levels, Color, Blur, Sharpen };

inline Kind kind(const PaintStackItem &item)
{
  if (item.kind != PAINT_STACK_EFFECT) {
    return Kind::None;
  }
  const StringRef role(item.role);
  if (role.endswith(".FILL")) {
    return Kind::Fill;
  }
  if (role.endswith(".LEVELS")) {
    return Kind::Levels;
  }
  if (role.endswith(".COLOR")) {
    return Kind::Color;
  }
  if (role.endswith(".BLUR")) {
    return Kind::Blur;
  }
  return role.endswith(".SHARPEN") ? Kind::Sharpen : Kind::None;
}

inline bool neighborhood(const Kind filter)
{
  return ELEM(filter, Kind::Blur, Kind::Sharpen);
}

/** Zero means constant edge extension, one means periodic sampling within this tile. */
inline bool wrap(const PaintStackItem &item)
{
  return item.value[2] != 0;
}

/* Sliding sums keep large radii linear in the number of pixels. Filtering in the same
 * order as the reference avoids a discontinuity at the edge of a processing block. */
template<typename Pixel>
static void blur_axis(const Array<Pixel> &input,
                      Array<Pixel> &output,
                      const int size,
                      const int radius,
                      const bool periodic,
                      const bool vertical)
{
  using Sum = std::conditional_t<std::is_same_v<Pixel, float>, double, double3>;
  threading::parallel_for(IndexRange(size), 16, [&](const IndexRange lines) {
    for (const int64_t line : lines) {
      auto read = [&](const int i) {
        const int pos = periodic ? ((i % size) + size) % size : std::clamp(i, 0, size - 1);
        return Sum(input[vertical ? pos * size + line : line * size + pos]);
      };
      Sum sum(0.0);
      for (int i = -radius; i <= radius; i++) {
        sum += read(i);
      }
      for (int i = 0; i < size; i++) {
        output[vertical ? i * size + line : line * size + i] = Pixel(sum / double(radius * 2 + 1));
        sum += read(i + radius + 1) - read(i - radius);
      }
    }
  });
}

inline float levels(const float value, const float *params)
{
  const float span = params[1] - params[0];
  return std::abs(span) < 1e-7f ?
             float(value >= params[0]) :
             std::pow(std::clamp((value - params[0]) / span, 0.0f, 1.0f), 1.0f / params[2]);
}

template<typename Pixel>
static const char *apply(const PaintStackItem &item,
                         Array<Pixel> &pixels,
                         const int size,
                         const bool rgb,
                         const bool height,
                         const int64_t available)
{
  const Kind op = kind(item);
  const float *params = item.value;
  if (!std::isfinite(params[0]) || !std::isfinite(params[1]) || !std::isfinite(params[2]) ||
      (op == Kind::Levels && params[2] <= 0) || (op == Kind::Color && std::abs(params[0]) > 16))
  {
    return "Invalid paint filter settings";
  }
  Array<Pixel> low;
  if (neighborhood(op)) {
    if (params[0] < 1 || params[0] > 512 || params[0] != std::floor(params[0])) {
      return "Invalid filter radius";
    }
    if (available < int64_t(sizeof(Pixel)) * pixels.size() * 2) {
      return "Paint filters exceed the memory budget";
    }
    Array<Pixel> temp(pixels.size());
    low.reinitialize(pixels.size());
    blur_axis(pixels, temp, size, int(params[0]), wrap(item), true);
    blur_axis(temp, low, size, int(params[0]), wrap(item), false);
  }
  const float exposure = op == Kind::Color ? std::exp2(params[0]) : 1;
  threading::parallel_for(pixels.index_range(), 4096, [&](const IndexRange range) {
    for (const int64_t i : range) {
      const Pixel before = pixels[i];
      Pixel result = before;
      switch (op) {
        case Kind::Levels:
          if constexpr (std::is_same_v<Pixel, float>) {
            result = levels(before, params);
          }
          else {
            for (int j = 0; j < 3; j++) {
              result[j] = levels(before[j], params);
            }
          }
          break;
        case Kind::Color:
          result = (before * exposure - 0.5f) * params[1] + 0.5f;
          if constexpr (!std::is_same_v<Pixel, float>) {
            if (rgb) {
              const float gray = math::dot(result, float3(0.2126f, 0.7152f, 0.0722f));
              result = math::max(float3(0), gray + params[2] * (result - gray));
            }
          }
          break;
        case Kind::Blur:
          result = low[i];
          break;
        case Kind::Sharpen:
          result += params[1] * (before - low[i]);
          break;
        case Kind::Fill:
          if constexpr (!std::is_same_v<Pixel, float>) {
            result = Pixel(params);
          }
          break;
        case Kind::None:
          BLI_assert_unreachable();
          break;
      }
      if (!height && (op == Kind::Sharpen || (op == Kind::Color && !rgb))) {
        if constexpr (std::is_same_v<Pixel, float>) {
          result = std::clamp(result, 0.0f, 1.0f);
        }
        else {
          result = math::clamp(result, Pixel(0), Pixel(1));
        }
      }
      pixels[i] = before + item.opacity * (result - before);
    }
  });
  return nullptr;
}

}  // namespace blender::bke::material_paint::filter
