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
 * Only coverage is saved, never a link to the current brush. */
class RecordedPaintTip {
  const MTex &mask_;
  const float c_, s_;
  std::unique_ptr<ImagePool, decltype(&BKE_image_pool_free)> pool_{nullptr, BKE_image_pool_free};

 public:
  explicit RecordedPaintTip(const Brush &brush)
      : mask_(brush.mask_mtex), c_(std::cos(mask_.rot)), s_(std::sin(mask_.rot))
  {
    if (mask_.tex && !brush.mask_pressure && mask_.brush_map_mode == MTEX_MAP_MODE_VIEW &&
        !mask_.brush_angle_mode && std::isfinite(mask_.rot))
    {
      Tex &tex = *mask_.tex;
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

  float sample(const float2 delta) const
  {
    const float3 co(c_ * delta.x + s_ * delta.y, c_ * delta.y - s_ * delta.x, 0);
    float4 rgba;
    float intensity = 0;
    RE_texture_evaluate(&mask_, co, 0, pool_.get(), false, false, &intensity, rgba);
    return intensity;
  }
};

}  // namespace blender
