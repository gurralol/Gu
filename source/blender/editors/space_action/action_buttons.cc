/* SPDX-FileCopyrightText: 2016 Blender Authors
 *
 * SPDX-License-Identifier: GPL-2.0-or-later */

/** \file
 * \ingroup spaction
 */

#include <cfloat>
#include <cstring>

#include "BLI_listbase.hh"
#include "BLI_string_utf8.hh"

#include "BLT_translation.hh"

#include "DNA_curve_types.h"

#include "BKE_screen.hh"

#include "ED_key_settings.hh"

#include "RNA_access.hh"

#include "UI_interface_layout.hh"
#include "UI_resources.hh"

#include "action_intern.hh" /* own include */

namespace blender {

/* ******************* action editor space & buttons ************** */

/* ******************* general ******************************** */

static bool action_physics_key_panel_poll(const bContext *C, PanelType * /*pt*/)
{
  return !ANIM_selected_keys_of_type(C, BEZT_KEYTYPE_PHYSICS).is_empty();
}

/** A type of key with settings has its own panel, only there while such keys are selected. */
static void action_physics_key_panel_draw(const bContext *C, Panel *panel)
{
  ui::Layout &layout = *panel->layout;
  layout.use_property_split_set(true);
  layout.use_property_decorate_set(false);

  Vector<PointerRNA> keys = ANIM_selected_keys_of_type(C, BEZT_KEYTYPE_PHYSICS);
  if (!keys.is_empty()) {
    /* Changes all selected Physics keys, see #ANIM_physics_keys_edited_together. */
    layout.prop(
        &keys.first(), "physics_strength", ui::ITEM_R_SLIDER, IFACE_("Strength"), ICON_NONE);
  }
}

void action_buttons_register(ARegionType *art)
{
  /* Registered before the panels from Python, so it is at the top. */
  PanelType *physics_key = MEM_new_zeroed<PanelType>("spacetype action panel key");
  STRNCPY_UTF8(physics_key->idname, "ACTION_PT_physics_key");
  STRNCPY_UTF8(physics_key->label, N_("Physics Key"));
  STRNCPY_UTF8(physics_key->category, "Action");
  STRNCPY_UTF8(physics_key->translation_context, BLT_I18NCONTEXT_DEFAULT_BPYRNA);
  physics_key->draw = action_physics_key_panel_draw;
  physics_key->poll = action_physics_key_panel_poll;
  BLI_addtail(&art->paneltypes, physics_key);

#if 0
  PanelType *pt;

  /* TODO: AnimData / Actions List */

  pt = MEM_new_zeroed<PanelType>("spacetype action panel properties");
  STRNCPY_UTF8(pt->idname, "ACTION_PT_properties");
  STRNCPY_UTF8(pt->label, N_("Active F-Curve"));
  STRNCPY_UTF8(pt->translation_context, BLT_I18NCONTEXT_DEFAULT_BPYRNA);
  pt->draw = action_anim_panel_properties;
  pt->poll = action_anim_panel_poll;
  BLI_addtail(&art->paneltypes, pt);

  pt = MEM_new_zeroed<PanelType>("spacetype action panel properties");
  STRNCPY_UTF8(pt->idname, "ACTION_PT_key_properties");
  STRNCPY_UTF8(pt->label, N_("Active Keyframe"));
  STRNCPY_UTF8(pt->translation_context, BLT_I18NCONTEXT_DEFAULT_BPYRNA);
  pt->draw = action_anim_panel_key_properties;
  pt->poll = action_anim_panel_poll;
  BLI_addtail(&art->paneltypes, pt);

  pt = MEM_new_zeroed<PanelType>("spacetype action panel modifiers");
  STRNCPY_UTF8(pt->idname, "ACTION_PT_modifiers");
  STRNCPY_UTF8(pt->label, N_("Modifiers"));
  STRNCPY_UTF8(pt->translation_context, BLT_I18NCONTEXT_DEFAULT_BPYRNA);
  pt->draw = action_anim_panel_modifiers;
  pt->poll = action_anim_panel_poll;
  BLI_addtail(&art->paneltypes, pt);
#endif
}

}  // namespace blender
