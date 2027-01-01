/* SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include <algorithm>
#include <array>
#include <cfloat>
#include <cmath>

#include "BLI_math_vector.hh"

namespace blender::bke::material_fields {

/** Shortest rotation from +Z to the base direction, with a half turn about X at the pole. */
inline float3 reorient(const float3 base, const float3 detail)
{
  const float3 t = base + float3(0, 0, 1);
  const float3 u(-detail.x, -detail.y, detail.z);
  return t.z < 1e-7f ? float3(detail.x, -detail.y, -detail.z) :
                       t * (math::dot(t, u) / t.z) - u;
}

inline float3 blend(const int mode, const float3 base, const float3 value)
{
  switch (mode) {
    case 1:
      return base * value;
    case 2:
      return 1.0f - (1.0f - base) * (1.0f - value);
    case 3: {
      float3 result;
      for (int i = 0; i < 3; i++) {
        result[i] = base[i] < 0.5f ? 2 * base[i] * value[i] :
                                      1 - 2 * (1 - base[i]) * (1 - value[i]);
      }
      return result;
    }
    case 4:
      return base + value;
    case 5:
      return base - value;
    case 6:
      return math::min(base, value);
    case 7:
      return math::max(base, value);
    case 8:
      return math::abs(base - value);
    default:
      return value;
  }
}

enum class Periodic { Stripes, Dots, Checker, Weave };

inline float periodic(const Periodic kind, const float2 uv, const float frequency)
{
  const float x = std::sin(uv.x * frequency);
  const float y = std::sin(uv.y * frequency);
  switch (kind) {
    case Periodic::Dots: return x + y > 1;
    case Periodic::Checker: return x * y > 0;
    case Periodic::Weave: return .5f + .5f * x * y;
    case Periodic::Stripes: return .5f + .5f * x;
  }
  return 0;
}

/* Preserve the unsigned lattice and 24-bit variation of existing Designer graphs. */
inline float variation(const uint32_t x, const uint32_t y, const uint32_t seed, const uint32_t stream)
{
  uint32_t bits = x * 73856093u ^ y * 19349663u ^ (seed * 2654435761u + stream * 2246822519u);
  bits ^= bits >> 16;
  bits *= 0x7feb352du;
  bits ^= bits >> 15;
  bits *= 0x846ca68bu;
  bits ^= bits >> 16;
  return float(bits >> 8) / 16777216;
}

inline int wrap(const int i, const int n)
{
  const int m = i % n;
  return m < 0 ? m + n : m;
}

/* Adjacent samples commonly share a cell at several octaves. Bound storage
 * per worker, and verify the full key on collisions between seeds or scales. */
class GradientCache {
  struct Entry {
    int sx = 0, sy;
    int2 cell;
    uint32_t seed;
    float2 directions[4];
  };
  std::array<Entry, 32> entries_;

 public:
  float sample(const float2 uv, const int sx, const int sy, const uint32_t seed)
  {
    static const auto directions = []() {
      std::array<float2, 256> table;
      for (int i = 0; i < 256; i++) {
        const double angle = i * (M_PI / 128);
        table[i] = float2(std::cos(angle), std::sin(angle));
      }
      return table;
    }();
    const float2 pos = uv * float2(sx, sy);
    const int2 cell(math::floor(pos));
    const float2 t = pos - float2(cell);
    Entry &entry = entries_[seed % entries_.size()];
    if (entry.sx != sx || entry.sy != sy || entry.seed != seed || entry.cell != cell) {
      entry.sx = sx;
      entry.sy = sy;
      entry.seed = seed;
      entry.cell = cell;
      for (int j = 0; j < 2; j++) {
        for (int i = 0; i < 2; i++) {
          const float r = variation(wrap(cell.x + i, sx), wrap(cell.y + j, sy), seed, 7);
          entry.directions[2 * j + i] = directions[int(r * 256)];
        }
      }
    }
    const auto slope = [&](const int i, const int j) {
      return math::dot(entry.directions[2 * j + i], t - float2(i, j));
    };
    const float2 f = t * t * t * (t * (6 * t - 15) + 10);
    const float a = slope(0, 0) * (1 - f.x) + slope(1, 0) * f.x;
    const float b = slope(0, 1) * (1 - f.x) + slope(1, 1) * f.x;
    return a + (b - a) * f.y;
  }
};

inline float4 cells(const float2 uv, const int n, const uint32_t seed, const float jitter)
{
  const float2 pos = uv * float(n);
  const int2 cell(math::floor(pos));
  const float2 t = pos - float2(cell);
  float best = FLT_MAX, other = FLT_MAX;
  int label = 0;
  for (int j = -2; j <= 2; j++) {
    for (int i = -2; i <= 2; i++) {
      const int x = wrap(cell.x + i, n), y = wrap(cell.y + j, n);
      const float2 random(variation(x, y, seed, 1), variation(x, y, seed, 2));
      const float d = math::length_squared(t - float2(.5f + i, .5f + j) - jitter * (random - .5f));
      if (d < best) {
        label = y * n + x + 1;
      }
      other = std::min(other, std::max(best, d));
      best = std::min(best, d);
    }
  }
  const float distance = std::sqrt(best);
  return float4(std::min(distance, 1.0f), .5f * (std::sqrt(other) - distance), label, 0);
}

}  // namespace blender::bke::material_fields
