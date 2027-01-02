/* SPDX-FileCopyrightText: 2027 Blender Authors
 *
 * SPDX-License-Identifier: GPL-2.0-or-later */

/** \file
 * \ingroup edanimation
 */

#include "BLI_listbase.hh"
#include "BLI_set.hh"
#include "BLI_string_ref.hh"

#include "DNA_action_types.h"
#include "DNA_anim_types.h"
#include "DNA_space_types.h"

#include "BKE_context.hh"

#include "RNA_access.hh"
#include "RNA_prototypes.hh"

#include "ANIM_action.hh"

#include "ED_anim_api.hh"
#include "ED_key_settings.hh"

namespace blender {

Vector<PointerRNA> ANIM_selected_keys_of_type(const bContext *C,
                                              const eBezTriple_KeyframeType type)
{
  Vector<PointerRNA> keys;
  bAnimContext ac;
  if (!ANIM_animdata_get_context(C, &ac) || !ELEM(ac.spacetype, SPACE_ACTION, SPACE_GRAPH) ||
      ELEM(ac.datatype, ANIMCONT_GPENCIL, ANIMCONT_MASK))
  {
    return keys;
  }

  ListBaseT<bAnimListElem> anim_data = {nullptr, nullptr};
  eAnimFilter_Flags filter = ANIMFILTER_DATA_VISIBLE | ANIMFILTER_FOREDIT | ANIMFILTER_NODUPLIS |
                             ANIMFILTER_FCURVESONLY;
  filter |= (ac.spacetype == SPACE_GRAPH) ? ANIMFILTER_CURVE_VISIBLE : ANIMFILTER_LIST_VISIBLE;
  ANIM_animdata_filter(&ac, &anim_data, filter, ac.data, ac.datatype);
  for (bAnimListElem &ale : anim_data) {
    FCurve *fcu = static_cast<FCurve *>(ale.key_data);
    if (!ELEM(ale.type, ANIMTYPE_FCURVE, ANIMTYPE_NLACURVE) || !fcu || !fcu->bezt) {
      continue;
    }
    for (BezTriple &bezt : MutableSpan(fcu->bezt, fcu->totvert)) {
      if ((bezt.f2 & SELECT) && BEZKEYTYPE(&bezt) == type) {
        keys.append(RNA_pointer_create_discrete(ale.fcurve_owner_id, RNA_Keyframe, &bezt));
      }
    }
  }
  ANIM_animdata_freelist(&anim_data);
  return keys;
}

/** The part of the path before the property, which is the same for all curves of a bone. */
static StringRef path_owner(const FCurve &fcu)
{
  const StringRef path = fcu.rna_path();
  const int64_t dot = path.rfind('.');
  return dot == StringRef::not_found ? StringRef() : path.substr(0, dot);
}

static bool contains_key(const FCurve &fcu, const BezTriple *bezt)
{
  return fcu.bezt && bezt >= fcu.bezt && bezt < fcu.bezt + fcu.totvert;
}

Vector<PointerRNA> ANIM_physics_keys_edited_together(const bContext *C, const PointerRNA &key)
{
  Vector<PointerRNA> keys;
  Set<const void *> added;
  auto add = [&](ID *owner_id, BezTriple *bezt) {
    if (BEZKEYTYPE(bezt) == BEZT_KEYTYPE_PHYSICS && added.add(bezt)) {
      keys.append(RNA_pointer_create_discrete(owner_id, RNA_Keyframe, bezt));
    }
  };
  add(key.owner_id, static_cast<BezTriple *>(key.data));
  for (const PointerRNA &selected :
           ANIM_selected_keys_of_type(C, BEZT_KEYTYPE_PHYSICS)) {
    add(selected.owner_id, static_cast<BezTriple *>(selected.data));
  }

  /* One strength belongs to the whole bone, so keep its other curves the same. */
  const Vector<PointerRNA> chosen = keys;
  for (const PointerRNA &ptr : chosen) {
    if (!ptr.owner_id || GS(ptr.owner_id->name) != ID_AC) {
      continue;
    }
    const BezTriple *bezt = static_cast<const BezTriple *>(ptr.data);
    animrig::Action &action = reinterpret_cast<bAction *>(ptr.owner_id)->wrap();
    for (animrig::StripKeyframeData *strip_data : action.strip_keyframe_data()) {
      for (animrig::Channelbag *bag : strip_data->channelbags()) {
        const FCurve *edited = nullptr;
        for (const FCurve *fcu : bag->fcurves()) {
          if (contains_key(*fcu, bezt)) {
            edited = fcu;
            break;
          }
        }
        if (!edited) {
          continue;
        }
        for (FCurve *fcu : bag->fcurves()) {
          if (!fcu->bezt || path_owner(*fcu) != path_owner(*edited)) {
            continue;
          }
          for (BezTriple &other : MutableSpan(fcu->bezt, fcu->totvert)) {
            if (roundf(other.vec[1][0]) == roundf(bezt->vec[1][0])) {
              add(ptr.owner_id, &other);
            }
          }
        }
      }
    }
  }
  return keys;
}

}  // namespace blender
