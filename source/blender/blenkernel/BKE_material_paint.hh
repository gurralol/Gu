/* SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include "BLI_function_ref.hh"
#include "BLI_span.hh"
#include "BLI_string_ref.hh"
#include "BLI_vector.hh"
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
/** The whole texture set is protected, not only some layers. */
inline bool set_locked(const MaterialPaintData &stack)
{
  return stack.flags & MATERIAL_PAINT_LOCKED;
}
inline constexpr const char *set_locked_message = "This material is locked. Unlock it first";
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
/** The layer or group that owns the active canvas. */
PaintStackItem *active_row(const MaterialPaintData &stack);
/** The active row and the rows selected with it, bottom to top, without the contents of selected groups. */
Vector<PaintStackItem *> selected_rows(const MaterialPaintData &stack);
void deselect_rows(MaterialPaintData &stack);
/** Some rows are temporarily hidden, see #PAINT_STACK_UI_ISOLATED_OUT. */
bool is_isolated(const MaterialPaintData &stack);
/** Move several rows together and keep their order. Nothing changes if one of them cannot move. */
const char *move(MaterialPaintData &stack,
                 Span<PaintStackItem *> rows,
                 const PaintStackItem *target,
                 MoveLocation location);
const char *move_check(const MaterialPaintData &stack,
                       const PaintStackItem &item,
                       const PaintStackItem *target,
                       MoveLocation location);
/** Move an item with everything it contains. The stack is unchanged when this returns an error. */
const char *move(MaterialPaintData &stack,
                 PaintStackItem &item,
                 const PaintStackItem *target,
                 MoveLocation location);

/**
 * Identify the shape that a mesh map was baked from, without evaluating the object. Covers the
 * stored mesh, its sculpted Multires detail and the named attributes, not the modifiers.
 */
uint64_t surface_hash(const Object &object, Span<StringRef> attributes);

/** Stage a consistent revision across materials. Memfile undo uses a separate path. */
bool write_with_sources(Main &bmain,
                        ReportList *reports,
                        bool keep_dirty,
                        FunctionRef<bool()> write);
}  // namespace blender::bke::material_paint
