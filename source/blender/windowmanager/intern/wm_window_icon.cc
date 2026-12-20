/* SPDX-FileCopyrightText: 2026 Blender Authors
 *
 * SPDX-License-Identifier: GPL-2.0-or-later */

/** \file
 * \ingroup wm
 *
 * Theme-specific application artwork.
 * Plasma can prefer the desktop entry icon over the supplied window pixels.
 */

#include <cstdlib>
#include <cstring>

#include "GHOST_Types.hh"

#include "UI_branding.hh"
#include "ED_datafiles.h"
#include "IMB_imbuf.hh"
#include "IMB_imbuf_types.hh"

#include "wm_window_icon.hh"

namespace blender {

ImBuf *WindowArtwork::load_icon() const
{
  return IMB_load_image_from_memory(reinterpret_cast<const uchar *>(icon),
                                    icon_size,
                                    ImBufFlags::ByteData,
                                    "<application icon>");
}

static void wm_ghost_icon_generate(const GHOST_IconGenerator *generator,
                                   GHOST_IWindow * /*window*/,
                                   uint8_t *pixels,
                                   int icon_size)
{
  const size_t buffer_size = size_t(icon_size) * icon_size * 4;
  ImBuf *image = static_cast<const WindowArtwork *>(generator->user_data)->load_icon();
  if (!image) {
    memset(pixels, 0, buffer_size);
    return;
  }
  IMB_scale(image, icon_size, icon_size, IMBScaleFilter::Box, false);
  IMB_flipy(image);
  memcpy(pixels, image->byte_data(), buffer_size);
  IMB_freeImBuf(image);
}

/* Keep the callback data independent of preferences. A backend may request another
 * scale after the theme has changed, or from its event thread. */
const WindowArtwork &wm_window_artwork()
{
  static const bool plasma = std::getenv("KDE_FULL_SESSION") != nullptr;
  static WindowArtwork jelly{datatoc_splash_png,
                             datatoc_splash_png_size,
                             datatoc_gu_icon_png,
                             datatoc_gu_icon_png_size,
                             {wm_ghost_icon_generate,
                              &jelly,
                              plasma ? "blendphys" : nullptr}};
  switch (ui::theme_artwork()) {
#define GU_WINDOW(name, stem, rendered) \
    case ui::Artwork::name: { \
      static WindowArtwork art{ui::datatoc_gu_##stem##_splash_png, \
                               ui::datatoc_gu_##stem##_splash_png_size, \
                               ui::datatoc_gu_##stem##_icon_png, \
                               ui::datatoc_gu_##stem##_icon_png_size, \
                               {wm_ghost_icon_generate, &art, plasma ? "blendphys-" #stem : nullptr}}; \
      return art; \
    }
    GU_THEME_ARTWORK(GU_WINDOW)
#undef GU_WINDOW
    default:
      return jelly;
  }
}

}  // namespace blender
