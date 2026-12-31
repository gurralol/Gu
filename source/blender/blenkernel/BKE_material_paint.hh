/* SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include "BLI_function_ref.hh"
#include "DNA_material_types.h"

namespace blender {
struct Main;
struct ReportList;
}

namespace blender::bke::material_paint {

constexpr int format_version = 1;

enum ItemFlag : int {
  Hidden = 1 << 0,
  Locked = 1 << 1,
  Fill = 1 << 2,
  Clip = 1 << 3,
  Invert = 1 << 4,
  PaintRGB = 1 << 5,
};

const char *initialize(Material &material, int size);
/** After a successful single-view source transaction, clear resident dirty flags. */
void mark_sources_saved(Image &image);
Image *active_image(const MaterialPaintData &stack);
bool image_locked(const MaterialPaintData &stack, const Image &image);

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

/** Stage a consistent revision across materials. Memfile undo uses a separate path. */
bool write_with_sources(Main &bmain,
                        ReportList *reports,
                        bool keep_dirty,
                        FunctionRef<bool()> write);
}  // namespace blender::bke::material_paint
