/* SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include "gpu_shader_compat.hh"

namespace material_paint {

struct Resources {
  [[push_constant]] int pixel_count;
  [[push_constant]] int layer_count;
  [[storage(0, read)]] const uint (&planes)[];
  [[storage(1, read)]] const float (&linear_table)[];
  [[storage(2, write)]] float4 (&composite)[];
};

[[compute]] [[local_size(128, 1, 1)]] void composite_comp(
    [[resource_table]] Resources &srt, [[global_invocation_id]] const uint3 global_id)
{
  const int pixel = int(global_id.x);
  if (pixel >= srt.pixel_count) {
    return;
  }
  float4 result = float4(0.0f);
  for (int layer = 0; layer < srt.layer_count; layer++) {
    uint rgba = srt.planes[layer * srt.pixel_count + pixel];
    float weight = float(rgba >> 24u) * (1.0f / 255.0f);
    float3 value = float3(srt.linear_table[rgba & 255u],
                          srt.linear_table[(rgba >> 8u) & 255u],
                          srt.linear_table[(rgba >> 16u) & 255u]);
    result = result * (1.0f - weight) + float4(value, 1.0f) * weight;
  }
  srt.composite[pixel] = result;
}

}  // namespace material_paint

PipelineCompute gpu_shader_material_paint(material_paint::composite_comp);
