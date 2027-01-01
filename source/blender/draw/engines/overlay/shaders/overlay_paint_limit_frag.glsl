/* SPDX-License-Identifier: GPL-2.0-or-later */

#include "infos/overlay_paint_infos.hh"

FRAGMENT_SHADER_CREATE_INFO(overlay_paint_limit)

float encode_srgb(float value)
{
  return value < 0.0031308f ? value * 12.92f : 1.055f * pow(value, 1.0f / 2.4f) - 0.055f;
}

/* Matches BrushLimit, which decides what the brush paints. */
void main()
{
  float2 uv = limit_tiled ? uv_interp - tile_offset : fract(uv_interp);
  if (any(lessThan(uv, float2(0.0f))) || any(greaterThanEqual(uv, float2(1.0f)))) {
    gpu_discard_fragment();
    return;
  }
  float4 color = textureLod(limit_map, uv, 0.0f);
  float paint = 0.0f;
  if (color.a > 1e-5f) {
    color.rgb /= color.a;
    if (limit_srgb) {
      color.rgb = float3(encode_srgb(color.r), encode_srgb(color.g), encode_srgb(color.b));
    }
    float value = limit_channel == 4 ? (color.r + color.g + color.b) / 3.0f :
                                       color[limit_channel];
    float width = limit_range.y - limit_range.x;
    paint = abs(width) < 1e-5f ? step(limit_range.x, value) :
                                 clamp((value - limit_range.x) / width, 0.0f, 1.0f);
    if (limit_invert) {
      paint = 1.0f - paint;
    }
  }
  /* Two tones stay visible on light and dark paint. */
  float stripe = step(0.5f, fract((gl_FragCoord.x + gl_FragCoord.y) / 12.0f));
  frag_color = float4(float3(mix(0.02f, 0.35f, stripe)), (1.0f - paint) * 0.5f * opacity);
}
