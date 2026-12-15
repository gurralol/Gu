/* SPDX-FileCopyrightText: 2026 Blender Authors
 *
 * SPDX-License-Identifier: GPL-2.0-or-later */

#pragma once

namespace blender {
struct Main;
struct ID;
struct PointerRNA;

void rna_physics_remove_animation(Main *bmain, ID *id, PointerRNA *ptr);
}  // namespace blender
