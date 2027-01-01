/* SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include "paint_native_stamp.hh"

#include "BLI_math_vector_types.hh"
#include "BLI_vector.hh"

namespace blender {
struct Material;
struct Object;
struct bContext;
struct wmOperator;
struct wmOperatorType;

struct PaintRegion {
  Material *material;
  Vector<float4> clear;
  Vector<float4> fill;
  Vector<double> recipe;
  Vector<float3> colors;
  Vector<MaterialSample> samples;
  const char *clone_source_uid = nullptr;
};

const char *native_surface_bind(bContext *C,
                                Object &object,
                                Material &material,
                                const char *uid,
                                int mapping);
void native_region_properties(wmOperatorType *ot);
const char *native_region_resolve(bContext *C,
                                  wmOperator &op,
                                  Object &object,
                                  int64_t limit,
                                  Vector<PaintRegion> &regions);
}  // namespace blender
