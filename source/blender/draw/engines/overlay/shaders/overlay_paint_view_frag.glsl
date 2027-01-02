/* SPDX-License-Identifier: GPL-2.0-or-later */

#include "infos/overlay_paint_infos.hh"

FRAGMENT_SHADER_CREATE_INFO(overlay_paint_view)

/* Matches Paints::ViewMode. */
#define VIEW_COLOR 0
#define VIEW_DATA 1
#define VIEW_SIGNED 2
#define VIEW_VECTOR 3
#define VIEW_MASK 4
#define VIEW_LAYER 5
#define VIEW_CHECKER 6
#define VIEW_EMPTY 7

float decode_srgb(float value)
{
  return value < 0.04045f ? value / 12.92f : pow((value + 0.055f) / 1.055f, 2.4f);
}

float3 decode_srgb(float3 value)
{
  return float3(decode_srgb(value.r), decode_srgb(value.g), decode_srgb(value.b));
}

void main()
{
  float2 uv = view_tiled ? uv_interp - tile_offset : fract(uv_interp);
  if (any(lessThan(uv, float2(0.0f))) || any(greaterThan(uv, float2(1.0f)))) {
    gpu_discard_fragment();
    return;
  }
  if (view_mode == VIEW_CHECKER) {
    /* The hue tells where in the UV tile a square is, so mirrored parts stand out. */
    float2 cell = floor(uv * 16.0f);
    float shade = mod(cell.x + cell.y, 2.0f) < 0.5f ? 0.35f : 0.75f;
    float3 tint = float3(0.6f + 0.4f * uv.x, 0.6f + 0.4f * uv.y, 0.9f - 0.3f * uv.x);
    frag_color = float4(decode_srgb(shade * tint), 1.0f);
    return;
  }
  if (view_tiled) {
    /* Textures repeat, which would bring in the opposite edge of the tile. */
    float2 margin = 0.5f / float2(textureSize(view_map, 0));
    uv = clamp(uv, margin, 1.0f - margin);
  }
  float4 value = textureLod(view_map, uv, 0.0f);
  if (view_mode == VIEW_LAYER) {
    /* Stripes set the tint apart from red paint. */
    float stripe = step(0.5f, fract((gl_FragCoord.x - gl_FragCoord.y) / 16.0f));
    float3 tint = mix(float3(1.0f, 0.04f, 0.02f), float3(1.0f, 0.3f, 0.25f), stripe);
    frag_color = float4(tint, 0.65f * clamp(value.r, 0.0f, 1.0f));
    return;
  }
  if (view_mode == VIEW_MASK) {
    frag_color = float4(decode_srgb(clamp(value.rrr, 0.0f, 1.0f)), 1.0f);
    return;
  }
  /* Squares of the screen stay the same size on every part of the model. */
  float2 square = floor(gl_FragCoord.xy / 8.0f);
  float3 checks = float3(mod(square.x + square.y, 2.0f) < 0.5f ? 0.025f : 0.045f);
  float alpha = view_mode == VIEW_EMPTY ? 0.0f : clamp(value.a, 0.0f, 1.0f);
  float3 color = float3(0.0f);
  if (alpha > 1e-5f) {
    color = value.rgb / alpha;
    if (view_mode == VIEW_DATA) {
      color = decode_srgb(clamp(color.rrr, 0.0f, 1.0f));
    }
    else if (view_mode == VIEW_SIGNED) {
      color = decode_srgb(clamp(color.rrr * 0.5f + 0.5f, 0.0f, 1.0f));
    }
    else if (view_mode == VIEW_VECTOR) {
      color = decode_srgb(clamp(color, 0.0f, 1.0f));
    }
  }
  frag_color = float4(mix(checks, color, alpha), 1.0f);
}
