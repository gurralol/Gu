/* SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include "BLI_math_vector.hh"
#include "BLI_vector.hh"

namespace blender {

struct MaterialSample {
  float3 color, normal;
  float roughness, metallic, height, alpha;
  float4 data_alpha{};
};

struct MaterialStamp {
  struct Placement {
    float3 origin, normal;
    double3 u, v;
    float relief;
  };
  struct Profile {
    double alpha, height, light, roughness, metallic;
  };
  Vector<Placement> placements;
  int kind;
  float3 tint;
  float radius;

  Profile profile(double x, double y) const
  {
    const auto ramp = [](double t) { return std::clamp(t, 0.0, 1.0); };
    const auto bell = [](double t) { return std::exp(-t * t); };
    const double ax = std::abs(x), ay = std::abs(y);
    switch (kind) {
      case 0: {
        const double r = std::hypot(x, y);
        const double slot = ramp((.095 - ay) * 34) * ramp((.55 - ax) * 28);
        const double head = ramp((.76 - r) * 9);
        const double z = head * (.94 - .24 * r * r - .59 * slot) -
                        .22 * ramp((.95 - r) * 14) * (1 - head);
        return {ramp((1 - r) * 16), z, .88, .31 + .29 * slot, .9};
      }
      case 1: {
        const double d = std::abs(y - .07 * std::sin(9 * x) - .045 * std::sin(17 * x)) /
                        std::max(.15, 1 - x * x);
        const double rim = bell((d - .18) * 12);
        return {ramp((.45 - d) * 7) * ramp((1 - ax) * 12),
                .35 * rim - bell(d * 9), .4 + .4 * rim, .61, 0};
      }
      case 2: {
        const double stitch = ramp((.11 - std::abs(ay - .25)) * 16) *
                             ramp((.34 - std::abs(x * 4 - std::floor(x * 4 + .5))) * 10);
        return {ramp((.56 - ay) * 12) * ramp((1 - ax) * 20),
                .17 + .52 * stitch - .5 * bell(y * 14),
                .54 + .43 * stitch, .8 - .2 * stitch, 0};
      }
      default: {
        const double d = std::hypot(std::max(ax - .85, 0.0), std::max(ay - .63, 0.0)) +
                        std::min(std::max(ax - .85, ay - .63), 0.0);
        const double trim = bell((d + .025) * 16);
        return {ramp((.15 - d) * 15), .38 * trim - .42 * ramp(-d * 12),
                .46 + .35 * trim, .42 - .18 * trim, .62};
      }
    }
  }

  MaterialSample sample(double3 point, float3 facing, float3 tangent, float3 bitangent) const
  {
    /* The last covering mark owns all channels, including its pressure. */
    for (int i = placements.size() - 1; i >= 0; i--) {
      const Placement &mark = placements[i];
      if (math::dot(facing, mark.normal) <= .15f) {
        continue;
      }
      const double3 p = (point - double3(mark.origin)) / double(radius);
      if (math::reduce_max(math::abs(p)) > 1.6f || std::abs(math::dot(p, double3(mark.normal))) > .35f) {
        continue;
      }
      const double x = math::dot(p, mark.u), y = math::dot(p, mark.v);
      const Profile shape = profile(x, y);
      if (shape.alpha <= 0) {
        continue;
      }
      constexpr double e = .01;
      const double dx = (profile(x + e, y).height - profile(x - e, y).height) / (2 * e);
      const double dy = (profile(x, y + e).height - profile(x, y - e).height) / (2 * e);
      const float3 grad((dx * mark.u + dy * mark.v) * -double(mark.relief));
      const float3 normal = math::normalize(float3(math::dot(grad, tangent),
                                                  math::dot(grad, bitangent), 1));
      return {tint * float(shape.light), .5f + .5f * normal, float(shape.roughness), float(shape.metallic),
              float(shape.height * mark.relief), float(shape.alpha)};
    }
    return {};
  }
};

}  // namespace blender
