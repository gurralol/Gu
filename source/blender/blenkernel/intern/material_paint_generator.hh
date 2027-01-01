/* SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include "BLI_string_ref.hh"
#include "DNA_material_types.h"

namespace blender::bke::material_paint::generator {

enum class Kind {
  None,
  Noise,
  Scratch,
  Skin,
  Pores,
  Veins,
  Ridges,
  Weave,
  Wood,
  Chips,
  Expose,
  Oxide,
  Seam,
  Highlight,
};

inline Kind kind(const PaintStackItem &item)
{
  if (item.kind == PAINT_STACK_EFFECT) {
    const StringRef role(item.role);
    if (role == "MASK.CHIPS") {
      return Kind::Chips;
    }
    if (role == "MASK.EXPOSE") {
      return Kind::Expose;
    }
    if (role == "MASK.OXIDE") {
      return Kind::Oxide;
    }
    if (role == "MASK.SEAM") {
      return Kind::Seam;
    }
    if (role == "MASK.HIGHLIGHT") {
      return Kind::Highlight;
    }
    if (role == "MASK.NOISE") {
      return Kind::Noise;
    }
    if (role == "MASK.SCRATCH") {
      return Kind::Scratch;
    }
    if (role == "MASK.SKIN") {
      return Kind::Skin;
    }
    if (role == "MASK.PORES") {
      return Kind::Pores;
    }
    if (role == "MASK.VEINS") {
      return Kind::Veins;
    }
    if (role == "MASK.RIDGES") {
      return Kind::Ridges;
    }
    if (role == "MASK.WEAVE") {
      return Kind::Weave;
    }
    if (role == "MASK.WOOD") {
      return Kind::Wood;
    }
  }
  return Kind::None;
}

}  // namespace blender::bke::material_paint::generator
