/* SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include <memory>

#include "BKE_image.hh"
#include "BLI_math_vector.hh"
#include "DNA_brush_types.h"
#include "DNA_image_types.h"
#include "DNA_texture_types.h"
#include "RE_texture.h"

namespace blender {

/** Sample relative to each resolved dab without changing the live paint cursor.
 * Recorded strokes retain resolved coverage and optional per-texel colors. */
class RecordedPaintTip {
  const MTex &slot_;
  const float c_, s_;
  std::unique_ptr<ImagePool, decltype(&BKE_image_pool_free)> pool_{nullptr, BKE_image_pool_free};

 public:
  explicit RecordedPaintTip(const Brush &brush, const bool color = false)
      : slot_(color ? brush.mtex : brush.mask_mtex), c_(std::cos(slot_.rot)), s_(std::sin(slot_.rot))
  {
    if (slot_.tex && (color || !brush.mask_pressure) && slot_.brush_map_mode == MTEX_MAP_MODE_VIEW &&
        !slot_.brush_angle_mode && std::isfinite(slot_.rot))
    {
      Tex &tex = *slot_.tex;
      if (tex.type == TEX_IMAGE && !tex.use_nodes && tex.ima &&
          ELEM(tex.ima->source, IMA_SRC_FILE, IMA_SRC_GENERATED) &&
          BKE_image_has_ibuf(tex.ima, &tex.iuser))
      {
        pool_.reset(BKE_image_pool_new());
      }
    }
  }

  bool valid() const
  {
    return bool(pool_);
  }

  bool color(const float2 delta, float4 &rgba) const
  {
    const float3 co(c_ * delta.x + s_ * delta.y, c_ * delta.y - s_ * delta.x, 0);
    float intensity = 0;
    if (!RE_texture_evaluate(&slot_, co, 0, pool_.get(), false, false, &intensity, rgba)) {
      return false;
    }
    for (int i = 0; i < 4; i++) {
      if (!std::isfinite(rgba[i])) {
        return false;
      }
    }
    rgba = math::clamp(rgba, float4(0), float4(1));
    return true;
  }

  float sample(const float2 delta) const
  {
    const float3 co(c_ * delta.x + s_ * delta.y, c_ * delta.y - s_ * delta.x, 0);
    float4 rgba;
    float intensity = 0;
    RE_texture_evaluate(&slot_, co, 0, pool_.get(), false, false, &intensity, rgba);
    return intensity;
  }
};

/* Composite resolved tips within a gesture before applying editable stroke
 * strength. The stored RGB is straight so replay never samples the brush. */
struct RecordedInk {
  float3 rgb = float3(0);
  float alpha = 0;

  void add(const float3 color, const float weight)
  {
    const float retained = alpha * (1 - weight);
    alpha = retained + weight;
    if (alpha > 0) {
      rgb = (rgb * retained + color * weight) / alpha;
    }
  }
};

}  // namespace blender
