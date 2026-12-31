/* SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include "BLI_math_vector_types.hh"
#include "BLI_span.hh"
#include "BLI_string_ref.hh"

namespace blender {
struct MaterialPaintData;
namespace bke::material_paint {

/** Write premultiplied scene-linear RGBA, or a replicated data value plus coverage. */
const char *evaluate(const MaterialPaintData &stack,
                     StringRef role,
                     int tile,
                     int block,
                     MutableSpan<float4> output,
                     float normal_strength = 4.0f);

}  // namespace bke::material_paint
}  // namespace blender
