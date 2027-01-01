/* SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include "BLI_function_ref.hh"
#include "BLI_string_ref.hh"
#include "DNA_material_types.h"

namespace blender {
struct Main;
struct Object;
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
  /** A float brush deposits premultiplied samples. Imported data may instead be straight. */
  Associated = 1 << 6,
  /** Include this optional output binding in the Principled adapter. */
  ShaderOutput = 1 << 7,
  /** A constant normal channel stores signed XYZ before interpolation and encoding. */
  SignedNormal = 1 << 8,
};

enum class ScalarBrush { None, Data, Height };
ScalarBrush scalar_brush(Object *object, const Image &image);
inline float brush_value(const ScalarBrush mode, const float red, const bool floating)
{
  return mode == ScalarBrush::Height && floating ? red * 2.0f - 1.0f : red;
}

/** Procedural mask generators using a single packed mesh map. */
bool is_baked_generator(const PaintStackItem &item);
const char *initialize(Material &material, int size);
/** After a successful single-view source transaction, clear resident dirty flags. */
void mark_sources_saved(Image &image);
Image *active_image(const MaterialPaintData &stack);
/** Unlocked canvas with this role on the layer of the active canvas, when a canvas is active. */
Image *channel_image(const MaterialPaintData &stack, StringRef role);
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

/** Layers and groups that artists organize. Groups of mesh maps are only storage. */
bool is_row(const PaintStackItem &item);
enum class MoveLocation { Above, Below, Into };
/**
 * Explain why \a item can't be placed at a location, or return null when it can.
 * Without a target, #MoveLocation::Into is the top and #MoveLocation::Below the bottom of the
 * stack. Moving into a group places the item above its other layers.
 */
const char *move_check(const MaterialPaintData &stack,
                       const PaintStackItem &item,
                       const PaintStackItem *target,
                       MoveLocation location);
/** Move an item with everything it contains. The stack is unchanged when this returns an error. */
const char *move(MaterialPaintData &stack,
                 PaintStackItem &item,
                 const PaintStackItem *target,
                 MoveLocation location);

/** Stage a consistent revision across materials. Memfile undo uses a separate path. */
bool write_with_sources(Main &bmain,
                        ReportList *reports,
                        bool keep_dirty,
                        FunctionRef<bool()> write);
}  // namespace blender::bke::material_paint
