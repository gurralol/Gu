/* SPDX-FileCopyrightText: 2026 Blender Authors
 *
 * SPDX-License-Identifier: GPL-2.0-or-later */

/** \file
 * \ingroup wm
 */

#pragma once

#include "GHOST_Types.hh"

namespace blender {
struct ImBuf;

struct WindowArtwork {
  const char *splash;
  int splash_size;
  const char *icon;
  int icon_size;
  GHOST_IconGenerator generator;

  ImBuf *load_icon() const;
};

const WindowArtwork &wm_window_artwork();
}  // namespace blender
