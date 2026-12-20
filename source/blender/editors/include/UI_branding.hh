/* SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

#include "BLI_path_utils.hh"
#include "BLI_utildefines.hh"
#include "DNA_theme_types.h"
#include "DNA_userdef_types.h"

namespace blender::ui {

/* Preset basename, embedded data stem, use rendered mark in the menu. */
#define GU_THEME_ARTWORK(X) \
  X(Midnight, midnight, false) \
  X(Sorbet, sorbet, false) \
  X(OLED, oled, true) \
  X(Darker, darker, true) \
  X(Dark, dark, true) \
  X(Gray, gray, true) \
  X(Light_Gray, light_gray, true) \
  X(Bright, bright, true)

extern "C" {
#define GU_DECLARE(name, stem, rendered) \
  extern int datatoc_gu_##stem##_splash_png_size; \
  extern const char datatoc_gu_##stem##_splash_png[]; \
  extern int datatoc_gu_##stem##_icon_png_size; \
  extern const char datatoc_gu_##stem##_icon_png[];
GU_THEME_ARTWORK(GU_DECLARE)
#undef GU_DECLARE
}

enum class Artwork {
  Default,
#define GU_ENUM(name, stem, rendered) name,
  GU_THEME_ARTWORK(GU_ENUM)
#undef GU_ENUM
};

/* Preset paths survive preference saves, but the installation directory may change. */
inline Artwork theme_artwork()
{
  if (const bTheme *theme = U.themes.first()) {
    const char *preset = BLI_path_basename(theme->filepath);
#define GU_MATCH(name, stem, rendered) \
    if (STREQ(preset, "Gu_" #name ".xml")) { \
      return Artwork::name; \
    }
    GU_THEME_ARTWORK(GU_MATCH)
#undef GU_MATCH
  }
  return Artwork::Default;
}

}  // namespace blender::ui
