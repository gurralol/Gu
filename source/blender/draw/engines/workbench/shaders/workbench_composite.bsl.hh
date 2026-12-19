/* SPDX-FileCopyrightText: 2023 Blender Authors
 *
 * SPDX-License-Identifier: GPL-2.0-or-later */

/**
 * Deferred pipeline resolve pass.
 */

#pragma once

#include "gpu_shader_fullscreen.bsl.hh"
#include "workbench_cavity.bsl.hh"
#include "workbench_common.bsl.hh"
#include "workbench_curvature.bsl.hh"
#include "workbench_defines.hh"
#include "workbench_matcap.bsl.hh"
#include "workbench_world_light.bsl.hh"

namespace workbench::resolve {

struct Constants {
  [[compilation_constant]] int lighting_mode; /* WORKBENCH_LIGHTING_* */
  [[compilation_constant]] bool use_cavity;
  [[compilation_constant]] bool use_curvature;
  [[compilation_constant]] bool use_shadow;
  [[compilation_constant]] bool use_matcap_shadow;
};

struct Resources {
  [[resource_table]] Constants consts;

  [[sampler(3)]] sampler2DDepth depth_tx;
  [[sampler(4)]] sampler2D normal_tx;
  [[sampler(5)]] sampler2D material_tx;

  [[sampler(6), condition(use_curvature)]] usampler2D object_id_tx;

  [[sampler(8), condition(use_shadow)]] usampler2D stencil_tx;
  [[sampler(9), condition(use_matcap_shadow)]] sampler2DDepth matcap_depth_tx;

  [[sampler(WB_MATCAP_SLOT), condition(lighting_mode == WORKBENCH_LIGHTING_MATCAP)]]
  sampler2DArray matcap_tx;

  [[resource_table]] workbench::World world;

