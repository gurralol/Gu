/* SPDX-License-Identifier: GPL-2.0-or-later */

/** \file
 * \ingroup edsculpt
 * Place the texture paint brush on the surface below the cursor.
 */

#include <cmath>

#include "BKE_mesh.hh"
#include "BKE_object.hh"
#include "BLI_kdopbvh.hh"
#include "BLI_math_rotation_c.hh"
#include "DEG_depsgraph_query.hh"
#include "DNA_mesh_types.h"
#include "DNA_object_types.h"
#include "DNA_screen_types.h"
#include "DNA_view3d_types.h"
#include "ED_view3d.hh"

#include "paint_surface.hh"

namespace blender::ed::sculpt_paint {

/** Steeper surfaces are treated as this steep, which also limits the stretch. */
static constexpr float min_facing = 0.087f; /* 85 degrees. */

float SurfaceDab::stretch(const float2 &screen_direction) const
{
  const float length = math::length(screen_direction);
  return length > 0.0f ? math::length(from_screen * screen_direction) / length : 1.0f;
}

float SurfaceDab::turn(const float2 &screen_direction) const
{
  const float2 on_surface = from_screen * screen_direction;
  return std::remainder(std::atan2(on_surface.y, on_surface.x) -
                            std::atan2(screen_direction.y, screen_direction.x),
                        float(2 * M_PI));
}

float SurfaceDab::turn_rake(const float rotation) const
{
  /* Images point up along the stroke. */
  const float heading = rotation - float(M_PI_2);
  return this->turn(float2(std::cos(heading), std::sin(heading)));
}

std::optional<PaintSurface> PaintSurface::create(const ViewContext &vc, const bool cull)
{
  if (!vc.obact || vc.obact->type != OB_MESH || !vc.rv3d || !vc.region || !vc.v3d) {
    return std::nullopt;
  }
  /* A script can change the view and paint before it is drawn. Its matrices are then still those of
   * the other kind of view, so the surface cannot be found reliably. */
  if ((vc.rv3d->persp == RV3D_ORTHO && vc.rv3d->is_persp) ||
      (vc.rv3d->persp == RV3D_PERSP && !vc.rv3d->is_persp))
  {
    return std::nullopt;
  }
  const Object *ob_eval = DEG_get_evaluated(vc.depsgraph, vc.obact);
  const Mesh *mesh = ob_eval ? BKE_object_get_evaluated_mesh(ob_eval) : nullptr;
  if (!mesh || mesh->faces_num == 0) {
    return std::nullopt;
  }
  PaintSurface surface;
  surface.depsgraph_ = vc.depsgraph;
  surface.region_ = vc.region;
  surface.v3d_ = vc.v3d;
  surface.rv3d_ = vc.rv3d;
  surface.mesh_ = mesh;
  surface.to_world_ = vc.obact->object_to_world();
  bool invertible;
  surface.to_object_ = math::invert(surface.to_world_, invertible);
  if (!invertible) {
    return std::nullopt;
  }
  surface.normal_to_world_ = math::transpose(float3x3(surface.to_object_));
  surface.cull_ = cull;
  /* Cached on the mesh, so this is only slow the first time. */
  surface.tree_ = mesh->bvh_corner_tris_no_hidden();
  if (!surface.tree_.tree) {
    return std::nullopt;
  }
  return surface;
}

struct CastData {
  const bke::BVHTreeFromMesh *tree;
  bool cull;
};

static void cast_callback(void *userdata, int index, const BVHTreeRay *ray, BVHTreeRayHit *hit)
{
  const CastData &data = *static_cast<const CastData *>(userdata);
  const BVHTreeRayHit previous = *hit;
  data.tree->raycast_callback(const_cast<bke::BVHTreeFromMesh *>(data.tree), index, ray, hit);
  if (data.cull && hit->index == index && hit->dist < previous.dist &&
      math::dot(float3(hit->no), float3(ray->direction)) > 0.0f)
  {
    *hit = previous;
  }
}

bool PaintSurface::cast(const float3 &start,
                        const float3 &direction,
                        const float length,
                        float3 &r_co,
                        float3 &r_no) const
{
  const float3 from = math::transform_point(to_object_, start);
  const float3 to = math::transform_direction(to_object_, direction);
  float factor;
  const float3 ray = math::normalize_and_get_length(to, factor);
  if (!(factor > 0.0f)) {
    return false;
  }
  BVHTreeRayHit hit;
  hit.index = -1;
  hit.dist = length == BVH_RAYCAST_DIST_MAX ? length : length * factor;
  CastData data{&tree_, cull_};
  BLI_bvhtree_ray_cast(tree_.tree, from, ray, 0.0f, &hit, cast_callback, &data);
  if (hit.index == -1) {
    return false;
  }
  r_co = math::transform_point(to_world_, float3(hit.co));
  r_no = math::normalize(normal_to_world_ * float3(hit.no));
  if (math::dot(r_no, direction) > 0.0f) {
    r_no = -r_no;
  }
  return !math::is_zero(r_no);
}

std::optional<SurfaceDab> PaintSurface::sample(const float2 &mouse, const float radius) const
{
  float3 start, view;
  if (!ED_view3d_win_to_ray_clipped(
          const_cast<Depsgraph *>(depsgraph_), region_, v3d_, mouse, start, view, true))
  {
    return std::nullopt;
  }
  SurfaceDab dab;
  float3 normal;
  if (!this->cast(start, view, BVH_RAYCAST_DIST_MAX, dab.center, normal)) {
    return std::nullopt;
  }

  float3 delta;
  ED_view3d_win_to_delta(
      region_, float2(1.0f, 0.0f), ED_view3d_calc_zfac(rv3d_, dab.center), delta);
  const float pixel = math::length(delta);
  if (!(pixel > 0.0f) || !std::isfinite(pixel)) {
    return std::nullopt;
  }
  dab.scale = 1.0f / pixel;

  /* Average the normal over the middle of the brush, so that it turns smoothly over edges. */
  const float reach = std::max(radius, 1.0f) * pixel;
  const float3 side = math::normalize(math::orthogonal(normal));
  const float3 other = math::cross(normal, side);
  float3 sum = normal;
  for (const int i : IndexRange(8)) {
    const float angle = float(i) * float(M_PI_4);
    const float3 point = dab.center + (side * std::cos(angle) + other * std::sin(angle)) *
                                          (reach * 0.5f);
    float3 ray = view;
    if (rv3d_->is_persp) {
      ray = math::normalize(point - float3(rv3d_->viewinv[3]));
    }
    float3 co, no;
    if (this->cast(point - ray * (2.0f * reach), ray, 4.0f * reach, co, no) &&
        math::distance(co, dab.center) < reach)
    {
      sum += no;
    }
  }
  normal = math::normalize(sum);
  if (math::is_zero(normal)) {
    return std::nullopt;
  }

  /* Tilt the axes of the screen onto the surface by the smallest rotation. They then change
   * smoothly, and a surface that faces the view keeps the axes of the screen. */
  const float3x3 camera = math::normalize(float3x3(float4x4(rv3d_->viewinv)));
  float3x3 tilt;
  rotation_between_vecs_to_mat3(tilt.ptr(), camera.z_axis(), normal);
  dab.axes = tilt * camera;
  dab.axes.z_axis() = normal;

  /* Slide a step on the screen along the view until it touches the surface. */
  const float facing = std::min(math::dot(view, normal), -min_facing);
  for (const int i : IndexRange(2)) {
    const float3 step = camera[i];
    const float3 on_surface = step - view * (math::dot(step, normal) / facing);
    dab.from_screen[i] = float2(math::dot(on_surface, dab.axes.x_axis()),
                                math::dot(on_surface, dab.axes.y_axis()));
  }
  return dab;
}

}  // namespace blender::ed::sculpt_paint
