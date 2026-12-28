/* SPDX-License-Identifier: GPL-2.0-or-later */
#pragma once

#include "BLI_math_vector.hh"

namespace blender::ed::sculpt_paint::brushes::clay {

/* Use concentric rounded squares so adjusting the corner radius never hardens the center.
 * Measure depth along the local surface normal. The default sphere needs no frame. */
class SculptGLTip {
  float roundness_ = 1.0f;
  float3 x_{}, y_{}, z_{};

 public:
  SculptGLTip() = default;

  SculptGLTip(const float roundness, const float3 &normal, const float3 &heading)
      : roundness_(roundness), z_(normal)
  {
    y_ = math::normalize(math::cross(normal, heading));
    if (math::is_zero(y_)) {
      y_ = math::normalize(math::orthogonal(normal));
    }
    x_ = math::cross(y_, normal);
  }

  float distance_squared(const float3 &delta) const
  {
    if (roundness_ == 1.0f) {
      return math::length_squared(delta);
    }
    const float x = std::abs(math::dot(delta, x_));
    const float y = std::abs(math::dot(delta, y_));
    const float depth_sq = math::square(math::dot(delta, z_));
    const float side = 1.0f - roundness_;
    if (std::min(x, y) <= side * std::max(x, y)) {
      return math::square(std::max(x, y)) + depth_sq;
    }
    /* For the arc, solve |(x, y) - side * (d, d)| = roundness * d for the
     * enclosing half-width d. Rationalizing avoids dividing by the quadratic coefficient,
     * which vanishes for an intermediate roundness. */
    const float length_sq = x * x + y * y;
    const float root = std::sqrt(std::max(0.0f, math::square(roundness_) * length_sq -
                                                    math::square(side * (x - y))));
    const float d = length_sq / (side * (x + y) + root);
    return d * d + depth_sq;
  }
};

}  // namespace blender::ed::sculpt_paint::brushes::clay
