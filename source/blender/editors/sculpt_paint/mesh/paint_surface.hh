/* SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include <optional>

#include "BKE_bvhutils.hh"
#include "BLI_math_matrix.hh"
#include "BLI_math_matrix_types.hh"
#include "BLI_math_vector.hh"

namespace blender {

struct ARegion;
struct Depsgraph;
struct Mesh;
struct Object;
struct RegionView3D;
struct View3D;
struct ViewContext;

namespace ed::sculpt_paint {

/**
 * One brush dab lying on the surface, in world space. Lengths on the surface are measured in
 * "surface pixels": the size a screen pixel has at the depth of the center. A surface that faces
 * the view therefore gives the same dab as painting from the view.
 */
struct SurfaceDab {
  float3 center;
  /** Columns are the right, up and normal axis of the brush. */
  float3x3 axes;
  /** Surface pixels for each world unit. */
  float scale;
  /** Change on the surface for a small step on the screen. */
  float2x2 from_screen;

  /** Offset from the center along the brush axes, in surface pixels. */
  float3 local(const float3 &world) const
  {
    return math::transpose(axes) * (world - center) * scale;
  }
  /** Inverse of #local for a point in the plane of the brush. */
  float3 world(const float2 &offset) const
  {
    return center + (axes.x_axis() * offset.x + axes.y_axis() * offset.y) / scale;
  }
  /** Distance covered on the surface for each pixel moved on the screen in this direction. */
  float stretch(const float2 &screen_direction) const;
  /** How far a direction on the screen turns when it is laid on the surface. */
  float turn(const float2 &screen_direction) const;
  /** #turn for a brush image that is rotated to follow the stroke, see #MTEX_ANGLE_RAKE. */
  float turn_rake(float rotation) const;
};

/** Finds the surface below the brush without needing sculpt data. */
class PaintSurface {
  const Depsgraph *depsgraph_ = nullptr;
  const ARegion *region_ = nullptr;
  const View3D *v3d_ = nullptr;
  const RegionView3D *rv3d_ = nullptr;
  const Mesh *mesh_ = nullptr;
  bke::BVHTreeFromMesh tree_;
  float4x4 to_world_;
  float4x4 to_object_;
  float3x3 normal_to_world_;
  bool cull_ = true;

 public:
  /** \param cull: Ignore faces that point away from the view. */
  static std::optional<PaintSurface> create(const ViewContext &vc, bool cull);

  /** \param radius: Brush radius on the screen. The normal is averaged over this area. */
  std::optional<SurfaceDab> sample(const float2 &mouse, float radius) const;

 private:
  bool cast(const float3 &start, const float3 &direction, float length, float3 &r_co, float3 &r_no)
      const;
};

}  // namespace ed::sculpt_paint
}  // namespace blender
