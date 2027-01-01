/* SPDX-License-Identifier: GPL-2.0-or-later */

#include "BKE_context.hh"
#include "BKE_image.hh"
#include "BKE_lib_id.hh"
#include "BKE_material.hh"
#include "BKE_material_paint.hh"
#include "BKE_material_paint_eval.hh"
#include "BKE_report.hh"

#include "BLI_listbase.hh"
#include "BLI_path_utils.hh"
#include "BLI_set.hh"

#include "DNA_image_types.h"
#include "DNA_material_types.h"
#include "DNA_object_types.h"
#include "DNA_packedFile_types.h"
#include "IMB_imbuf.hh"
#include "IMB_imbuf_types.hh"
#include "RNA_access.hh"
#include "RNA_define.hh"
#include "WM_api.hh"
#include "WM_types.hh"

#include "../paint_intern.hh"

namespace blender {

/** Check persisted bytes independently of the active editor, decoded cache and visibility.
 * Decoding one tile at a time avoids replacing or evicting an in-progress paint buffer. */
static wmOperatorStatus native_check_sources_exec(bContext *C, wmOperator *op)
{
  Object *ob = CTX_data_active_object(C);
  const int uid = RNA_int_get(op->ptr, "material_uid");
  Material *material = uid ? id_cast<Material *>(BKE_libblock_find_session_uid(CTX_data_main(C), ID_MA, uid)) :
                             (ob ? BKE_object_material_get(ob, ob->actcol) : nullptr);
  if (!material || !material->native_paint.version) {
    return OPERATOR_CANCELLED;
  }
  const MaterialPaintData &stack = material->native_paint;
  if (const char *error = bke::material_paint::validate(stack)) {
    BKE_report(op->reports, RPT_ERROR, error);
    return OPERATOR_CANCELLED;
  }

  Set<Image *> sources;
  int tiles = 0;
  int external = 0;
  int dirty = 0;
  bool ok = true;
  ImageUser user{};
  BKE_imageuser_default(&user);
  for (const PaintStackItem &item : stack.items) {
    Image *image = item.image;
    if (!image || !sources.add(image)) {
      continue;
    }
    const char *name = image->id.name + 2;
    if (image->tiles.is_empty() || BKE_image_is_multiview(image) ||
        !ELEM(image->source, IMA_SRC_FILE, IMA_SRC_GENERATED, IMA_SRC_TILED))
    {
      BKE_reportf(op->reports, RPT_ERROR, "Unsupported paint source '%s'", name);
      ok = false;
      continue;
    }
    dirty += BKE_image_is_dirty(image);
    for (const ImageTile &tile : image->tiles) {
      user.tile = tile.tile_number;
      const ImagePackedFile *stored = nullptr;
      bool duplicate = false;
      for (const ImagePackedFile &file : image->packedfiles) {
        if (file.tile_number == user.tile && file.view == 0) {
          duplicate |= stored != nullptr;
          stored = &file;
        }
      }
      ImBuf *buffer = nullptr;
      if (stored) {
        const PackedFile *pack = stored->packedfile;
        if (!duplicate && pack && pack->data && pack->size > 0) {
          buffer = IMB_load_image_from_memory(static_cast<const uchar *>(pack->data),
                                              pack->size,
                                              ImBufFlags::ByteData,
                                              name);
        }
      }
      else {
        char path[FILE_MAX];
        BKE_image_user_file_path(&user, image, path);
        if (path[0] && image->source != IMA_SRC_GENERATED) {
          buffer = IMB_load_image_from_filepath(path, ImBufFlags::ByteData);
        }
        external++;
      }
      if (!buffer || (!buffer->byte_data() && !buffer->float_data())) {
        BKE_reportf(op->reports,
                    RPT_ERROR,
                    stored ? "Cannot decode packed paint image '%s', tile %d" :
                             "Missing or unreadable external paint image '%s', tile %d",
                    name,
                    user.tile);
        ok = false;
      }
      else if (!ELEM(StringRef(item.role), "UV_TEXTURE", "PATTERN_IMAGE", "PATTERN_REFERENCE", "OUTPUT_IMAGE") &&
               (buffer->x != stack.resolution || buffer->y != stack.resolution))
      {
        BKE_reportf(op->reports, RPT_ERROR, "Wrong dimensions for '%s', tile %d", name, user.tile);
        ok = false;
      }
      IMB_freeImBuf(buffer);
      tiles++;
    }
  }
  if (!ok) {
    return OPERATOR_CANCELLED;
  }
  BKE_reportf(op->reports,
              dirty || external ? RPT_WARNING : RPT_INFO,
              "Checked %d stored paint tiles, %d external tiles, %d images with unsaved edits",
              tiles,
              external,
              dirty);
  return OPERATOR_FINISHED;
}

void PAINT_OT_native_check_sources(wmOperatorType *ot)
{
  ot->name = "Check Stored Paint Sources";
  ot->idname = "PAINT_OT_native_check_sources";
  ot->description = "Decode packed and external tiles including hidden layers without changing edits";
  ot->exec = native_check_sources_exec;
  PropertyRNA *uid = RNA_def_int(ot->srna, "material_uid", 0, 0, INT_MAX, "Material",
                                 "Session UID, defaults to the active material", 0, INT_MAX);
  RNA_def_property_flag(uid, PROP_HIDDEN | PROP_SKIP_SAVE);
  ot->flag = OPTYPE_INTERNAL;
}

static wmOperatorStatus native_evaluate_exec(bContext *C, wmOperator *op)
{
  Main *main = CTX_data_main(C);
  Object *ob = CTX_data_active_object(C);
  Material *material = ob ? BKE_object_material_get(ob, ob->actcol) : nullptr;
  if (!material || !material->native_paint.version) {
    return OPERATOR_CANCELLED;
  }
  const MaterialPaintData &stack = material->native_paint;
  const int size = stack.resolution;
  const int block = RNA_int_get(op->ptr, "block");
  const int tile = RNA_int_get(op->ptr, "tile");
  const std::string name = RNA_string_get(op->ptr, "output");
  const std::string role = RNA_string_get(op->ptr, "channel");
  const bool reuse = RNA_boolean_get(op->ptr, "reuse");
  ID *existing = BKE_libblock_find_name(main, ID_IM, name.c_str());
  if (name.empty() || (existing && !reuse) || size < 1 || size > 8192) {
    BKE_report(op->reports, RPT_ERROR, "Need an unused output name and resolution up to 8192");
    return OPERATOR_CANCELLED;
  }

  const bool graph = RNA_boolean_get(op->ptr, "graph_input");
  const bool quarter = RNA_boolean_get(op->ptr, "quarter");
  if (graph && (reuse || quarter || role != "color" || RNA_boolean_get(op->ptr, "use_gpu"))) {
    BKE_report(op->reports, RPT_ERROR, "Graph filters require an independent CPU color output");
    return OPERATOR_CANCELLED;
  }
  if (quarter && (reuse || role != "color" || RNA_boolean_get(op->ptr, "use_gpu"))) {
    BKE_report(op->reports, RPT_ERROR, "Quarter previews require a new CPU color output");
    return OPERATOR_CANCELLED;
  }
  const int resolution = quarter ? (size + 3) / 4 : size;
  Image *image = existing ? id_cast<Image *>(existing) : nullptr;
  if (image && !image->runtime->paint_preview) {
    BKE_report(op->reports, RPT_ERROR, "Cannot overwrite an authored image");
    return OPERATOR_CANCELLED;
  }
  if (!image) {
    const float clear[4] = {};
    image = BKE_image_add_generated(main,
                                    resolution,
                                    resolution,
                                    name.c_str(),
                                    32,
                                    true,
                                    IMA_GENTYPE_BLANK,
                                    clear,
                                    false,
                                    !bke::material_paint::color_channel(role),
                                    false);
  }
  if (!image) {
    return OPERATOR_CANCELLED;
  }
  ImBuf *buf = BKE_image_acquire_ibuf(image, nullptr, nullptr);
  const char *error = "Cannot allocate output buffer";
  if (buf && buf->float_data()) {
    const float strength = RNA_float_get(op->ptr, "normal_strength");
    const int width = block ? block : size;
    if (reuse) {
      int changed;
      error = bke::material_paint::refresh_preview(
          stack, role, tile, width, strength, *image, *buf, !existing, changed);
      if (!error && RNA_boolean_get(op->ptr, "report_blocks")) {
        BKE_reportf(op->reports, RPT_INFO, "Updated %d blocks", changed);
      }
    }
    else {
      MutableSpan<float4> output(reinterpret_cast<float4 *>(buf->float_data_for_write()),
                                 int64_t(resolution) * resolution);
      const bool request = RNA_boolean_get(op->ptr, "use_gpu");
      int uploads;
      if (graph) {
        const std::string before = RNA_string_get(op->ptr, "before_uid");
        error = bke::material_paint::graph_input(stack, tile, before.c_str(), output);
      }
      else if (quarter) {
        error = bke::material_paint::style_preview(stack, tile, output);
      }
      else if (request && bke::material_paint::evaluate_gpu(stack, role, tile, output, uploads)) {
        error = nullptr;
        BKE_reportf(op->reports, RPT_INFO, "Native GPU composite, %d source uploads", uploads);
      }
      else {
        error = bke::material_paint::evaluate(stack, role, tile, width, output, strength);
        if (request) {
          BKE_report(op->reports, RPT_INFO, "Native CPU fallback");
        }
      }
    }
  }
  BKE_image_release_ibuf(image, buf, nullptr);
  if (error) {
    if (!existing) {
      BKE_id_free(main, image);
    }
    BKE_report(op->reports, RPT_ERROR, error);
    return OPERATOR_CANCELLED;
  }
  if (!existing) {
    id_us_min(&image->id);
  }
  if (op->flag & OP_IS_INVOKE) {
    BKE_reportf(op->reports, RPT_INFO, "Choose %s in the Image Editor", image->id.name + 2);
  }
  return OPERATOR_FINISHED;
}

void PAINT_OT_native_evaluate(wmOperatorType *ot)
{
  ot->name = "Evaluate Paint Channel";
  ot->idname = "PAINT_OT_native_evaluate";
  ot->description = "Composite a native stack tile into a disposable float image";
  ot->invoke = [](bContext *C, wmOperator *op, const wmEvent *) {
    return WM_operator_props_dialog_popup(C, op, 400, "Inspect Paint Channel", "Create Image");
  };
  ot->exec = native_evaluate_exec;
  ot->flag = OPTYPE_INTERNAL;
  RNA_def_string(ot->srna, "output", "Composite", 63, "Output", "New image name");
  RNA_def_string(ot->srna, "channel", "color", 32, "Channel", "Channel role");
  RNA_def_boolean(ot->srna, "graph_input", false, "Graph Input", "Read straight color below a filter");
  RNA_def_string(ot->srna, "before_uid", nullptr, 64, "Stop Before Layer", "");
  RNA_def_boolean(ot->srna, "quarter", false, "Quarter Size", "Preview paint and style at quarter resolution");
  RNA_def_boolean(ot->srna, "use_gpu", false, "GPU", "Try GPU evaluation for dense color stacks");
  RNA_def_boolean(ot->srna, "reuse", false, "Reuse", "Update an unused transient preview");
  RNA_def_boolean(ot->srna, "report_blocks", false, "Report", "Report changed blocks");
  RNA_def_float(ot->srna, "normal_strength", 4, 0, 128, "Strength", "Height scale", 0, 128);
  RNA_def_int(ot->srna, "tile", 1001, 1001, 2000, "Tile", "Source UDIM", 1001, 2000);
  RNA_def_int(ot->srna, "block", 0, 0, 8192, "Block", "Zero evaluates a full frame", 0, 8192);
  native_forget_options(ot);
}

}  // namespace blender
