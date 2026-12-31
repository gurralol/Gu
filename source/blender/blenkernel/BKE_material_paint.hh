/* SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include "DNA_material_types.h"

namespace blender::bke::material_paint {

constexpr int format_version = 1;

/** All links point backwards. Parents and referenced sources must precede their consumers. */
const char *validate(const MaterialPaintData &stack);
PaintStackItem *find(const MaterialPaintData &stack, const char *uid);
const char *append(MaterialPaintData &stack,
                   ePaintStackItemKind kind,
                   const char *name,
                   const char *parent_uid,
                   const char *source_uid,
                   const char *role,
                   Image *image,
                   const char *uid,
                   PaintStackItem *&r_item);
const char *remove(MaterialPaintData &stack, PaintStackItem &item);
}  // namespace blender::bke::material_paint
