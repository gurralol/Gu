/* SPDX-FileCopyrightText: 2023 Blender Developers
 *
 * SPDX-License-Identifier: GPL-2.0-or-later */

/** \file
 * \ingroup animrig
 */

#include <cmath>

#include "ANIM_evaluation.hh"
#include "ANIM_layer.hh"

#include "BKE_animsys.hh"
#include "BKE_fcurve.hh"

#include "BLI_map.hh"
#include "BLI_math_rotation_c.hh"
#include "BLI_math_base.hh"
#include "BLI_task.hh"

#include "CLG_log.h"

#include "evaluation_internal.hh"

namespace blender {

static CLG_LogRef LOG = {"anim.evaluation"};

namespace animrig {

using namespace internal;

int layers::euler_order(PointerRNA &ptr)
{
  PropertyRNA *mode = RNA_struct_find_property(&ptr, "rotation_mode");
  return mode ? std::clamp(RNA_property_enum_get(&ptr, mode), 1, 6) : 1;
}

void layers::rotation_to_quat(float r_quat[4], const float values[4], const int euler_order)
{
  if (euler_order) {
    const float angles[3] = {values[0], values[1], values[2]};
    eulO_to_quat(r_quat, angles, euler_order);
  }
  else {
    copy_qt_qt(r_quat, values);
  }
  if (normalize_qt(r_quat) == 0) {
    unit_qt(r_quat);
  }
}

void layers::mix_rotation(const Layer::MixMode mode,
                          float lower[4],
                          const float upper[4],
                          const float rest[4],
                          const int euler_order,
                          const float weight)
{
  float lower_qt[4], upper_qt[4], mixed[4];
  rotation_to_quat(lower_qt, lower, euler_order);
  rotation_to_quat(upper_qt, upper, euler_order);
  if (mode == Layer::MixMode::Add) {
    float rest_qt[4], inverse[4], delta[4], weighted[4];
    const float identity[4] = {1, 0, 0, 0};
    rotation_to_quat(rest_qt, rest, euler_order);
    invert_qt_qt_normalized(inverse, rest_qt);
    mul_qt_qtqt(delta, inverse, upper_qt);
    interp_qt_qtqt(weighted, identity, delta, weight);
    mul_qt_qtqt(mixed, lower_qt, weighted);
  }
  else {
    interp_qt_qtqt(mixed, lower_qt, upper_qt, weight);
  }
  normalize_qt(mixed);
  if (euler_order) {
    const float original[3] = {lower[0], lower[1], lower[2]};
    quat_to_compatible_eulO(lower, original, euler_order, mixed);
  }
  else {
    copy_qt_qt(lower, mixed);
  }
}

/* Complete rotation channels form one local transform. Sparse Euler animation
 * stays component-wise so absent axes keep their underlying values. */
static bool blend_rotation(EvaluationResult &result,
                           const EvaluationResult &sample,
                           const EvaluationResult &reference,
                           const Layer &layer,
                           const PropIdentifier &key,
                           PathResolvedRNA path,
                           const float weight)
{
  const bool euler = RNA_property_subtype(path.prop) == PROP_EULER;
  const int count = euler ? 3 : 4;
  if (RNA_property_array_length(&path.ptr, path.prop) != count) {
    return false;
  }
  float lower[4] = {}, upper[4] = {}, rest[4] = {};
  bool has_lower = false;
  for (int i = 0; i < count; i++) {
    const PropIdentifier axis(key.rna_path, i);
    const auto *channel = sample.lookup_ptr(axis);
    if (!channel) {
      return false;
    }
    const auto *prev = result.lookup_ptr(axis);
    has_lower |= prev != nullptr;
    lower[i] = prev ? prev->value : layers::neutral(path, i);
    upper[i] = channel->value;
    if (const auto *ref = reference.lookup_ptr(axis)) {
      rest[i] = ref->value;
    }
  }
  if (key.array_index != 0) {
    return true;
  }
  if (euler && !has_lower && weight == 1 && layer.mix_mode() == Layer::MixMode::Replace) {
    for (int i = 0; i < count; i++) {
      const auto *channel = sample.lookup_ptr({key.rna_path, i});
      result.store(key.rna_path, i, upper[i], channel->prop_rna);
    }
    return true;
  }
  layers::mix_rotation(
      layer.mix_mode(), lower, upper, rest, euler ? layers::euler_order(path.ptr) : 0, weight);
  for (int i = 0; i < count; i++) {
    const auto *channel = sample.lookup_ptr({key.rna_path, i});
    result.store(key.rna_path, i, lower[i], channel->prop_rna);
  }
  return true;
}

static void blend_layer_results(EvaluationResult &result,
                                const EvaluationResult &sample,
                                const EvaluationResult &reference,
                                const Layer &layer,
                                const IDProperty *meta,
                                const float weight);

/**
 * Apply the result of the animation evaluation to the given data-block.
 *
 * \param flush_to_original: when true, look up the original data-block (assuming the given one is
 * an evaluated copy) and update that too.
 */
void apply_evaluation_result(const EvaluationResult &evaluation_result,
                             PointerRNA &animated_id_ptr,
                             bool flush_to_original);

EvaluationResult evaluate_action(PointerRNA &animated_id_ptr,
                                 Action &action,
                                 const slot_handle_t slot_handle,
                                 const AnimationEvalContext &anim_eval_context)
{
  EvaluationResult result;

  const bool soloing = layers::has_solo(action);
  for (Layer *layer : action.layers()) {
    if (!layers::audible(*layer, soloing)) {
      /* Don't bother evaluating layers without influence. */
      continue;
    }

    const auto *meta = layers::metadata(action, *layer);
    const float weight = layers::weight(meta, *layer, anim_eval_context.eval_time);
    if (weight <= 0.0f) {
      continue;
    }
    AnimationEvalContext local = anim_eval_context;
    local.eval_time = layers::local_time(meta, anim_eval_context.eval_time);
    EvaluationResult layer_result = evaluate_layer(animated_id_ptr, action, *layer, slot_handle, local);
    if (!layer_result) {
      continue;
    }

    if (action.layers().size() == 1 && !meta && weight == 1.0f &&
        layer->mix_mode() == Layer::MixMode::Replace)
    {
      return layer_result;
    }
    EvaluationResult reference;
    if (layer->mix_mode() == Layer::MixMode::Add) {
      AnimationEvalContext ref = anim_eval_context;
      ref.eval_time = layers::number(layers::metadata(action, *layer), "reference", 0.0);
      reference = evaluate_layer(animated_id_ptr, action, *layer, slot_handle, ref);
    }
    blend_layer_results(result, layer_result, reference, *layer, meta, weight);
  }

  return result;
}

void evaluate_and_apply_action(PointerRNA &animated_id_ptr,
                               Action &action,
                               const slot_handle_t slot_handle,
                               const AnimationEvalContext &anim_eval_context,
                               const bool flush_to_original)
{
  EvaluationResult evaluation_result = evaluate_action(
      animated_id_ptr, action, slot_handle, anim_eval_context);
  if (!evaluation_result) {
    return;
  }

  apply_evaluation_result(evaluation_result, animated_id_ptr, flush_to_original);
}

/* Copy of the same-named function in anim_sys.cc, with the check on action groups removed. */
static bool is_fcurve_evaluatable(const FCurve *fcu)
{
  if (fcu->rna_path().is_empty()) {
    return false;
  }

  /* Not checking for FCURVE_DISABLED here, because those FCurves may still be evaluatable for
   * other users of the same slot. See #135666. This is safe to do since this function isn't called
   * for drivers. */
  if (fcu->flag & FCURVE_MUTED) {
    return false;
  }
  if (BKE_fcurve_is_empty(fcu)) {
    return false;
  }
  return true;
}

/* Copy of the same-named function in anim_sys.cc, but with the special handling for NLA strips
 * removed. */
static void animsys_construct_orig_pointer_rna(const PointerRNA *ptr, PointerRNA *ptr_orig)
{
  *ptr_orig = *ptr;
  /* Original note from anim_sys.cc:
   * -----------
   * NOTE: nlastrip_evaluate_controls() creates PointerRNA with ID of nullptr. Technically, this is
   * not a valid pointer, but there are exceptions in various places of this file which handles
   * such pointers.
   * We do special trickery here as well, to quickly go from evaluated to original NlaStrip.
   * -----------
   * And this is all not ported to the new layered animation system. */
  BLI_assert_msg(ptr->owner_id, "NLA support was not ported to the layered animation system");
  ptr_orig->owner_id = ptr_orig->owner_id->orig_id;
  ptr_orig->data = ptr_orig->owner_id;
}

/* Copy of the same-named function in anim_sys.cc. */
static void animsys_write_orig_anim_rna(PointerRNA *ptr,
                                        const ParsedRNAPathRef rna_path,
                                        const int array_index,
                                        const float value)
{
  PointerRNA ptr_orig;
  animsys_construct_orig_pointer_rna(ptr, &ptr_orig);

  PathResolvedRNA orig_anim_rna;
  /* TODO(sergey): Should be possible to cache resolved path in dependency graph somehow. */
  if (BKE_animsys_rna_path_resolve(&ptr_orig, rna_path, array_index, &orig_anim_rna)) {
    BKE_animsys_write_to_rna_path(&orig_anim_rna, value);
  }
}

static EvaluationResult evaluate_keyframe_data(PointerRNA &animated_id_ptr,
                                               StripKeyframeData &strip_data,
                                               const slot_handle_t slot_handle,
                                               const AnimationEvalContext &offset_eval_context)
{
  Channelbag *channelbag_for_slot = strip_data.channelbag_for_slot(slot_handle);
  if (!channelbag_for_slot) {
    return {};
  }

  Span<FCurve *> fcurves = channelbag_for_slot->fcurves();
  /* Stores true for FCurves with successfully resolved RNA paths. */
  Array<bool> valid(fcurves.size(), false);
  Array<float> results(fcurves.size());
  Array<PathResolvedRNA> resolved_rna(fcurves.size());

  /* RNA path resolution may access data for writing and is not safe to parallelize here. */
  for (const int i : fcurves.index_range()) {
    FCurve *fcu = fcurves[i];
    if (!is_fcurve_evaluatable(fcu)) {
      continue;
    }

    PathResolvedRNA &anim_rna = resolved_rna[i];
    if (!BKE_animsys_rna_path_resolve(
            &animated_id_ptr, fcu->rna_path_parsed(), fcu->array_index, &anim_rna))
    {
      continue;
    }

    valid[i] = true;
  }

  threading::parallel_for(fcurves.index_range(), 512, [&](const IndexRange range) {
    for (const int i : range) {
      if (!valid[i]) {
        continue;
      }

      FCurve *fcu = fcurves[i];
      BLI_assert(fcu->driver == nullptr);
      /* Not using calculate_fcurve because FCurves of channelbags are not drivers. */
      results[i] = evaluate_fcurve(fcu, offset_eval_context.eval_time);
    }
  });

  EvaluationResult evaluation_result;
  evaluation_result.reserve(fcurves.size());
  for (const int i : fcurves.index_range()) {
    if (!valid[i]) {
      continue;
    }
    /* This part is not threadsafe. */
    evaluation_result.store(fcurves[i]->rna_path_parsed(),
                            fcurves[i]->array_index,
                            results[i],
                            std::move(resolved_rna[i]));
  }

  return evaluation_result;
}

void apply_evaluation_result(const EvaluationResult &evaluation_result,
                             PointerRNA &animated_id_ptr,
                             const bool flush_to_original)
{
  for (const auto &channel_result : evaluation_result.items()) {
    const PropIdentifier &prop_ident = channel_result.key;
    const AnimatedProperty &anim_prop = channel_result.value;
    const float animated_value = anim_prop.value;
    PathResolvedRNA anim_rna = anim_prop.prop_rna;

    BKE_animsys_write_to_rna_path(&anim_rna, animated_value);

    if (flush_to_original) {
      /* Convert the StringRef to a `const char *`, as the rest of the RNA path handling code in
       * BKE still uses `char *` instead of `StringRef`. */
      animsys_write_orig_anim_rna(
          &animated_id_ptr, prop_ident.rna_path, prop_ident.array_index, animated_value);
    }
  }
}

static EvaluationResult evaluate_strip(PointerRNA &animated_id_ptr,
                                       Action &owning_action,
                                       Strip &strip,
                                       const slot_handle_t slot_handle,
                                       const AnimationEvalContext &anim_eval_context)
{
  AnimationEvalContext offset_eval_context = anim_eval_context;
  /* Positive offset means the entire strip is pushed "to the right", so
   * evaluation needs to happen further "to the left". */
  offset_eval_context.eval_time -= strip.frame_offset;

  switch (strip.type()) {
    case Strip::Type::Keyframe: {
      StripKeyframeData &strip_data = strip.data<StripKeyframeData>(owning_action);
      return evaluate_keyframe_data(animated_id_ptr, strip_data, slot_handle, offset_eval_context);
    }
  }

  return {};
}

static void blend_layer_results(EvaluationResult &result,
                                const EvaluationResult &sample,
                                const EvaluationResult &reference,
                                const Layer &layer,
                                const IDProperty *meta,
                                const float weight)
{
  for (const auto &item : sample.items()) {
    const PropIdentifier &key = item.key;
    const auto &path = item.value.prop_rna;
    const float influence = weight * layers::mask(meta, path.ptr, path.prop);
    if (influence <= 0) {
      continue;
    }
    const PropertySubType subtype = RNA_property_subtype(path.prop);
    if (ELEM(subtype, PROP_EULER, PROP_QUATERNION) &&
        layer.mix_mode() != Layer::MixMode::Multiply &&
        blend_rotation(result, sample, reference, layer, key, path, influence))
    {
      continue;
    }
    const auto *previous = result.lookup_ptr(key);
    const float lower = previous ? previous->value : layers::neutral(path, key.array_index);
    const float value = item.value.value;
    float mixed = lower;
    if (RNA_property_type(path.prop) != PROP_FLOAT) {
      /* Booleans, enums and integers switch at half influence. */
      if (layer.mix_mode() == Layer::MixMode::Replace && influence >= 0.5f) {
        mixed = value;
      }
    }
    else if (layer.mix_mode() == Layer::MixMode::Replace) {
      mixed = subtype == PROP_EULER && previous ?
                  lower + influence * std::remainder(value - lower, 2.0f * float(M_PI)) :
                  std::lerp(lower, value, influence);
    }
    else if (layer.mix_mode() == Layer::MixMode::Add) {
      if (const auto *ref = reference.lookup_ptr(key)) {
        const bool scale = ELEM(StringRef(RNA_property_identifier(path.prop)), "scale", "delta_scale");
        if (scale && std::abs(ref->value) > 1e-8f) {
          mixed = lower * std::lerp(1.0f, value / ref->value, influence);
        }
        else {
          const float delta = value - ref->value;
          mixed = lower + influence * (subtype == PROP_EULER ?
                                            std::remainder(delta, 2.0f * float(M_PI)) : delta);
        }
      }
    }
    else if (layer.mix_mode() == Layer::MixMode::Multiply && !RNA_property_array_check(path.prop)) {
      mixed = lower * std::lerp(1.0f, value, influence);
    }
    result.store(key.rna_path, key.array_index, mixed, path);
  }
}

namespace internal {

EvaluationResult evaluate_layer(PointerRNA &animated_id_ptr,
                                Action &owning_action,
                                Layer &layer,
                                const slot_handle_t slot_handle,
                                const AnimationEvalContext &anim_eval_context)
{
  /* TODO: implement cross-blending between overlapping strips. For now, this is not supported.
   * Instead, the first strong result is taken (see below), and if that is not available, the last
   * weak result will be used.
   *
   * Weak result: obtained from evaluating the final frame of the strip.
   * Strong result: any result that is not a weak result. */
  EvaluationResult last_weak_result;

  for (Strip *strip : layer.strips()) {
    if (!strip->contains_frame(anim_eval_context.eval_time)) {
      continue;
    }

    /* Cannot use const here because the std::move would not work otherwise. */
    EvaluationResult strip_result = evaluate_strip(
        animated_id_ptr, owning_action, *strip, slot_handle, anim_eval_context);
    if (!strip_result) {
      continue;
    }

    const bool is_weak_result = strip->is_last_frame(anim_eval_context.eval_time);
    if (is_weak_result) {
      /* Keep going until a strong result is found. */
      last_weak_result = std::move(strip_result);
      continue;
    }

    /* Found a strong result, just return it. */
    return strip_result;
  }

  return last_weak_result;
}

}  // namespace internal

}  // namespace animrig
}  // namespace blender
