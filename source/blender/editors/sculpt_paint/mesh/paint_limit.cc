/* SPDX-License-Identifier: GPL-2.0-or-later */

/** \file
 * \ingroup edsculpt
 */

#include <algorithm>

#include "BLI_listbase.hh"
#include "BLI_math_vector.hh"

#include "DNA_image_types.h"
#include "DNA_material_types.h"

#include "BKE_image.hh"

#include "IMB_imbuf_types.hh"

#include "paint_limit.hh"

namespace blender {

BrushLimit::BrushLimit(const Material *material)
{
  if (!material || !material->native_paint.version || !material->native_paint.limit_image) {
    return;
  }
  const MaterialPaintData &stack = material->native_paint;
  image_ = stack.limit_image;
  range_ = float2(stack.limit_range);
  channel_ = std::clamp(stack.limit_channel, 0, 4);
  invert_ = stack.flags & MATERIAL_PAINT_LIMIT_INVERT;
  for (const ImageTile &tile : image_->tiles) {
    ImageUser user;
    BKE_imageuser_default(&user);
    user.tile = tile.tile_number;
    if (ImBuf *ibuf = BKE_image_acquire_ibuf(image_, &user, nullptr)) {
      if (ibuf->channels == 4 && (ibuf->float_data() || ibuf->byte_data())) {
        tiles_.add(tile.tile_number, ibuf);
      }
      else {
        BKE_image_release_ibuf(image_, ibuf, nullptr);
      }
    }
  }
}

BrushLimit::~BrushLimit()
{
  for (ImBuf *ibuf : tiles_.values()) {
    BKE_image_release_ibuf(image_, ibuf, nullptr);
  }
}

float BrushLimit::operator()(const float2 &uv) const
{
  if (!image_) {
    return 1.0f;
  }
  const int2 tile = int2(math::floor(uv));
  const ImBuf *ibuf = tiles_.lookup_default(
      image_->source == IMA_SRC_TILED ? 1001 + tile.x + 10 * tile.y : 1001, nullptr);
  if (!ibuf && image_->source != IMA_SRC_TILED && !tiles_.is_empty()) {
    ibuf = *tiles_.values().begin();
  }
  if (!ibuf) {
    /* The map does not know this part of the surface. */
    return 0.0f;
  }
  const float2 texel = (uv - float2(tile)) * float2(ibuf->x, ibuf->y) - 0.5f;
  const int2 base = int2(math::floor(texel));
  const float2 blend = texel - float2(base);
  float sum = 0.0f, total = 0.0f;
  for (const int i : IndexRange(4)) {
    const int2 offset(i & 1, i >> 1);
    const int x = std::clamp(base.x + offset.x, 0, ibuf->x - 1);
    const int y = std::clamp(base.y + offset.y, 0, ibuf->y - 1);
    const int64_t index = (int64_t(y) * ibuf->x + x) * 4;
    const float weight = (offset.x ? blend.x : 1.0f - blend.x) *
                         (offset.y ? blend.y : 1.0f - blend.y);
    float4 color;
    if (ibuf->float_data()) {
      /* Premultiplied. */
      color = float4(ibuf->float_data() + index);
    }
    else {
      const uchar *bytes = ibuf->byte_data() + index;
      color = float4(bytes[0], bytes[1], bytes[2], bytes[3]) / 255.0f;
      color = float4(color.xyz() * color.w, color.w);
    }
    /* Texels outside the UV islands are transparent and have no value. */
    sum += weight * (channel_ == 4 ? (color.x + color.y + color.z) / 3.0f : color[channel_]);
    total += weight * color.w;
  }
  if (total < 1e-5f) {
    return 0.0f;
  }
  const float value = sum / total;
  const float width = range_.y - range_.x;
  const float result = std::abs(width) < 1e-5f ? float(value >= range_.x) :
                                                 std::clamp((value - range_.x) / width, 0.0f, 1.0f);
  return invert_ ? 1.0f - result : result;
}

}  // namespace blender