  [[resource_table, condition(use_cavity)]] workbench::Cavity cavity;
};

[[vertex]] void vert([[vertex_id]] const int &vert_id, [[position]] float4 &out_pos)
{
  fullscreen_vertex(vert_id, out_pos);
}

struct FragOut {
  [[frag_color(0)]] float4 color;
};

/* Use a small filter during strokes, then resolve a softer edge on the first idle redraw.
 * The projection spans the same distance in all three axes, so bias is in shadow texels. */
float matcap_visibility(sampler2DDepth depth_map, float3 coord, float cosine)
{
  int size = textureSize(depth_map, 0).x;
  int radius = size <= 1024 ? 1 : 2;
  float bias = (0.65f + float(radius) * sqrt(max(0.0f, 1.0f - cosine * cosine)) /
                            max(0.15f, cosine)) / float(size);
  int2 center = int2(coord.xy * float(size));
  float lit = 0.0f;
  float total = 0.0f;
  for (int y = -radius; y <= radius; y++) {
    for (int x = -radius; x <= radius; x++) {
      int2 pixel = clamp(center + int2(x, y), int2(0), int2(size - 1));
      float blocker = texelFetch(depth_map, pixel, 0).r;
      float weight = float((radius + 1 - abs(x)) * (radius + 1 - abs(y)));
      lit += weight * step(coord.z - bias, blocker);
      total += weight;
    }
  }
  return smoothstep(-0.15f, 0.15f, cosine) * lit / total;
}

[[fragment]] void frag([[frag_coord]] const float4 &frag_coord,
                       [[resource_table]] Resources &srt,
                       [[resource_table]] draw::View &views,
                       [[out]] FragOut &frag_out)
{
  float2 uv = frag_coord.xy / float2(textureSize(srt.depth_tx, 0).xy);

  float depth = texture(srt.depth_tx, uv).r;
  if (depth == 1.0f) {
    /* Skip the background. */
    gpu_discard_fragment();
    return;
  }

  ViewMatrices view = views.get(0);
  /* Normal and Incident vector are in view-space. Lighting is evaluated in the camera view-space,
   * which differs for panoramic cube faces. */
  float3 P = view.point_screen_to_view(float3(uv, 0.5f));
  float3 V = workbench::lighting_space_direction(srt.world, view.view_incident_vector(P));
  float3 N = workbench::lighting_space_direction(
      srt.world, workbench::normal_decode(texture(srt.normal_tx, uv)));
  float4 mat_data = texture(srt.material_tx, uv);

  float3 base_color = mat_data.rgb;
  float4 color = float4(1.0f);

  if (srt.consts.lighting_mode == WORKBENCH_LIGHTING_MATCAP) [[static_branch]] {
    /* When using matcaps, mat_data.a is the back-face sign. */
    N = (mat_data.a > 0.0f) ? N : -N;
    color.rgb = workbench::get_matcap_lighting(srt.world, srt.matcap_tx, base_color, N, V);
  }
  else if (srt.consts.lighting_mode == WORKBENCH_LIGHTING_STUDIO) [[static_branch]] {
    float roughness = 0.0f, metallic = 0.0f;
    workbench::float_pair_decode(mat_data.a, roughness, metallic);
    color.rgb = workbench::get_world_lighting(srt.world, base_color, roughness, metallic, N, V);
  }
  else if (srt.consts.lighting_mode == WORKBENCH_LIGHTING_FLAT) [[static_branch]] {
    color.rgb = base_color;
  }

  float cavity = 0.0f, edges = 0.0f, curvature = 0.0f;
  if (srt.consts.use_cavity) [[static_branch]] {
    workbench::cavity_compute(
        srt.cavity, srt.world, view, srt.depth_tx, srt.normal_tx, uv, cavity, edges);
  }

  if (srt.consts.use_curvature) [[static_branch]] {
    workbench::curvature_compute(srt.world, srt.object_id_tx, srt.normal_tx, uv, curvature);
  }
  color.rgb *= clamp((1.0f - cavity) * (1.0f + edges) * (1.0f + curvature), 0.0f, 4.0f);

  if (srt.consts.use_shadow) [[static_branch]] {
    bool shadow = texture(srt.stencil_tx, uv).r != 0;
    color.rgb *= workbench::get_shadow(srt.world, N, shadow);
  }

  if (srt.consts.use_matcap_shadow) [[static_branch]] {
    const WorldData &world = srt.world.world_data;
    float3 position = view.point_screen_to_world(float3(uv, depth));
    float3 coord = (world.matcap_world_to_clip * float4(position, 1.0f)).xyz * 0.5f + 0.5f;
    if (all(greaterThan(coord, float3(0.0f))) && all(lessThan(coord, float3(1.0f)))) {
      float cosine = dot(N, world.matcap_light.xyz);
      float visibility = matcap_visibility(srt.matcap_depth_tx, coord, cosine);
      color.rgb *= mix(1.0f, visibility, world.matcap_light.w);
    }
  }

  frag_out.color = color;
}

/* clang-format off */
PipelineGraphic opaque_studio_cavity_curvature_shadow(         vert, frag, Constants{.lighting_mode = WORKBENCH_LIGHTING_STUDIO, .use_cavity = true,  .use_curvature = true,  .use_shadow = true , .use_matcap_shadow = false});
PipelineGraphic opaque_studio_cavity_curvature_no_shadow(      vert, frag, Constants{.lighting_mode = WORKBENCH_LIGHTING_STUDIO, .use_cavity = true,  .use_curvature = true,  .use_shadow = false, .use_matcap_shadow = false});
PipelineGraphic opaque_studio_cavity_no_curvature_shadow(      vert, frag, Constants{.lighting_mode = WORKBENCH_LIGHTING_STUDIO, .use_cavity = true,  .use_curvature = false, .use_shadow = true , .use_matcap_shadow = false});
PipelineGraphic opaque_studio_cavity_no_curvature_no_shadow(   vert, frag, Constants{.lighting_mode = WORKBENCH_LIGHTING_STUDIO, .use_cavity = true,  .use_curvature = false, .use_shadow = false, .use_matcap_shadow = false});
PipelineGraphic opaque_studio_no_cavity_curvature_shadow(      vert, frag, Constants{.lighting_mode = WORKBENCH_LIGHTING_STUDIO, .use_cavity = false, .use_curvature = true,  .use_shadow = true , .use_matcap_shadow = false});
PipelineGraphic opaque_studio_no_cavity_curvature_no_shadow(   vert, frag, Constants{.lighting_mode = WORKBENCH_LIGHTING_STUDIO, .use_cavity = false, .use_curvature = true,  .use_shadow = false, .use_matcap_shadow = false});
PipelineGraphic opaque_studio_no_cavity_no_curvature_shadow(   vert, frag, Constants{.lighting_mode = WORKBENCH_LIGHTING_STUDIO, .use_cavity = false, .use_curvature = false, .use_shadow = true , .use_matcap_shadow = false});
PipelineGraphic opaque_studio_no_cavity_no_curvature_no_shadow(vert, frag, Constants{.lighting_mode = WORKBENCH_LIGHTING_STUDIO, .use_cavity = false, .use_curvature = false, .use_shadow = false, .use_matcap_shadow = false});
PipelineGraphic opaque_matcap_cavity_curvature_shadow(         vert, frag, Constants{.lighting_mode = WORKBENCH_LIGHTING_MATCAP, .use_cavity = true,  .use_curvature = true,  .use_shadow = true , .use_matcap_shadow = false});
PipelineGraphic enhanced_cavity_curvature(      vert, frag, Constants{.lighting_mode = WORKBENCH_LIGHTING_MATCAP, .use_cavity = true,  .use_curvature = true,  .use_shadow = false, .use_matcap_shadow = true});
PipelineGraphic opaque_matcap_cavity_curvature_no_shadow(      vert, frag, Constants{.lighting_mode = WORKBENCH_LIGHTING_MATCAP, .use_cavity = true,  .use_curvature = true,  .use_shadow = false, .use_matcap_shadow = false});
PipelineGraphic opaque_matcap_cavity_no_curvature_shadow(      vert, frag, Constants{.lighting_mode = WORKBENCH_LIGHTING_MATCAP, .use_cavity = true,  .use_curvature = false, .use_shadow = true , .use_matcap_shadow = false});
PipelineGraphic enhanced_cavity_no_curvature(   vert, frag, Constants{.lighting_mode = WORKBENCH_LIGHTING_MATCAP, .use_cavity = true,  .use_curvature = false, .use_shadow = false, .use_matcap_shadow = true});
PipelineGraphic opaque_matcap_cavity_no_curvature_no_shadow(   vert, frag, Constants{.lighting_mode = WORKBENCH_LIGHTING_MATCAP, .use_cavity = true,  .use_curvature = false, .use_shadow = false, .use_matcap_shadow = false});
PipelineGraphic opaque_matcap_no_cavity_curvature_shadow(      vert, frag, Constants{.lighting_mode = WORKBENCH_LIGHTING_MATCAP, .use_cavity = false, .use_curvature = true,  .use_shadow = true , .use_matcap_shadow = false});
PipelineGraphic enhanced_no_cavity_curvature(   vert, frag, Constants{.lighting_mode = WORKBENCH_LIGHTING_MATCAP, .use_cavity = false, .use_curvature = true,  .use_shadow = false, .use_matcap_shadow = true});
PipelineGraphic opaque_matcap_no_cavity_curvature_no_shadow(   vert, frag, Constants{.lighting_mode = WORKBENCH_LIGHTING_MATCAP, .use_cavity = false, .use_curvature = true,  .use_shadow = false, .use_matcap_shadow = false});
PipelineGraphic opaque_matcap_no_cavity_no_curvature_shadow(   vert, frag, Constants{.lighting_mode = WORKBENCH_LIGHTING_MATCAP, .use_cavity = false, .use_curvature = false, .use_shadow = true , .use_matcap_shadow = false});
PipelineGraphic enhanced_no_cavity_no_curvature(vert, frag, Constants{.lighting_mode = WORKBENCH_LIGHTING_MATCAP, .use_cavity = false, .use_curvature = false, .use_shadow = false, .use_matcap_shadow = true});
PipelineGraphic opaque_matcap_no_cavity_no_curvature_no_shadow(vert, frag, Constants{.lighting_mode = WORKBENCH_LIGHTING_MATCAP, .use_cavity = false, .use_curvature = false, .use_shadow = false, .use_matcap_shadow = false});
PipelineGraphic opaque_flat_cavity_curvature_shadow(           vert, frag, Constants{.lighting_mode = WORKBENCH_LIGHTING_FLAT,   .use_cavity = true,  .use_curvature = true,  .use_shadow = true , .use_matcap_shadow = false});
PipelineGraphic opaque_flat_cavity_curvature_no_shadow(        vert, frag, Constants{.lighting_mode = WORKBENCH_LIGHTING_FLAT,   .use_cavity = true,  .use_curvature = true,  .use_shadow = false, .use_matcap_shadow = false});
PipelineGraphic opaque_flat_cavity_no_curvature_shadow(        vert, frag, Constants{.lighting_mode = WORKBENCH_LIGHTING_FLAT,   .use_cavity = true,  .use_curvature = false, .use_shadow = true , .use_matcap_shadow = false});
PipelineGraphic opaque_flat_cavity_no_curvature_no_shadow(     vert, frag, Constants{.lighting_mode = WORKBENCH_LIGHTING_FLAT,   .use_cavity = true,  .use_curvature = false, .use_shadow = false, .use_matcap_shadow = false});
PipelineGraphic opaque_flat_no_cavity_curvature_shadow(        vert, frag, Constants{.lighting_mode = WORKBENCH_LIGHTING_FLAT,   .use_cavity = false, .use_curvature = true,  .use_shadow = true , .use_matcap_shadow = false});
PipelineGraphic opaque_flat_no_cavity_curvature_no_shadow(     vert, frag, Constants{.lighting_mode = WORKBENCH_LIGHTING_FLAT,   .use_cavity = false, .use_curvature = true,  .use_shadow = false, .use_matcap_shadow = false});
PipelineGraphic opaque_flat_no_cavity_no_curvature_shadow(     vert, frag, Constants{.lighting_mode = WORKBENCH_LIGHTING_FLAT,   .use_cavity = false, .use_curvature = false, .use_shadow = true , .use_matcap_shadow = false});
PipelineGraphic opaque_flat_no_cavity_no_curvature_no_shadow(  vert, frag, Constants{.lighting_mode = WORKBENCH_LIGHTING_FLAT,   .use_cavity = false, .use_curvature = false, .use_shadow = false, .use_matcap_shadow = false});
/* clang-format on */

}  // namespace workbench::resolve
