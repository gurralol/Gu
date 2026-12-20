/* SPDX-FileCopyrightText: 2026 Blender Authors
 *
 * SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include "gpu_shader_colorspace.bsl.hh"

namespace builtin::reference {

struct Resources {
  [[push_constant]] const float4x4 ModelViewProjectionMatrix;
  [[push_constant]] const float3x3 gpu_scene_linear_to_rec709;
  [[sampler(0)]] sampler2D image;
};

struct VertIn {
  [[attribute(0)]] float3 pos;
  [[attribute(1)]] float2 texCoord;
};

struct VertOut {
  [[smooth]] float2 uv;
};

struct FragOut {
  [[frag_color(0)]] float4 color;
};

[[vertex]] void reference_vert([[resource_table]] const Resources &srt,
                               [[in]] const VertIn &v_in,
                               [[out]] VertOut &v_out,
                               [[position]] float4 &out_pos)
{
  out_pos = srt.ModelViewProjectionMatrix * float4(v_in.pos, 1.0f);
  v_out.uv = v_in.texCoord;
}

float luminance(float3 rgb)
{
  return dot(rgb, float3(0.2126f, 0.7152f, 0.0722f));
}

[[fragment]] void reference_frag([[resource_table]] const Resources &srt,
                                 [[resource_table]] const ColorSpace &colorspace,
                                 [[in]] const VertOut &v_out,
                                 [[out]] FragOut &frag_out)
{
  float4 col = texture(srt.image, v_out.uv);
  float3 linear = srt.gpu_scene_linear_to_rec709 * col.rgb;
  col.rgb = float3(luminance(linear));
  col = ColorSpace::scene_linear_to_rec709_srgb(float3x3(float3(1, 0, 0), float3(0, 1, 0), float3(0, 0, 1)), col);
  frag_out.color = colorspace.rec709_srgb_to_output_space(col);
}

}  // namespace builtin::reference

PipelineGraphic gpu_shader_reference(builtin::reference::reference_vert,
                                     builtin::reference::reference_frag);
