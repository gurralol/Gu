/* SPDX-FileCopyrightText: 2026 Blender Authors
 *
 * SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include "gpu_shader_colorspace.bsl.hh"

namespace builtin::reference {

struct Resources {
  [[push_constant]] const float4x4 ModelViewProjectionMatrix;
  [[push_constant]] const float4x4 to_rec709;
  [[push_constant]] const float4 local_light;
  [[push_constant]] const float4 local_color;
  [[push_constant]] const float4 board_light;
  [[push_constant]] const float4 board_color;
  [[push_constant]] const float4 local_levels;
  [[push_constant]] const float4 board_levels;
  [[push_constant]] const float4 local_study;
  [[push_constant]] const float4 board_study;
  [[push_constant]] const float4 local_tone;
  [[push_constant]] const float4 board_tone;
  [[push_constant]] const float4 filter_params;
  [[sampler(1)]] sampler2D local_curve;
  [[sampler(2)]] sampler2D board_curve;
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

float3 to_display(float3 linear)
{
  float3x3 identity = float3x3(float3(1, 0, 0), float3(0, 1, 0), float3(0, 0, 1));
  return ColorSpace::scene_linear_to_rec709_srgb(identity, float4(linear, 1.0f)).rgb;
}

float3 to_linear(float3 rgb)
{
  float3 c = max(rgb, float3(0.0f));
  return mix(c / 12.92f, pow((c + 0.055f) / 1.055f, float3(2.4f)), step(float3(0.04045f), c));
}

/* Preserve over-range highlights until display. Exposure is a linear multiplier,
 * contrast pivots around display middle gray and hue rotates around the gray axis. */
float3 adjust(float3 linear,
              sampler2D curve,
              bool before_levels,
              float4 tone,
              float4 study,
              float4 levels,
              float4 light,
              float4 color)
{
  if (light.x == 0.0f) {
    return linear;
  }
  linear *= light.x;
  linear *= exp2(float3(0.5f, 0.0f, -0.5f) * tone.z);
  /* Weight exposure changes by the original luminance. Darkening highlights
   * gives over-range input a chance to return to the visible range. */
  float value = max(luminance(linear), 0.0f);
  float shadows = 1.0f - smoothstep(0.0f, 0.45f, value);
  float highlights = smoothstep(0.18f, 1.0f, value);
  linear *= exp2(2.0f * (shadows * tone.x + highlights * tone.y));
  float3 rgb = to_display(linear);
  rgb = (rgb + light.y - 0.5f) * light.z + 0.5f;
  rgb = pow(max(rgb, float3(0.0f)), float3(light.w));
  if (before_levels) {
    return to_linear(rgb);
  }
  if (levels.x != 0.0f || levels.y != 1.0f || levels.z != 1.0f) {
    rgb = clamp((rgb - levels.x) / max(levels.y - levels.x, 0.001f), 0.0f, 1.0f);
    rgb = pow(rgb, float3(levels.z));
  }
  if (tone.w > 0.0f) {
    float3 t = (clamp(rgb, 0.0f, 1.0f) * 256.0f + 0.5f) / 257.0f;
    float3 mapped = float3(texture(curve, float2(t.r, 0.5f)).r,
                           texture(curve, float2(t.g, 0.5f)).g,
                           texture(curve, float2(t.b, 0.5f)).b);
    rgb = mapped + max(rgb - 1.0f, float3(0.0f));
  }
  if (color.y != 0.0f) {
    float3 axis = float3(0.57735026919f);
    rgb = rgb * cos(color.y) + cross(axis, rgb) * sin(color.y) +
          axis * dot(axis, rgb) * (1.0f - cos(color.y));
  }
  linear = to_linear(rgb);
  linear = mix(float3(luminance(linear)), linear, color.x);
  if (study.w > 0.0f) {
    linear = to_linear(float3(1.0f) - to_display(linear));
  }
  if (study.x > 0.0f) {
    float brightness = to_display(float3(luminance(linear))).x;
    if (study.x == 2.0f) {
      return float3(step(study.z, brightness));
    }
    float band = floor(clamp(brightness, 0.0f, 1.0f) * study.y + 0.5f) / study.y;
    float target = to_linear(float3(band)).x;
    linear = luminance(linear) > 0.0f ? linear * (target / luminance(linear)) : float3(0.0f);
  }
  return linear;
}

/* Six equally spaced display-value intervals, dark blue through red. */
float3 false_color(float value)
{
  if (value < 1.0f / 6.0f) {
    return float3(0.19f, 0.16f, 0.58f);
  }
  if (value < 2.0f / 6.0f) {
    return float3(0.07f, 0.55f, 0.86f);
  }
  if (value < 3.0f / 6.0f) {
    return float3(0.15f, 0.75f, 0.55f);
  }
  if (value < 4.0f / 6.0f) {
    return float3(0.94f, 0.87f, 0.28f);
  }
  if (value < 5.0f / 6.0f) {
    return float3(1.0f, 0.52f, 0.13f);
  }
  return float3(0.91f, 0.15f, 0.20f);
}

[[fragment]] void reference_frag([[resource_table]] const Resources &srt,
                                 [[resource_table]] const ColorSpace &colorspace,
                                 [[in]] const VertOut &v_out,
                                 [[out]] FragOut &frag_out)
{
  float4 col;
  if (srt.filter_params.x > 0.0f) {
    /* A small binomial kernel at a continuous mip level gives a bounded cost even
     * for wide filters. Work in associated alpha while accumulating samples. */
    float radius = srt.filter_params.x;
    float2 spacing = float2(radius * 0.5f) / float2(textureSize(srt.image, 0));
    float lod = max(0.0f, log2(radius * 0.5f));
    col = float4(0.0f);
    for (int y = -1; y <= 1; y++) {
      for (int x = -1; x <= 1; x++) {
        float2 uv = v_out.uv + float2(x, y) * spacing;
        float4 tap = textureLod(srt.image, uv, lod);
        if (srt.filter_params.y == 0.0f) {
          tap.rgb *= tap.a;
        }
        col += tap * float((2 - abs(x)) * (2 - abs(y))) * 0.0625f;
      }
    }
    col.rgb = col.a > 0.00001f ? col.rgb / col.a : float3(0.0f);
  }
  else {
    col = texture(srt.image, v_out.uv);
  }
  float3 linear = (srt.to_rec709 * col).rgb;
  linear = adjust(linear,
                  srt.local_curve,
                  srt.filter_params.z == 1.0f,
                  srt.local_tone,
                  srt.local_study,
                  srt.local_levels,
                  srt.local_light,
                  srt.local_color);
  if (srt.filter_params.z != 1.0f) {
    linear = adjust(linear,
                    srt.board_curve,
                    srt.filter_params.z == 2.0f,
                    srt.board_tone,
                    srt.board_study,
                    srt.board_levels,
                    srt.board_light,
                    srt.board_color);
  }
  if (srt.filter_params.z > 0.0f) {
    frag_out.color = float4(to_display(float3(luminance(linear))), col.a);
    return;
  }
  col.rgb = srt.filter_params.w > 0.0f ? false_color(to_display(float3(luminance(linear))).x) :
                                        to_display(linear);
  frag_out.color = colorspace.rec709_srgb_to_output_space(col);
}

}  // namespace builtin::reference

PipelineGraphic gpu_shader_reference(builtin::reference::reference_vert,
                                     builtin::reference::reference_frag);
