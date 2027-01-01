/* SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include "BLI_math_vector_types.hh"

namespace blender {
struct Material;

struct PaintMaterialBases {
  float3 color;
  float3 emission;
  float metallic;
  float roughness;
  float opacity;
};

/** Read artist constants at the renderer boundary without modifying the adapter. */
const char *paint_material_bases(Material &material, PaintMaterialBases &result);

}  // namespace blender
