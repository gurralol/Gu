/* SPDX-FileCopyrightText: 2027 Blender Authors
 *
 * SPDX-License-Identifier: GPL-2.0-or-later */

/** \file
 * \ingroup editors
 *
 * Settings of keyframes that depend on their type, edited on all selected keys at once.
 */

#pragma once

#include "BLI_vector.hh"

#include "DNA_curve_enums.h"

#include "RNA_types.hh"

namespace blender {

struct bContext;

/**
 * Selected keyframes of one type in the animation editor of the context, as `RNA_Keyframe`, also
 * from collapsed channels.
 */
Vector<PointerRNA> ANIM_selected_keys_of_type(const bContext *C, eBezTriple_KeyframeType type);
/**
 * The Physics keys that share their strength with \a key: all selected ones, and the keys on the
 * same frame on the other curves of the same bones.
 */
Vector<PointerRNA> ANIM_physics_keys_edited_together(const bContext *C, const PointerRNA &key);

}  // namespace blender
