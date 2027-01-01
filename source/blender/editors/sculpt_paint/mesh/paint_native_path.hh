/* SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include "paint_native_stamp.hh"

#include "BKE_bvhutils.hh"
#include "BLI_math_matrix_types.hh"
#include "BLI_array.hh"
#include "BLI_math_vector_types.hh"
#include "BLI_vector.hh"

namespace blender {
struct Object;
struct Image;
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
  MaterialStamp stamp;
  bool clone = false;
  char source_layer[128] = {}, source_uid[64] = {};
  float3 source_origin;
  float3x3 to_source;
  bool decal = false, wrap;
  bool projection = false, stencil = false, invert = false;
  float4x4 matrix, inverse;
  float2 offset, viewport, basis, flip;
  mutable bke::BVHTreeFromMesh tree;
  float4 sample_projection(float3 point, float3 facing) const;
  float4 sample_image(float u, float v) const;
  float3 center, normal, axis_u, axis_v;
  float depth, cosine;
  int columns, rows;
  Array<float4> pixels;
  const char *read_image(Image *image);
  float4 sample_decal(float3 point, float3 facing) const;
  float3 low, high;

  const char *prepare(wmOperator &op, const Object &object, const Mesh &mesh, Span<bool> visible);
  void build_bounds(int start, int count);
  float coverage(float3 point, float3 normal, int face) const;
};

void native_path_properties(wmOperatorType *ot);
}  // namespace blender
