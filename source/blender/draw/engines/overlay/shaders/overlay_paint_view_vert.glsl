/* SPDX-License-Identifier: GPL-2.0-or-later */

#include "infos/overlay_paint_infos.hh"

VERTEX_SHADER_CREATE_INFO(overlay_paint_view)

#include "draw_model_lib.glsl"
#include "draw_view_clipping_lib.glsl"
#include "draw_view_lib.glsl"
#include "overlay_panoramic_lib.glsl"

void main()
{
  float3 world_pos = drw_point_object_to_world(pos);
  gl_Position = overlay_point_world_to_homogenous(world_pos);

  /* The depth of EEVEE does not match exactly. */
  gl_Position.z -= 2e-5f * gl_Position.w;

  gl_Position.xy += pixel_offset * uniform_buf.size_viewport_inv * gl_Position.w;

  uv_interp = au;

  view_clipping_distances(world_pos);
}
