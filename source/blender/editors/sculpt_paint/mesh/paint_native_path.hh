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
    int component = -1;
    float total = 0;
    bool tip = false;
  };
  struct Bounds {
    float3 min, max;
    int start, count, skip;
  };
  Vector<Bounds> bounds;
  Array<int> components;
  Array<float3> positions;
  Vector<Segment> segments;
  Vector<double> recipe;
  float width, taper, spacing, phase, total;
  bool closed, stripe, stitches;
  int profile, cap, trail;
  bool trails;
  float3 low, high;

  const char *prepare(wmOperator &op, const Object &object, const Mesh &mesh, Span<bool> visible);
  void build_bounds(int start, int count);
  float coverage(float3 point, float3 normal, int face) const;
};

void native_path_properties(wmOperatorType *ot);
}  // namespace blender
