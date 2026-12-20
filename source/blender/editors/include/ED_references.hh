/* SPDX-FileCopyrightText: 2026 Blender Authors
 *
 * SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

namespace blender {
struct ARegion;
struct Histogram;
struct SpaceReferences;

namespace ed::references {
/** Request samples on the next region draw. The result belongs to the region. */
Histogram *histogram_get(ARegion &region, const SpaceReferences &space);
}
}  // namespace blender
