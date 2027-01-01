/* SPDX-License-Identifier: GPL-2.0-or-later */

#include "BKE_context.hh"
#include "BKE_global.hh"
#include "BKE_image.hh"
#include "BKE_lib_id.hh"
#include "BKE_material.hh"
#include "BKE_material_paint_eval.hh"
#include "BKE_report.hh"
#include "DNA_image_types.h"
#include "DNA_material_types.h"
#include "DNA_object_types.h"
#include "IMB_imbuf_types.hh"
#include "IMB_partial_update.hh"
#include "MEM_guardedalloc.h"
#include "RNA_access.hh"
#include "RNA_define.hh"
#include "WM_api.hh"
#include "WM_types.hh"

#include "../paint_intern.hh"

namespace blender {
namespace {

struct NativeJob {
  Main *main;
  uint32_t material_uid;
  std::shared_ptr<bke::material_paint::Snapshot> snapshot;
  Vector<std::shared_ptr<bke::material_paint::Snapshot>> live;
  std::string output;
  int2 focus;
  bool color;
  bool finished = false;
};

static void compute(void *data, wmJobWorkerStatus *status)
{
  NativeJob &job = *static_cast<NativeJob *>(data);
  for (auto &channel : job.live) {
    if (!bke::material_paint::render_snapshot(*channel, job.focus, [&]() { return status->stop; })) {
      return;
    }
  }
  job.finished = !job.live.is_empty() || bke::material_paint::render_snapshot(
      *job.snapshot, job.focus, [&]() { return status->stop; });
}

static void publish(void *data)
{
  NativeJob &job = *static_cast<NativeJob *>(data);
  if (!job.finished || G_MAIN != job.main ||
      (job.live.is_empty() && BKE_libblock_find_name(job.main, ID_IM, job.output.c_str())))
  {
    return;
  }
  ID *id = BKE_libblock_find_session_uid(job.main, ID_MA, job.material_uid);
  if (!id) {
    return;
  }
  if (!job.live.is_empty()) {
    if (bke::material_paint::publish_live(*id_cast<Material *>(id), job.live)) {
      WM_main_add_notifier(NC_MATERIAL | ND_SHADING, id);
    }
    return;
  }
  const MaterialPaintData &stack = id_cast<Material *>(id)->native_paint;
  if (!bke::material_paint::snapshot_current(*job.snapshot, stack)) {
    return;
  }
  const int size = stack.resolution;
  const float clear[4] = {};
  Image *image = BKE_image_add_generated(job.main,
                                         size,
                                         size,
                                         job.output.c_str(),
                                         32,
                                         true,
                                         IMA_GENTYPE_BLANK,
                                         clear,
                                         false,
                                         !job.color,
                                         false);
  if (!image) {
    return;
  }
  ImBuf *buffer = BKE_image_acquire_ibuf(image, nullptr, nullptr);
  if (!buffer || !buffer->float_data()) {
    BKE_image_release_ibuf(image, buffer, nullptr);
    BKE_id_free(job.main, image);
    return;
  }
  const Span<float4> output = bke::material_paint::snapshot_pixels(*job.snapshot);
  memcpy(buffer->float_data_for_write(), output.data(), output.size_in_bytes());
  IMB_partial_update_mark_full(buffer);
  BKE_image_release_ibuf(image, buffer, nullptr);
  id_us_min(&image->id);
  WM_main_add_notifier(NC_IMAGE | NA_EDITED, image);
}

static wmOperatorStatus native_schedule_exec(bContext *C, wmOperator *op)
{
  wmWindowManager *wm = CTX_wm_manager(C);
  Main *main = CTX_data_main(C);
  if (RNA_boolean_get(op->ptr, "cancel")) {
    WM_jobs_kill_type(wm, nullptr, WM_JOB_TYPE_MATERIAL_PAINT);
    return OPERATOR_FINISHED;
  }
  Object *ob = CTX_data_active_object(C);
  Material *material = ob ? BKE_object_material_get(ob, ob->actcol) : nullptr;
  if (!material || !material->native_paint.version || G.background) {
    BKE_report(op->reports, RPT_ERROR, "Use synchronous evaluation without a window");
    return OPERATOR_CANCELLED;
  }
  const std::string name = RNA_string_get(op->ptr, "output");
  const std::string role = RNA_string_get(op->ptr, "channel");
  const bool live = RNA_boolean_get(op->ptr, "live");
  if (!live && (name.empty() || BKE_libblock_find_name(main, ID_IM, name.c_str()))) {
    BKE_report(op->reports, RPT_ERROR, "Choose an unused preview name");
    return OPERATOR_CANCELLED;
  }
  /* Limit the whole queue to one request. Join the superseded worker before allocating
   * its successor so their snapshots cannot overlap. */
  WM_jobs_kill_type(wm, nullptr, WM_JOB_TYPE_MATERIAL_PAINT);
  const int tile = RNA_int_get(op->ptr, "tile");
  const int64_t budget = int64_t(RNA_int_get(op->ptr, "budget")) * 1024 * 1024;
  std::shared_ptr<bke::material_paint::Snapshot> snapshot;
  Vector<std::shared_ptr<bke::material_paint::Snapshot>> channels;
  const char *error = live ?
                          bke::material_paint::snapshot_live(*material, tile, budget, channels) :
                          bke::material_paint::snapshot_create(
                              material->native_paint, role, tile, budget, snapshot);
  if (error) {
    BKE_report(op->reports, RPT_ERROR, error);
    return OPERATOR_CANCELLED;
  }
  NativeJob *data = MEM_new<NativeJob>(__func__);
  data->main = main;
  data->material_uid = material->id.session_uid;
  data->snapshot = std::move(snapshot);
  data->live = std::move(channels);
  data->output = name;
  data->color = bke::material_paint::color_channel(role);
  data->focus = int2(RNA_int_get(op->ptr, "x"), RNA_int_get(op->ptr, "y"));
  wmJob *job = WM_jobs_get(wm,
                           CTX_wm_window(C),
                           main,
                           "Paint Preview",
                           WM_JOB_BACKGROUND,
                           WM_JOB_TYPE_MATERIAL_PAINT);
  WM_jobs_customdata_set(job, data, [](void *ptr) { MEM_delete(static_cast<NativeJob *>(ptr)); });
  WM_jobs_timer(job, 0.02, 0, 0);
  WM_jobs_callbacks_ex(job, compute, nullptr, nullptr, nullptr, publish, nullptr);
  WM_jobs_start(wm, job);
  return OPERATOR_FINISHED;
}

}  // namespace

void PAINT_OT_native_schedule(wmOperatorType *ot)
{
  ot->name = "Schedule Paint Preview";
  ot->idname = "PAINT_OT_native_schedule";
  ot->description = "Render an immutable paint snapshot into a new disposable image";
  ot->exec = native_schedule_exec;
  ot->flag = OPTYPE_INTERNAL;
  RNA_def_boolean(ot->srna, "live", false, "Live", "Refresh all live shader outputs on this tile");
  RNA_def_string(ot->srna, "output", "Preview", 63, "Output", "New preview name");
  RNA_def_string(ot->srna, "channel", "color", 32, "Channel", "Channel role");
  RNA_def_int(ot->srna, "tile", 1001, 1001, 2000, "Tile", "Source UDIM", 1001, 2000);
  RNA_def_int(ot->srna, "budget", 512, 1, 4096, "Budget", "Pixel memory in MiB", 1, 4096);
  RNA_def_int(ot->srna, "x", 0, 0, 8192, "X", "Visible pixel X", 0, 8192);
  RNA_def_int(ot->srna, "y", 0, 0, 8192, "Y", "Visible pixel Y", 0, 8192);
  RNA_def_boolean(ot->srna, "cancel", false, "Cancel", "Stop pending evaluation");
  native_forget_options(ot);
}

}  // namespace blender
