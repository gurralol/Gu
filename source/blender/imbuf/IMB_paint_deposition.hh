/* SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include <algorithm>

#include "BLI_noise.hh"

namespace blender::imbuf {

/** Per-dab values in [0, 1]. Both image painters store stroke coverage in 16-bit undo tiles.
 * Work in those units so a pressure drop never takes away paint already deposited. */
struct PaintDeposition {
  float flow;
  float opacity;
  bool build_up;
  bool enabled;
  float grain_strength;
  float grain_frequency;
  int grain_mapping;
  /** Turns soft grain into separate specks with clear gaps. */
  float grain_contrast;
  /** Collects paint where the coverage of a stroke falls off. */
  float wet_edges;

  float grain(const float3 &point) const
  {
    const float3 cell = point * grain_frequency + float3(0.37f, 0.53f, 0.19f);
    float value = noise::perlin_signed(cell);
    if (grain_contrast > 0.0f) {
      /* One size of speck looks like a printed pattern. Add clumps and fine dust. */
      const float mixed = 0.65f * value + 0.45f * noise::perlin_signed(cell * 0.23f) +
                          0.35f * noise::perlin_signed(cell * 2.3f);
      value += (mixed - value) * std::min(grain_contrast * 4.0f, 1.0f);
    }
    const float sharp = value / std::max(1.0f - grain_contrast, 0.02f);
    return 1.0f - grain_strength * std::clamp(0.5f + sharp, 0.0f, 1.0f);
  }

  float coverage(const unsigned short previous, const float mask) const
  {
    const float limit = opacity * 65535.0f;
    const float amount = std::clamp(mask * flow, 0.0f, 1.0f);
    const float next = build_up ? previous + (limit - previous) * amount : limit * amount;
    return std::max(float(previous), next);
  }

  /** Opacity for an accumulated coverage, both from zero to one. The canvas is always blended from
   * its state before the stroke, so a pixel may get lighter as the stroke moves over it. */
  float pigment(const float coverage) const
  {
    if (wet_edges <= 0.0f || opacity <= 0.0f) {
      return coverage;
    }
    const float amount = std::clamp(coverage / opacity, 0.0f, 1.0f);
    const float rise = std::clamp(amount / 0.35f, 0.0f, 1.0f);
    const float fall = std::clamp((amount - 0.35f) / 0.5f, 0.0f, 1.0f);
    const float wet = rise * rise * (3.0f - 2.0f * rise) *
                      (1.0f - 0.7f * fall * fall * (3.0f - 2.0f * fall));
    return opacity * (amount + (wet - amount) * wet_edges);
  }
};

}  // namespace blender::imbuf
