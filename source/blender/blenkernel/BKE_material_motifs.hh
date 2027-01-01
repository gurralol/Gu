/* SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include <algorithm>
#include <cmath>

#include "BLI_math_vector.hh"

namespace blender::bke::material_designer {

/* Profile order matches the persistent Material Designer enum. */
enum class ReliefProfile {
  Disc,
  Ring,
  Hexagon,
  Diamond,
  Slot,
  Panel,
  Cross,
  Star,
  Sprocket,
  Stud,
  Rib,
  Thread,
  Chevron,
  Herringbone,
  Lattice,
  Braid,
  Links,
  Truss,
  Circuit,
  Sine,
  Fan,
  Concentric,
  Sunburst,
  Spiral,
  Scallop,
  Scale,
  Arch,
  Leaf,
  Fern,
  Needle,
  Feather,
  Fur,
  Flame,
  Petals,
  Flower,
  Frond,
  Waves,
  Cloud,
  Paisley,
  Knot,
  Fret,
  Loop,
  Twill,
  Weave,
  Cable,
  Tartan,
  Lace,
  Stitch,
  Zipper,
  Button,
  Tooth,
  Paw,
  Tendril,
  Pebble,
  Burst,
  Drop,
  Blades,
  Chip,
};

/* Periodic analytic relief evaluated at a single pixel center. */
inline float relief_profile(const ReliefProfile profile, const float u, const float v, const float w)
{
  const auto fract = [](float t) { return t - std::floor(t); };
  const float x = fract(u) - .5f, y = fract(v) - .5f;
  const float a = std::abs(x), b = std::abs(y);
  const float r = std::hypot(x, y), angle = std::atan2(y, x);
  constexpr float tau = 2 * float(M_PI);
  const auto inside = [](float d, float edge) { return std::clamp(.5f - d / edge, 0.0f, 1.0f); };
  const auto band = [](float t, float radius) { return std::clamp(1 - std::abs(t) / radius, 0.0f, 1.0f); };
  const auto stripe = [&](float t) { return band(t, w); };
  const auto wave = [&](float phase) { return .5f + .5f * std::cos(tau * phase); };
  const auto petal = [&](int n) { return .27f + .119f * std::cos(n * angle); };
  const auto lozenge = [&](float dx, float dy, float length) {
    return stripe(std::hypot(std::max(0.0f, std::abs(dx) - length), dy));
  };
  const auto square = [](float t) { return t * t; };
  switch (profile) {
    case ReliefProfile::Disc: {
      return inside(r - 0.1f - w, w * 0.5f);
    }
    case ReliefProfile::Ring: {
      return stripe(r - 0.31f);
    }
    case ReliefProfile::Hexagon: {
      return inside(std::max(a, a * 0.5f + b * 0.8660254f) - 0.25f - w * 0.55f, w * 0.42f);
    }
    case ReliefProfile::Diamond: {
      return inside(1.63f * a + b - 0.32f - w * 0.6f, w);
    }
    case ReliefProfile::Slot: {
      return lozenge(x, y, 0.28f);
    }
    case ReliefProfile::Panel: {
      return inside(std::max(a, b) - 0.44f + w * 0.45f, w * 0.65f);
    }
    case ReliefProfile::Cross: {
      return inside(std::max(std::min(a, b) - w, std::max(a, b) - 0.38f), w * 0.45f);
    }
    case ReliefProfile::Star: {
      return inside(r - 0.26f - 0.12f * std::cos(5.0f * angle), w);
    }
    case ReliefProfile::Sprocket: {
      return inside(r - 0.38f - 0.047f * std::tanh(5.0f * std::cos(12.0f * angle)), w * 0.3f) * inside(0.18f - r, w * 0.4f);
    }
    case ReliefProfile::Stud: {
      return std::sqrt(std::max(0.0f, 1.0f - square(r / (0.16f + w))));
    }
    case ReliefProfile::Rib: {
      return stripe(y);
    }
    case ReliefProfile::Thread: {
      return std::pow(fract(v - u), 0.5f + 6.0f * w);
    }
    case ReliefProfile::Chevron: {
      return stripe(fract(y + a + 0.25f) - 0.5f);
    }
    case ReliefProfile::Herringbone: {
      return std::max(stripe(fract(2.0f * y + 2.0f * a + 0.5f) - 0.5f), stripe(a - 0.49f) * 0.6f);
    }
    case ReliefProfile::Lattice: {
      return stripe(a - b);
    }
    case ReliefProfile::Braid: {
      return std::max(stripe(y - 0.24f * std::sin(tau * x)) * (0.8f + 0.2f * std::cos(tau * x)), stripe(y + 0.24f * std::sin(tau * x)) * (0.8f - 0.2f * std::cos(tau * x)));
    }
    case ReliefProfile::Links: {
      return std::max(stripe(std::hypot(std::max(0.0f, a - 0.18f), b) - 0.18f), 0.72f * stripe(std::hypot(std::max(0.0f, 0.32f - a), b) - 0.095f));
    }
    case ReliefProfile::Truss: {
      return std::max(stripe(b - 0.35f), stripe(0.7f - 1.4f * a - b - 0.35f));
    }
    case ReliefProfile::Circuit: {
      const float line = std::max(0.0f, y - 0.12f) - std::max(0.0f, y - 0.34f);
      return std::max(stripe(a - 0.14f - line), stripe(std::hypot(a - 0.14f, y + 0.22f) - 0.1f));
    }
    case ReliefProfile::Sine: {
      return std::pow(wave(y + 0.32f * std::sin(tau * x)), 0.4f + 10.0f * w);
    }
    case ReliefProfile::Fan: {
      return std::max(0.0f, std::cos(13.0f * angle)) * inside(r - 0.44f, w) * inside(0.06f - r, w);
    }
    case ReliefProfile::Concentric: {
      return std::pow(wave(r * 5.0f), 0.5f + 6.0f * w);
    }
    case ReliefProfile::Sunburst: {
      return inside(std::cos(16.0f * angle) - 0.04f, w * 3.0f);
    }
    case ReliefProfile::Spiral: {
      return inside(r - 0.43f, w) * wave(r * 5.0f - angle / tau);
    }
    case ReliefProfile::Scallop: {
      return stripe(y + 0.18f - 1.35f * x * x);
    }
    case ReliefProfile::Scale: {
      return inside(r + 0.35f * y - 0.29f, w) * std::clamp(0.65f - y * 1.6f, 0.0f, 1.0f);
    }
    case ReliefProfile::Arch: {
      return stripe(std::hypot(x, std::max(y, 0.0f)) - 0.32f);
    }
    case ReliefProfile::Leaf: {
      return inside(a - 0.24f + 0.26f * square(y * 2.35f), w * 0.6f) * (0.62f + 0.38f * stripe(x));
    }
    case ReliefProfile::Fern: {
      return std::max(stripe(x), stripe(fract(6.0f * y - 3.0f * a + 0.5f) - 0.5f) * inside(a - 0.39f + 0.6f * b, w));
    }
    case ReliefProfile::Needle: {
      return lozenge(0.8f * x + 0.6f * y, 0.6f * x - 0.8f * y, 0.35f);
    }
    case ReliefProfile::Feather: {
      return inside(std::hypot(1.8f * x, y) - 0.4f, w) * std::max(stripe(x), 0.33f + 0.58f * wave(y * 8.0f - a * 5.0f));
    }
    case ReliefProfile::Fur: {
      return stripe(std::abs(x - 0.16f * std::sin(4.0f * y))) * inside(a + b * 0.44f - 0.28f, w) * (y + 0.5f);
    }
    case ReliefProfile::Flame: {
      return inside(std::abs(x - 0.12f * std::sin(9.0f * y)) + 0.64f * square(y + 0.17f) + 0.13f * y - 0.19f, w);
    }
    case ReliefProfile::Petals: {
      return stripe(r - petal(6.0f));
    }
    case ReliefProfile::Flower: {
      return std::max(inside(r - petal(8.0f), w) * 0.69f, stripe(r - 0.105f));
    }
    case ReliefProfile::Frond: {
      return stripe(y + 0.3f * std::cos(x * 8.0f)) * inside(a - 0.4f, w);
    }
    case ReliefProfile::Waves: {
      return std::max(stripe(y + 0.23f * std::cos(tau * x)), stripe(y + 0.21f * std::cos(tau * x) - 0.15f) * 0.64f);
    }
    case ReliefProfile::Cloud: {
      return inside(y + 0.06f - 0.31f * std::cos(x * 4.0f) - 0.06f * std::cos(x * 21.0f), w) * inside(b - 0.33f, w);
    }
    case ReliefProfile::Paisley: {
      return stripe(std::hypot(x - 0.147f * std::sin(y * 5.0f), y + 0.078f) + 0.41f * y - 0.251f);
    }
    case ReliefProfile::Knot: {
      return stripe(std::abs(y) - 0.27f * std::abs(std::sin(tau * x)));
    }
    case ReliefProfile::Fret: {
      return stripe(std::max(a, b) - 0.24f) * inside(std::min(x, y) - 0.14f, w);
    }
    case ReliefProfile::Loop: {
      return stripe(std::hypot(x + 0.045f * std::sin(y * 8.0f), y * 0.58f) - 0.23f);
    }
    case ReliefProfile::Twill: {
      return std::pow((int(std::floor(u) + std::floor(v)) % 3 == 0 ? wave(x) : wave(y)), 0.3f + 6.0f * w);
    }
    case ReliefProfile::Weave: {
      return std::pow((int(std::floor(u) + std::floor(v)) % 2 == 0 ? wave(y) : wave(x)), 0.5f + 5.0f * w);
    }
    case ReliefProfile::Cable: {
      return std::max(stripe(x - 0.21f * std::cos(tau * y)) * (0.73f + 0.27f * std::sin(tau * y)), stripe(x + 0.21f * std::cos(tau * y)) * (0.73f - 0.27f * std::sin(tau * y)));
    }
    case ReliefProfile::Tartan: {
      return 0.48f * (stripe(x) + stripe(y)) + 0.25f * (band(a - 0.3f, w * 0.4f) + band(b - 0.3f, w * 0.4f));
    }
    case ReliefProfile::Lace: {
      return std::max(stripe(r - 0.47f), stripe(std::hypot(0.5f - a, 0.5f - b) - 0.21f));
    }
    case ReliefProfile::Stitch: {
      return lozenge(x, y - 0.15f * x, 0.29f) * (1.0f - 0.63f * a);
    }
    case ReliefProfile::Zipper: {
      return std::max(lozenge(x - 0.14f, y, 0.17f), lozenge(x + 0.14f, b - 0.5f, 0.17f));
    }
    case ReliefProfile::Button: {
      return std::max(stripe(r - 0.36f), inside(r - 0.34f, w) * 0.59f * inside(0.069f - std::hypot(a - 0.102f, b - 0.102f), w * 0.3f));
    }
    case ReliefProfile::Tooth: {
      return inside(std::max(a + 0.29f * y - 0.155f, b - 0.36f), w);
    }
    case ReliefProfile::Paw: {
      const float pads = std::min(std::hypot(a - 0.126f, y - 0.27f), std::hypot(a - 0.344f, y - 0.13f));
      return inside(std::min(std::hypot(x, y + 0.16f) - 0.211f, pads - 0.096f), w);
    }
    case ReliefProfile::Tendril: {
      return std::max(stripe(x + 0.24f * std::cos(y * 6.283f)), stripe(a - 0.09f - 0.19f * std::cos(y * 12.0f)) * 0.67f);
    }
    case ReliefProfile::Pebble: {
      return inside(r + 0.028f * std::sin(3.0f * angle) + 0.024f * std::cos(5.0f * angle) - 0.37f, w) * std::clamp(1.2f - 1.6f * r, 0.0f, 1.0f);
    }
    case ReliefProfile::Burst: {
      return inside(r - 0.195f - 0.111f * std::cos(angle * 8.0f) - 0.052f * std::sin(angle * 13.0f), w * 0.47f);
    }
    case ReliefProfile::Drop: {
      return inside(std::hypot(x, y + 0.1f) + 0.47f * y - 0.21f, w);
    }
    case ReliefProfile::Blades: {
      return stripe(std::abs(x) - (0.15f + 0.3f * y)) * (0.5f - y);
    }
    case ReliefProfile::Chip: {
      return inside(std::max(a, b) - 0.28f + 0.079f * std::sin(angle * 6.0f) + 0.041f * std::sin(angle * 11.0f), w);
    }
  }
  return NAN;
}

