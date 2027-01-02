/* SPDX-FileCopyrightText: 2009 Blender Authors
 *
 * SPDX-License-Identifier: GPL-2.0-or-later */

/** \file
 * \ingroup RNA
 */

#include <cstdlib>
#include <cstring>
#include <ctime>

#include "RNA_define.hh"

#include "rna_internal.hh" /* own include */

#ifdef RNA_RUNTIME

#  include "BKE_action.hh"
#  include "BKE_report.hh"

#  include "ANIM_action.hh"

#  include "BLI_hash.hh"
#  include "BLI_hash_mm3.hh"

#  include "DNA_anim_types.h"
#  include "DNA_curve_types.h"

#  include "DNA_object_types.h"

#  include "WM_api.hh"

namespace blender {

static void rna_Action_flip_with_pose(bAction *act, ReportList *reports, Object *ob)
{
  if (ob->type != OB_ARMATURE) {
    BKE_report(reports, RPT_ERROR, "Only armature objects are supported");
    return;
  }
  BKE_action_flip_with_pose(act, {ob});

  /* Only for redraw. */
  WM_main_add_notifier(NC_ANIMATION | ND_KEYFRAME | NA_EDITED, nullptr);
}

static int rna_Action_physics_keys_hash(bAction *act)
{
  const Vector<FCurve *> fcurves = animrig::legacy::fcurves_all(act);
  const bool has_physics = std::any_of(fcurves.begin(), fcurves.end(), [](const FCurve *fcu) {
    return fcu->physics_offsets ||
           (fcu->bezt && std::any_of(fcu->bezt, fcu->bezt + fcu->totvert, [](const auto &bezt) {
              return BEZKEYTYPE(&bezt) == BEZT_KEYTYPE_PHYSICS;
            }));
  });
  if (!has_physics) {
    return 0;
  }

  /* Only what changes the motion, so that selecting keys does not. */
  uint32_t hash = 1;
  for (const FCurve *fcu : fcurves) {
    const StringRefNull path = fcu->rna_path();
    hash = BLI_hash_mm3(reinterpret_cast<const uchar *>(path.c_str()), path.size(), hash);
    const int settings[3] = {
        fcu->array_index, int(fcu->flag & (FCURVE_MUTED | FCURVE_DISABLED)), int(fcu->totvert)};
    hash = BLI_hash_mm3(reinterpret_cast<const uchar *>(settings), sizeof(settings), hash);
    if (!fcu->bezt) {
      continue;
    }
    for (const int i : IndexRange(fcu->totvert)) {
      const BezTriple &bezt = fcu->bezt[i];
      hash = BLI_hash_mm3(reinterpret_cast<const uchar *>(bezt.vec), sizeof(bezt.vec), hash);
      const float values[5] = {
          bezt.weight, bezt.back, bezt.amplitude, bezt.period, float(bezt.easing)};
      hash = BLI_hash_mm3(reinterpret_cast<const uchar *>(values), sizeof(values), hash);
      const int types[2] = {int(bezt.ipo), int(bezt.hide)};
      hash = BLI_hash_mm3(reinterpret_cast<const uchar *>(types), sizeof(types), hash);
    }
  }
  return std::max(int(hash & 0x7fffffff), 1);
}

}  // namespace blender

#else

namespace blender {

void RNA_api_action(StructRNA *srna)
{
  FunctionRNA *func;
  PropertyRNA *parm;

  func = RNA_def_function(srna, "flip_with_pose", "rna_Action_flip_with_pose");
  RNA_def_function_ui_description(func, "Flip the action around the X axis using a pose");
  RNA_def_function_flag(func, FUNC_USE_REPORTS);

  parm = RNA_def_pointer(
      func, "object", "Object", "", "The reference armature object to use when flipping");
  RNA_def_parameter_flags(parm, PROP_NEVER_NULL, PARM_REQUIRED);

  func = RNA_def_function(srna, "physics_keys_hash", "rna_Action_physics_keys_hash");
  RNA_def_function_ui_description(func,
                                  "A number that changes when the keys do, or zero when there is "
                                  "nothing to do for Physics keys");
  parm = RNA_def_int(func, "hash", 0, 0, INT_MAX, "Hash", "", 0, INT_MAX);
  RNA_def_function_return(func, parm);
}

}  // namespace blender

#endif
