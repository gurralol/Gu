/* SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include "BLI_math_vector_types.hh"
#include "BLI_span.hh"
#include "BLI_string_ref.hh"

namespace blender {
struct MaterialPaintData;
struct Image;
struct ImBuf;
namespace bke::material_paint {

/** Write premultiplied scene-linear RGBA, or a replicated data value plus coverage. */
const char *evaluate(const MaterialPaintData &stack,
                     StringRef role,
                     int tile,
                     int block,
                     MutableSpan<float4> output,
                     float normal_strength = 4.0f);

/** Refresh a transient output. Reject existing authored images and edited previews. */
const char *refresh_preview(const MaterialPaintData &stack,
                            StringRef role,
                            int tile,
                            int block,
                            float strength,
                            Image &image,
                            ImBuf &buffer,
                            bool create,
                            int &r_changed_blocks);

}  // namespace bke::material_paint
}  // namespace blender
