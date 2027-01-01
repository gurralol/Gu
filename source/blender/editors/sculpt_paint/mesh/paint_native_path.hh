/* SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include "BLI_array.hh"
#include "BLI_math_vector_types.hh"
#include "BLI_vector.hh"

namespace blender {
struct Object;
struct Mesh;
struct wmOperator;
struct wmOperatorType;

struct NativeSurfacePath {
  struct Segment {
    float3 origin, direction, normal;
    float start, length;
  };
  Array<float3> positions;
  Vector<Segment> segments;
  Vector<double> recipe;
  float width, taper, spacing, phase, total;
  bool closed, stripe, stitches;
  int profile, cap;
  float3 low, high;

  const char *prepare(wmOperator &op, const Object &object, const Mesh &mesh, Span<bool> visible);
  float coverage(float3 point, float3 normal) const;
};

void native_path_properties(wmOperatorType *ot);
}  // namespace blender
