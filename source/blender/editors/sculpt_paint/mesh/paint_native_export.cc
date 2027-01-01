/* SPDX-License-Identifier: GPL-2.0-or-later */

/** Portable, scene-linear channel export with no dependency on shader nodes. */

#include "BKE_context.hh"
#include "BKE_material.hh"
#include "BKE_material_paint_eval.hh"
#include "BKE_report.hh"
#include "BLI_fileops.hh"
#include "BLI_listbase.hh"
#include "BLI_path_utils.hh"
#include "BLI_set.hh"
#include "BLI_uuid.hh"
#include "DNA_image_types.h"
#include "DNA_material_types.h"
#include "DNA_object_types.h"
#include "IMB_imbuf.hh"
#include "IMB_imbuf_types.hh"
#include "RNA_access.hh"
#include "RNA_define.hh"
#include "WM_api.hh"
#include "WM_types.hh"

#include "../paint_intern.hh"

namespace blender {
namespace {

static const char *export_tiles(const MaterialPaintData &stack,
                                const char *folder,
                                const bool directx,
                                const float strength)
{
  Vector<const char *> roles;
  if (const char *error = bke::material_paint::output_roles(stack, roles)) {
    return error;
  }
  roles.append("normal");
  Set<int> numbers;
  bool tiled = false;
  for (const PaintStackItem &item : stack.items) {
    if (item.image && item.image->source == IMA_SRC_TILED) {
      tiled = true;
      for (const ImageTile &tile : item.image->tiles) {
        numbers.add(tile.tile_number);
      }
    }
  }
  if (numbers.is_empty()) {
    numbers.add(1001);
  }
  const int size = stack.resolution;
  for (const int tile : numbers) {
    for (const char *role : roles) {
      std::unique_ptr<ImBuf, decltype(&IMB_freeImBuf)> buffer(
          IMB_allocImBuf(size, size, ImBufFlags::FloatData), IMB_freeImBuf);
      if (!buffer || !buffer->float_data()) {
        return "Cannot allocate export image";
      }
      MutableSpan<float4> pixels(reinterpret_cast<float4 *>(buffer->float_data_for_write()),
                                 int64_t(size) * size);
      const char *channel = directx && STREQ(role, "normal") ? "normal_dx" : role;
      if (const char *error = bke::material_paint::evaluate(
              stack, channel, tile, std::min(size, 128), pixels, strength))
      {
        return error;
      }
      buffer->ftype = IMB_FTYPE_OPENEXR;
      const std::string name = std::string(role) + (tiled ? "." + std::to_string(tile) : "") +
                               ".exr";
      char file[FILE_MAX];
      BLI_path_join(file, sizeof(file), folder, name.c_str());
      if (!IMB_save_image(buffer.get(), file, ImBufFlags::FloatData)) {
        return "Could not write full precision EXR";
      }
    }
  }
  return nullptr;
}

static wmOperatorStatus export_exec(bContext *C, wmOperator *op)
{
  Object *ob = CTX_data_active_object(C);
  Material *material = ob ? BKE_object_material_get(ob, ob->actcol) : nullptr;
  if (!material || !material->native_paint.version || material->native_paint.resolution <= 0 ||
      material->native_paint.resolution > 8192)
  {
    return OPERATOR_CANCELLED;
  }
  char output[FILE_MAX];
  RNA_string_get(op->ptr, "directory", output);
  if (!output[0]) {
    BKE_report(op->reports, RPT_ERROR, "Choose a new absolute directory for paint maps");
    return OPERATOR_CANCELLED;
  }
  BLI_path_slash_rstrip(output);
  if (!BLI_path_is_abs_from_cwd(output) || strlen(output) > FILE_MAX - 140 || BLI_exists(output)) {
    BKE_report(op->reports, RPT_ERROR, "Choose a new absolute directory for paint maps");
    return OPERATOR_CANCELLED;
  }
  char uuid[64];
  BLI_uuid_format(uuid, BLI_uuid_generate_random());
  const std::string stage = std::string(output) + ".pending-" + uuid;
  if (BLI_exists(stage.c_str()) || !BLI_dir_create_recursive(stage.c_str())) {
    BKE_report(op->reports, RPT_ERROR, "Cannot create temporary output directory");
    return OPERATOR_CANCELLED;
  }
  const char *error = export_tiles(material->native_paint,
                                   stage.c_str(),
                                   RNA_boolean_get(op->ptr, "directx"),
                                   RNA_float_get(op->ptr, "normal_strength"));
  if (error || BLI_rename(stage.c_str(), output) != 0) {
    BLI_delete(stage.c_str(), true, true);
    BKE_report(op->reports, RPT_ERROR, error ? error : "Could not publish paint maps");
    return OPERATOR_CANCELLED;
  }
  BKE_reportf(op->reports, RPT_INFO, "Exported paint maps to %s", output);
  return OPERATOR_FINISHED;
}

}  // namespace

void PAINT_OT_native_export(wmOperatorType *ot)
{
  ot->name = "Export Paint Maps";
  ot->idname = "PAINT_OT_native_export";
  ot->description = "Write full-precision premultiplied channel contributions to a new folder";
  ot->invoke = [](bContext *C, wmOperator *op, const wmEvent *) {
    return WM_operator_props_dialog_popup(C, op, 420, "Export Paint Maps", "Export EXR");
  };
  ot->exec = export_exec;
  ot->flag = OPTYPE_INTERNAL;
  RNA_def_string_dir_path(ot->srna, "directory", nullptr, FILE_MAX, "Folder", "New output folder");
  RNA_def_boolean(ot->srna, "directx", false, "DirectX", "Flip the green normal component");
  RNA_def_float(ot->srna, "normal_strength", 4, 0, 128, "Strength", "Height scale", 0, 128);
}

}  // namespace blender