/* Small differences in grid displacement are amplified by angular profiles
 * near the center. Reduce to a quadrant and use explicit fused Horner steps
 * to keep float32 warp evaluation independent of compiler contraction. */
inline float grid_wave(float a, bool cosine)
{
  if (std::abs(a) > 70000 || !std::isfinite(a)) {
    return cosine ? std::cos(a) : std::sin(a);
  }
  const float n = std::nearbyint(a * float(2 / M_PI));
  float x = std::fma(n, -0x1.921fb0p+0f, a);
  x = std::fma(n, -0x1.5110b4p-22f, x);
  x = std::fma(n, -0x1.846988p-48f, x);
  const int quadrant = int(n) + int(cosine);
  const float t = x * x;
  float r;
  if (quadrant & 1) {
    r = std::fma(t, 0x1.98e616p-16f, -0x1.6c06dcp-10f);
    r = std::fma(t, r, 0x1.55553cp-5f);
    r = std::fma(t, r, -.5f);
    r = std::fma(t, r, 1.0f);
  }
  else {
    r = std::fma(t, 0x1.7d3bbcp-19f, -0x1.a06bbap-13f);
    r = std::fma(t, r, 0x1.11119ap-7f);
    r = std::fma(t, r, -0x1.555556p-3f);
    r = std::fma(t * r, x, x);
  }
  return quadrant & 2 ? -r : r;
}

inline float motif(const float2 uv, const float warp, const float4 grid, const float4 adjustment)
{
  const float u = adjustment.w == 1 ? uv.y : uv.x;
  const float v = adjustment.w == 1 ? uv.x :
                  adjustment.w == 2 ? uv.y - uv.x :
                  adjustment.w == 3 ? uv.y + uv.x : uv.y;
  constexpr float tau = 2 * float(M_PI);
  float x = u * grid.x + warp, y = v * grid.y + warp * .74f;
  x += adjustment.x * grid_wave(tau * y, false);
  y += adjustment.y * grid_wave(tau * x, true);
  const auto mod = [](float t, float size) {
    const float r = std::fmod(t, size);
    return r < 0 ? r + size : r;
  };
  const float frequency = float(2 * M_PI * std::floor(grid.y / 2) / grid.y);
  x += (.5f - .5f * grid_wave(mod(std::floor(y), grid.y) * frequency, true)) * adjustment.z;
  if (!std::isfinite(x) || !std::isfinite(y)) {
    return NAN;
  }
  return relief_profile(ReliefProfile(int(grid.w)), mod(x, grid.x), mod(y, grid.y), grid.z);
}

}  // namespace blender::bke::material_designer
