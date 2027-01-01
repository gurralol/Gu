/* SPDX-License-Identifier: GPL-2.0-or-later */

/** \file
 * \ingroup edsculpt
 * Limits brushes of a painted material to a part of its surface, such as edges or crevices.
 */

#pragma once

#include "BLI_map.hh"
#include "BLI_math_vector_types.hh"

namespace blender {

struct ImBuf;
struct Image;
struct Material;

/** Holds the map of the material while a stroke runs. Reading it is thread safe. */
class BrushLimit {
  Image *image_ = nullptr;
  Map<int, ImBuf *> tiles_;
  float2 range_ = {0.0f, 1.0f};
  int channel_ = 0;
  bool invert_ = false;

 public:
  explicit BrushLimit(const Material *material);
  ~BrushLimit();
  BrushLimit(const BrushLimit &) = delete;
  BrushLimit &operator=(const BrushLimit &) = delete;

  explicit operator bool() const
  {
    return image_ != nullptr;
  }

  /** How much a brush may paint here, from 0 to 1. */
  float operator()(const float2 &uv) const;
};

}  // namespace blender
